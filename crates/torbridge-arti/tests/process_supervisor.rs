use std::collections::VecDeque;
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use sha2::{Digest, Sha256};
use torbridge_arti::process::{
    ArtiSupervisor, ManagedChild, ProcessExit, ProcessLauncher, SupervisorError,
    VerifiedArtiExecutable, write_managed_config,
};
use torbridge_arti::status::ProcessState;

struct FakeChild {
    shutdown_count: Arc<AtomicUsize>,
    kill_count: Arc<AtomicUsize>,
    checks_before_exit: Option<usize>,
    exit_code: i32,
    killed: bool,
}

impl ManagedChild for FakeChild {
    fn try_wait(&mut self) -> Result<Option<ProcessExit>, SupervisorError> {
        if self.killed {
            return Ok(Some(ProcessExit { code: Some(137) }));
        }
        match self.checks_before_exit {
            Some(0) => Ok(Some(ProcessExit {
                code: Some(self.exit_code),
            })),
            Some(remaining) => {
                self.checks_before_exit = Some(remaining - 1);
                Ok(None)
            }
            None => Ok(None),
        }
    }

    fn request_shutdown(&mut self) -> Result<(), SupervisorError> {
        self.shutdown_count.fetch_add(1, Ordering::SeqCst);
        Ok(())
    }

    fn kill(&mut self) -> Result<(), SupervisorError> {
        self.kill_count.fetch_add(1, Ordering::SeqCst);
        self.killed = true;
        Ok(())
    }

    fn wait(&mut self) -> Result<ProcessExit, SupervisorError> {
        Ok(ProcessExit {
            code: Some(if self.killed { 137 } else { self.exit_code }),
        })
    }
}

struct FakeLauncher {
    children: Arc<Mutex<VecDeque<Box<dyn ManagedChild>>>>,
}

impl ProcessLauncher for FakeLauncher {
    fn launch(&self) -> Result<Box<dyn ManagedChild>, SupervisorError> {
        self.children
            .lock()
            .expect("fake launcher lock")
            .pop_front()
            .ok_or(SupervisorError::LaunchFailed)
    }
}

fn fake_child(
    checks_before_exit: Option<usize>,
    exit_code: i32,
) -> (Box<dyn ManagedChild>, Arc<AtomicUsize>, Arc<AtomicUsize>) {
    let shutdown_count = Arc::new(AtomicUsize::new(0));
    let kill_count = Arc::new(AtomicUsize::new(0));
    let child = FakeChild {
        shutdown_count: Arc::clone(&shutdown_count),
        kill_count: Arc::clone(&kill_count),
        checks_before_exit,
        exit_code,
        killed: false,
    };
    (Box::new(child), shutdown_count, kill_count)
}

fn supervisor_with(children: Vec<Box<dyn ManagedChild>>, timeout: Duration) -> ArtiSupervisor {
    ArtiSupervisor::new(
        FakeLauncher {
            children: Arc::new(Mutex::new(children.into())),
        },
        timeout,
    )
}

fn unique_temp_dir() -> PathBuf {
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .expect("clock")
        .as_nanos();
    let path = std::env::temp_dir().join(format!("torbridge-arti-{}-{nonce}", std::process::id()));
    fs::create_dir_all(&path).expect("create temp directory");
    path
}

#[test]
fn start_rejects_a_second_live_process() {
    let (child, _, _) = fake_child(None, 0);
    let mut supervisor = supervisor_with(vec![child], Duration::ZERO);

    assert_eq!(supervisor.start().expect("start"), ProcessState::Running);
    assert_eq!(supervisor.start(), Err(SupervisorError::AlreadyRunning));
}

#[test]
fn poll_detects_unexpected_exit_and_allows_restart() {
    let (first, _, _) = fake_child(Some(0), 9);
    let (second, _, _) = fake_child(None, 0);
    let mut supervisor = supervisor_with(vec![first, second], Duration::ZERO);

    supervisor.start().expect("first start");
    assert_eq!(supervisor.poll().expect("poll"), ProcessState::Failed);
    assert_eq!(supervisor.start().expect("restart"), ProcessState::Running);
}

#[test]
fn stop_requests_graceful_shutdown_before_force_kill() {
    let (child, shutdown_count, kill_count) = fake_child(Some(1), 0);
    let mut supervisor = supervisor_with(vec![child], Duration::from_millis(100));

    supervisor.start().expect("start");
    assert_eq!(supervisor.stop().expect("stop"), ProcessState::Stopped);
    assert_eq!(shutdown_count.load(Ordering::SeqCst), 1);
    assert_eq!(kill_count.load(Ordering::SeqCst), 0);
}

#[test]
fn stop_force_kills_after_the_bounded_grace_period() {
    let (child, shutdown_count, kill_count) = fake_child(None, 0);
    let mut supervisor = supervisor_with(vec![child], Duration::ZERO);

    supervisor.start().expect("start");
    assert_eq!(supervisor.stop().expect("stop"), ProcessState::Stopped);
    assert_eq!(shutdown_count.load(Ordering::SeqCst), 1);
    assert_eq!(kill_count.load(Ordering::SeqCst), 1);
}

#[test]
fn stop_when_process_has_already_exited_does_not_try_to_kill_it() {
    let (child, shutdown_count, kill_count) = fake_child(Some(0), 0);
    let mut supervisor = supervisor_with(vec![child], Duration::ZERO);

    supervisor.start().expect("start");
    assert_eq!(
        supervisor.stop().expect("stop exited process"),
        ProcessState::Stopped
    );
    assert_eq!(shutdown_count.load(Ordering::SeqCst), 0);
    assert_eq!(kill_count.load(Ordering::SeqCst), 0);
}

#[test]
fn stop_is_idempotent_when_already_stopped() {
    let mut supervisor = supervisor_with(Vec::new(), Duration::ZERO);
    assert_eq!(supervisor.stop().expect("stop"), ProcessState::Stopped);
    assert_eq!(
        supervisor.stop().expect("repeat stop"),
        ProcessState::Stopped
    );
}

#[test]
fn managed_config_enables_local_rpc_and_loopback_socks_only() {
    let data_dir = unique_temp_dir();
    let config_file = write_managed_config(&data_dir, 9151).expect("write managed config");
    let config = fs::read_to_string(config_file).expect("read config");

    assert!(config.contains("[rpc]"));
    assert!(config.contains("enable = true"));
    assert!(config.contains("[proxy]"));
    assert!(config.contains("socks_listen = [\"127.0.0.1:9151\"]"));
    assert!(!config.contains("0.0.0.0"));
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        assert_eq!(
            fs::metadata(&data_dir)
                .expect("data directory metadata")
                .permissions()
                .mode()
                & 0o777,
            0o700
        );
    }

    fs::remove_dir_all(data_dir).expect("remove temp directory");
}

#[test]
fn verified_executable_requires_bundle_containment_and_matching_hash() {
    let root = unique_temp_dir();
    let bin_dir = root.join("bin");
    fs::create_dir_all(&bin_dir).expect("create bin directory");
    let executable = bin_dir.join("arti");
    let bytes = b"fake arti executable";
    fs::write(&executable, bytes).expect("write fake executable");

    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o755))
            .expect("set executable bit");
    }

    let expected = format!("{:x}", Sha256::digest(bytes));
    let verified = VerifiedArtiExecutable::verify(&executable, &root, &expected)
        .expect("verify bundled executable");
    assert_eq!(
        verified.path(),
        executable.canonicalize().expect("canonical path")
    );

    assert!(matches!(
        VerifiedArtiExecutable::verify(&executable, &root, &"0".repeat(64)),
        Err(SupervisorError::BinaryHashMismatch)
    ));

    let outside = unique_temp_dir().join("arti");
    fs::write(&outside, bytes).expect("write outside executable");
    assert!(matches!(
        VerifiedArtiExecutable::verify(&outside, &root, &expected),
        Err(SupervisorError::BinaryNotInBundle)
    ));

    fs::remove_dir_all(root).expect("remove bundle directory");
    fs::remove_file(outside).expect("remove outside executable");
}
