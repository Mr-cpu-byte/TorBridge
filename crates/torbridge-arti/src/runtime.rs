//! Environment-configured Arti lifecycle and authoritative readiness status.
use std::env;
use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::thread;
use std::time::{Duration, Instant};

use serde::Deserialize;

use crate::process::{
    ArtiLaunchConfig, ArtiSupervisor, SupervisorError, SystemArtiLauncher,
    VerifiedArtiExecutable, write_managed_config,
};
use crate::rpc::{ArtiRpcAdapter, RpcAdapterError, RpcBootstrapStatus};
use crate::status::{
    BootstrapState, ProcessState, RpcState, SocksState, StatusSnapshot,
};

#[derive(Debug, Deserialize)]
struct ArtiBundleManifest {
    version: String,
    features: Vec<String>,
    sha256: String,
}

pub struct ArtiRuntime {
    supervisor: ArtiSupervisor,
    data_dir: PathBuf,
    socks_port: u16,
    rpc_connection: Option<ArtiRpcAdapter>,
}

impl ArtiRuntime {
    pub fn from_environment() -> Result<Self, String> {
        let bundle_root = env::var_os("TORBRIDGE_ARTI_BUNDLE")
            .map(PathBuf::from)
            .ok_or_else(|| "Arti bundle is not configured".to_owned())?
            .canonicalize()
            .map_err(|_| "Arti bundle directory is unavailable".to_owned())?;

        let manifest_path = bundle_root.join("arti-manifest.json");
        let manifest_text = fs::read_to_string(&manifest_path)
            .map_err(|_| "Arti bundle manifest is missing".to_owned())?;
        let manifest: ArtiBundleManifest = serde_json::from_str(&manifest_text)
            .map_err(|_| "Arti bundle manifest is invalid".to_owned())?;
        if manifest.version.trim().is_empty()
            || !manifest.features.iter().any(|feature| feature == "rpc")
        {
            return Err("Arti bundle must declare a version and the rpc build feature".to_owned());
        }

        let executable_name = if cfg!(windows) { "arti.exe" } else { "arti" };
        let executable_path = bundle_root.join("bin").join(executable_name);
        let executable = VerifiedArtiExecutable::verify(
            &executable_path,
            &bundle_root,
            &manifest.sha256,
        )
        .map_err(|error| error.to_string())?;

        let socks_port = match env::var("TORBRIDGE_SOCKS_PORT") {
            Ok(value) => value
                .parse::<u16>()
                .ok()
                .filter(|port| *port > 0)
                .ok_or_else(|| "TORBRIDGE_SOCKS_PORT must be between 1 and 65535".to_owned())?,
            Err(env::VarError::NotPresent) => 9150,
            Err(_) => return Err("TORBRIDGE_SOCKS_PORT is not valid UTF-8".to_owned()),
        };
        let data_dir = env::var_os("TORBRIDGE_ARTI_DATA_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(default_data_dir);
        let config_file = write_managed_config(&data_dir, socks_port)
            .map_err(|_| "Managed Arti configuration could not be prepared".to_owned())?;
        let config = ArtiLaunchConfig::new(executable, config_file, &data_dir)
            .map_err(|error| error.to_string())?;

        Ok(Self {
            supervisor: ArtiSupervisor::new(
                SystemArtiLauncher::new(config),
                Duration::from_secs(8),
            ),
            data_dir,
            socks_port,
            rpc_connection: None,
        })
    }

    fn ensure_rpc_connection(&mut self) -> Result<(), RpcAdapterError> {
        if self.rpc_connection.is_none() {
            self.rpc_connection = Some(ArtiRpcAdapter::connect_with_data_dir(&self.data_dir)?);
        }
        Ok(())
    }

    fn bootstrap_status(&mut self) -> Result<RpcBootstrapStatus, RpcAdapterError> {
        self.ensure_rpc_connection()?;
        let result = self
            .rpc_connection
            .as_ref()
            .expect("RPC connection was just initialized")
            .status();
        if result.is_err() {
            // A broken connection is discarded; the next status poll performs
            // a fresh connection handshake instead of reusing stale state.
            self.rpc_connection = None;
        }
        result
    }

    pub fn start(&mut self) -> Result<StatusSnapshot, String> {
        let process = self.supervisor.poll().map_err(|error| error.to_string())?;
        if matches!(process, ProcessState::Stopped | ProcessState::Failed)
            && self.ensure_rpc_connection().is_ok()
        {
            return Ok(self.status());
        }

        match self.supervisor.start() {
            Ok(_) | Err(SupervisorError::AlreadyRunning) => {}
            Err(error) => return Err(error.to_string()),
        }

        let deadline = Instant::now() + Duration::from_secs(30);
        loop {
            let process = self.supervisor.poll().map_err(|error| error.to_string())?;
            if process != ProcessState::Running {
                return Err("Arti exited before its local RPC endpoint became ready".to_owned());
            }
            if self.ensure_rpc_connection().is_ok() {
                return Ok(self.status());
            }
            if Instant::now() >= deadline {
                let _ = self.supervisor.stop();
                return Err("Arti local RPC endpoint did not become ready before timeout".to_owned());
            }
            thread::sleep(Duration::from_millis(100));
        }
    }

    pub fn status(&mut self) -> StatusSnapshot {
        let mut process = self.supervisor.poll().unwrap_or(ProcessState::Failed);
        let mut snapshot = StatusSnapshot {
            process,
            ..StatusSnapshot::default()
        };
        let socks_reachable = socks_listener_reachable(self.socks_port);

        match self.bootstrap_status() {
            Ok(bootstrap) => {
                if matches!(process, ProcessState::Stopped | ProcessState::Failed) {
                    process = ProcessState::ExternallyManaged;
                    snapshot.process = process;
                }
                snapshot.rpc = RpcState::Ready;
                snapshot.bootstrap = if bootstrap.ready {
                    BootstrapState::Ready
                } else if bootstrap.blocked.is_some() {
                    BootstrapState::Blocked
                } else {
                    BootstrapState::Bootstrapping
                };
                snapshot.bootstrap_percent =
                    Some((bootstrap.fraction * 100.0).round() as u8);
                snapshot.blocked_reason = bootstrap.blocked;
            }
            Err(error) => {
                if process == ProcessState::Failed {
                    snapshot.error = Some("Arti process exited unexpectedly".to_owned());
                    snapshot.rpc = RpcState::Failed;
                } else if process == ProcessState::Running {
                    snapshot.rpc = RpcState::Connecting;
                    snapshot.error = Some(error.to_string());
                }
            }
        }

        if socks_reachable {
            snapshot.socks = if snapshot.bootstrap == BootstrapState::Ready {
                SocksState::Ready
            } else {
                SocksState::Listening
            };
        }
        snapshot
    }

    pub fn stop(&mut self) -> Result<StatusSnapshot, String> {
        let process = self.supervisor.poll().map_err(|error| error.to_string())?;
        if matches!(process, ProcessState::Stopped | ProcessState::Failed)
            && self.ensure_rpc_connection().is_ok()
        {
            return Err(
                "Arti is managed by another TorBridge instance; refusing to stop it".to_owned(),
            );
        }
        self.rpc_connection = None;
        let process = self.supervisor.stop().map_err(|error| error.to_string())?;
        Ok(StatusSnapshot {
            process,
            ..StatusSnapshot::default()
        })
    }
}

pub struct RuntimeManager {
    runtime: Option<ArtiRuntime>,
    configuration_error: Option<String>,
}

impl RuntimeManager {
    pub fn from_environment() -> Self {
        match ArtiRuntime::from_environment() {
            Ok(runtime) => Self {
                runtime: Some(runtime),
                configuration_error: None,
            },
            Err(error) => Self {
                runtime: None,
                configuration_error: Some(error),
            },
        }
    }

    pub fn unconfigured(message: impl Into<String>) -> Self {
        Self {
            runtime: None,
            configuration_error: Some(message.into()),
        }
    }

    pub fn status(&mut self) -> StatusSnapshot {
        if let Some(runtime) = self.runtime.as_mut() {
            runtime.status()
        } else {
            let mut status = StatusSnapshot::default();
            status.error = self.configuration_error.clone();
            status
        }
    }

    pub fn start(&mut self) -> Result<StatusSnapshot, String> {
        match self.runtime.as_mut() {
            Some(runtime) => runtime.start(),
            None => Err(self
                .configuration_error
                .clone()
                .unwrap_or_else(|| "Arti runtime is not configured".to_owned())),
        }
    }

    pub fn stop(&mut self) -> Result<StatusSnapshot, String> {
        match self.runtime.as_mut() {
            Some(runtime) => runtime.stop(),
            None => Err(self
                .configuration_error
                .clone()
                .unwrap_or_else(|| "Arti runtime is not configured".to_owned())),
        }
    }
}

fn socks_listener_reachable(port: u16) -> bool {
    let address: SocketAddr = format!("127.0.0.1:{port}")
        .parse()
        .expect("validated loopback port");
    socks5_no_auth_handshake(address)
}

fn socks5_no_auth_handshake(address: SocketAddr) -> bool {
    let timeout = Duration::from_millis(250);
    let Ok(mut stream) = TcpStream::connect_timeout(&address, timeout) else {
        return false;
    };
    if stream.set_read_timeout(Some(timeout)).is_err()
        || stream.set_write_timeout(Some(timeout)).is_err()
    {
        return false;
    }

    // SOCKS5 greeting: version 5, one authentication method, no authentication.
    if stream.write_all(&[0x05, 0x01, 0x00]).is_err() {
        return false;
    }
    let mut response = [0_u8; 2];
    stream.read_exact(&mut response).is_ok() && response == [0x05, 0x00]
}

#[cfg(test)]
mod socks_health_tests {
    use super::*;
    use std::net::TcpListener;
    use std::thread;

    #[test]
    fn socks_health_requires_a_valid_socks5_no_auth_handshake() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind local SOCKS test listener");
        let address = listener.local_addr().expect("test listener address");
        let server = thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("accept health probe");
            let mut greeting = [0_u8; 3];
            stream.read_exact(&mut greeting).expect("read SOCKS greeting");
            assert_eq!(greeting, [0x05, 0x01, 0x00]);
            stream.write_all(&[0x05, 0x00]).expect("send SOCKS method selection");
        });

        assert!(socks_listener_reachable(address.port()));
        server.join().expect("SOCKS test server");
    }

    #[test]
    fn socks_health_rejects_a_tcp_listener_that_does_not_speak_socks5() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind local TCP test listener");
        let address = listener.local_addr().expect("test listener address");
        let server = thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("accept health probe");
            let mut greeting = [0_u8; 3];
            stream.read_exact(&mut greeting).expect("read probe greeting");
            stream.write_all(&[0x05, 0x02]).expect("reject no-auth method");
        });

        assert!(!socks_listener_reachable(address.port()));
        server.join().expect("TCP test server");
    }
}

fn default_data_dir() -> PathBuf {
    if cfg!(windows) {
        env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")))
            .join("TorBridge")
            .join("arti")
    } else if cfg!(target_os = "macos") {
        env::var_os("HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("."))
            .join("Library")
            .join("Application Support")
            .join("TorBridge")
            .join("arti")
    } else {
        env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                env::var_os("HOME")
                    .map(PathBuf::from)
                    .unwrap_or_else(|| PathBuf::from("."))
                    .join(".local")
                    .join("share")
            })
            .join("torbridge")
            .join("arti")
    }
}
