//! Managed Arti process lifecycle with bounded shutdown and no runtime downloads.

use crate::status::ProcessState;
use sha2::{Digest, Sha256};
use std::fmt;
use std::fs;
#[cfg(unix)]
use std::io;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ProcessExit {
    pub code: Option<i32>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SupervisorError {
    AlreadyRunning,
    LaunchFailed,
    ProcessIo,
    BinaryNotInBundle,
    BinaryNotExecutable,
    InvalidManifest,
    BinaryHashMismatch,
    ConfigOutsideDataDir,
    ConfigMissing,
}

impl fmt::Display for SupervisorError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::AlreadyRunning => "The managed Arti process is already running",
            Self::LaunchFailed => "The managed Arti process could not be started",
            Self::ProcessIo => "The managed Arti process could not be controlled",
            Self::BinaryNotInBundle => {
                "The Arti executable is missing or outside the application bundle"
            }
            Self::BinaryNotExecutable => "The packaged Arti file is not executable",
            Self::InvalidManifest => "The packaged Arti checksum manifest is invalid",
            Self::BinaryHashMismatch => {
                "The packaged Arti executable failed integrity verification"
            }
            Self::ConfigOutsideDataDir => {
                "The Arti configuration is outside its managed data directory"
            }
            Self::ConfigMissing => "The managed Arti configuration file is missing",
        };
        formatter.write_str(message)
    }
}

impl std::error::Error for SupervisorError {}

pub trait ManagedChild: Send {
    fn try_wait(&mut self) -> Result<Option<ProcessExit>, SupervisorError>;
    fn request_shutdown(&mut self) -> Result<(), SupervisorError>;
    fn kill(&mut self) -> Result<(), SupervisorError>;
    fn wait(&mut self) -> Result<ProcessExit, SupervisorError>;
}

pub trait ProcessLauncher: Send + Sync {
    fn launch(&self) -> Result<Box<dyn ManagedChild>, SupervisorError>;
}

pub struct ArtiSupervisor {
    launcher: Box<dyn ProcessLauncher>,
    child: Option<Box<dyn ManagedChild>>,
    state: ProcessState,
    last_exit: Option<ProcessExit>,
    shutdown_timeout: Duration,
}

impl ArtiSupervisor {
    pub fn new<L>(launcher: L, shutdown_timeout: Duration) -> Self
    where
        L: ProcessLauncher + 'static,
    {
        Self {
            launcher: Box::new(launcher),
            child: None,
            state: ProcessState::Stopped,
            last_exit: None,
            shutdown_timeout,
        }
    }

    pub fn state(&self) -> ProcessState {
        self.state
    }

    pub fn last_exit_code(&self) -> Option<i32> {
        self.last_exit.and_then(|exit| exit.code)
    }

    pub fn start(&mut self) -> Result<ProcessState, SupervisorError> {
        if self.child.is_some() {
            let exit = self.child.as_mut().expect("child checked").try_wait()?;
            if exit.is_none() {
                return Err(SupervisorError::AlreadyRunning);
            }
            self.last_exit = exit;
            self.child = None;
            if let Some(exit) = exit {
                self.state = if exit.code == Some(0) {
                    ProcessState::Stopped
                } else {
                    ProcessState::Failed
                };
            }
        }

        self.state = ProcessState::Starting;
        match self.launcher.launch() {
            Ok(child) => {
                self.child = Some(child);
                self.last_exit = None;
                self.state = ProcessState::Running;
                Ok(self.state)
            }
            Err(error) => {
                self.state = ProcessState::Failed;
                Err(error)
            }
        }
    }

    pub fn poll(&mut self) -> Result<ProcessState, SupervisorError> {
        let exit = match self.child.as_mut() {
            Some(child) => child.try_wait()?,
            None => None,
        };
        if let Some(exit) = exit {
            self.last_exit = Some(exit);
            self.child = None;
            self.state = if exit.code == Some(0) {
                ProcessState::Stopped
            } else {
                ProcessState::Failed
            };
        }
        Ok(self.state)
    }

    pub fn stop(&mut self) -> Result<ProcessState, SupervisorError> {
        if self.child.is_none() {
            self.state = ProcessState::Stopped;
            return Ok(self.state);
        }

        // Check before signalling: the process may have exited since the last poll.
        let initial_exit = self.child.as_mut().expect("child checked").try_wait()?;
        if let Some(exit) = initial_exit {
            self.last_exit = Some(exit);
            self.child = None;
            self.state = ProcessState::Stopped;
            return Ok(self.state);
        }

        self.state = ProcessState::Stopping;
        if let Some(child) = self.child.as_mut() {
            // A failed graceful signal still falls through to the bounded kill path.
            let _ = child.request_shutdown();
        }

        let deadline = Instant::now() + self.shutdown_timeout;
        while Instant::now() < deadline {
            let exit = match self.child.as_mut() {
                Some(child) => child.try_wait()?,
                None => None,
            };
            if let Some(exit) = exit {
                self.last_exit = Some(exit);
                self.child = None;
                self.state = ProcessState::Stopped;
                return Ok(self.state);
            }
            thread::sleep(Duration::from_millis(10));
        }

        // Recheck after the grace period to avoid killing a process that exited
        // just before the force-stop deadline.
        let exit = self
            .child
            .as_mut()
            .expect("child retained until stop completes")
            .try_wait()?;
        if let Some(exit) = exit {
            self.last_exit = Some(exit);
            self.child = None;
            self.state = ProcessState::Stopped;
            return Ok(self.state);
        }

        let exit = if let Some(child) = self.child.as_mut() {
            child.kill()?;
            Some(child.wait()?)
        } else {
            None
        };
        self.last_exit = exit;
        self.child = None;
        self.state = ProcessState::Stopped;
        Ok(self.state)
    }
}

/// A binary that has been verified against a package-provided SHA-256 manifest.
#[derive(Debug, Clone)]
pub struct VerifiedArtiExecutable {
    path: PathBuf,
}

impl VerifiedArtiExecutable {
    pub fn verify(
        executable_path: impl AsRef<Path>,
        bundle_root: impl AsRef<Path>,
        expected_sha256: &str,
    ) -> Result<Self, SupervisorError> {
        if expected_sha256.len() != 64
            || !expected_sha256.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(SupervisorError::InvalidManifest);
        }

        let root = bundle_root
            .as_ref()
            .canonicalize()
            .map_err(|_| SupervisorError::BinaryNotInBundle)?;
        let executable = executable_path
            .as_ref()
            .canonicalize()
            .map_err(|_| SupervisorError::BinaryNotInBundle)?;
        if !executable.starts_with(&root) || !executable.is_file() {
            return Err(SupervisorError::BinaryNotInBundle);
        }

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let metadata = fs::metadata(&executable).map_err(|_| SupervisorError::ProcessIo)?;
            if metadata.permissions().mode() & 0o111 == 0 {
                return Err(SupervisorError::BinaryNotExecutable);
            }
        }

        let mut file = fs::File::open(&executable).map_err(|_| SupervisorError::ProcessIo)?;
        let mut hasher = Sha256::new();
        let mut buffer = [0_u8; 8192];
        loop {
            let count = file
                .read(&mut buffer)
                .map_err(|_| SupervisorError::ProcessIo)?;
            if count == 0 {
                break;
            }
            hasher.update(&buffer[..count]);
        }
        let actual = format!("{:x}", hasher.finalize());
        if actual != expected_sha256.to_ascii_lowercase() {
            return Err(SupervisorError::BinaryHashMismatch);
        }

        Ok(Self { path: executable })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }
}

#[derive(Debug, Clone)]
pub struct ArtiLaunchConfig {
    executable: VerifiedArtiExecutable,
    config_file: PathBuf,
    data_dir: PathBuf,
}

/// Write the minimal managed Arti configuration. RPC is enabled explicitly and
/// the SOCKS listener is restricted to IPv4 loopback.
pub fn write_managed_config(
    data_dir: impl AsRef<Path>,
    socks_port: u16,
) -> Result<PathBuf, SupervisorError> {
    if socks_port == 0 {
        return Err(SupervisorError::ProcessIo);
    }
    fs::create_dir_all(data_dir.as_ref()).map_err(|_| SupervisorError::ProcessIo)?;
    let data_dir = data_dir
        .as_ref()
        .canonicalize()
        .map_err(|_| SupervisorError::ProcessIo)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&data_dir, fs::Permissions::from_mode(0o700))
            .map_err(|_| SupervisorError::ProcessIo)?;
    }
    let config_file = data_dir.join("arti.toml");
    let config = format!(
        "[proxy]\nsocks_listen = [\"127.0.0.1:{socks_port}\"]\n\n[rpc]\nenable = true\n"
    );
    fs::write(&config_file, config).map_err(|_| SupervisorError::ProcessIo)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&config_file, fs::Permissions::from_mode(0o600))
            .map_err(|_| SupervisorError::ProcessIo)?;
    }
    Ok(config_file)
}

impl ArtiLaunchConfig {
    pub fn new(
        executable: VerifiedArtiExecutable,
        config_file: impl AsRef<Path>,
        data_dir: impl AsRef<Path>,
    ) -> Result<Self, SupervisorError> {
        fs::create_dir_all(data_dir.as_ref()).map_err(|_| SupervisorError::ProcessIo)?;
        let data_dir = data_dir
            .as_ref()
            .canonicalize()
            .map_err(|_| SupervisorError::ProcessIo)?;
        let config_file = config_file
            .as_ref()
            .canonicalize()
            .map_err(|_| SupervisorError::ConfigMissing)?;
        if !config_file.is_file() {
            return Err(SupervisorError::ConfigMissing);
        }
        if !config_file.starts_with(&data_dir) {
            return Err(SupervisorError::ConfigOutsideDataDir);
        }
        Ok(Self {
            executable,
            config_file,
            data_dir,
        })
    }
}

#[derive(Debug, Clone)]
pub struct SystemArtiLauncher {
    config: ArtiLaunchConfig,
}

impl SystemArtiLauncher {
    pub fn new(config: ArtiLaunchConfig) -> Self {
        Self { config }
    }
}

impl ProcessLauncher for SystemArtiLauncher {
    fn launch(&self) -> Result<Box<dyn ManagedChild>, SupervisorError> {
        let mut command = Command::new(self.config.executable.path());
        command
            .arg("--config")
            .arg(&self.config.config_file)
            .arg("proxy")
            .env("ARTI_LOCAL_DATA", &self.config.data_dir)
            .env_remove("ARTI_RPC_CONNECT_PATH")
            .env_remove("ARTI_RPC_CONNECT_PATH_OVERRIDE")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        let mut child = command.spawn().map_err(|_| SupervisorError::LaunchFailed)?;
        let mut output_threads = Vec::new();
        if let Some(stdout) = child.stdout.take() {
            output_threads.push(drain_output(stdout));
        }
        if let Some(stderr) = child.stderr.take() {
            output_threads.push(drain_output(stderr));
        }
        Ok(Box::new(SystemChild {
            child,
            output_threads,
        }))
    }
}

struct SystemChild {
    child: Child,
    output_threads: Vec<JoinHandle<()>>,
}

impl SystemChild {
    fn join_output_threads(&mut self) {
        for handle in self.output_threads.drain(..) {
            let _ = handle.join();
        }
    }
}

impl ManagedChild for SystemChild {
    fn try_wait(&mut self) -> Result<Option<ProcessExit>, SupervisorError> {
        let status = self
            .child
            .try_wait()
            .map_err(|_| SupervisorError::ProcessIo)?;
        if status.is_some() {
            self.join_output_threads();
        }
        Ok(status.map(|status| ProcessExit {
            code: status.code(),
        }))
    }

    fn request_shutdown(&mut self) -> Result<(), SupervisorError> {
        #[cfg(unix)]
        {
            let result = unsafe { libc::kill(self.child.id() as i32, libc::SIGTERM) };
            if result == 0 {
                return Ok(());
            }
            let error = io::Error::last_os_error();
            if error.raw_os_error() == Some(libc::ESRCH) {
                return Ok(());
            }
            return Err(SupervisorError::ProcessIo);
        }

        #[cfg(windows)]
        {
            // GUI-launched Windows processes have no reliable console control
            // channel here; the supervisor applies its bounded force-stop fallback.
            Ok(())
        }
    }

    fn kill(&mut self) -> Result<(), SupervisorError> {
        self.child.kill().map_err(|_| SupervisorError::ProcessIo)
    }

    fn wait(&mut self) -> Result<ProcessExit, SupervisorError> {
        let status = self.child.wait().map_err(|_| SupervisorError::ProcessIo)?;
        self.join_output_threads();
        Ok(ProcessExit {
            code: status.code(),
        })
    }
}

impl Drop for SystemChild {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        self.join_output_threads();
    }
}

fn drain_output<R>(mut stream: R) -> JoinHandle<()>
where
    R: Read + Send + 'static,
{
    thread::spawn(move || {
        let mut buffer = [0_u8; 4096];
        loop {
            match stream.read(&mut buffer) {
                Ok(0) | Err(_) => break,
                Ok(_) => {}
            }
        }
    })
}
