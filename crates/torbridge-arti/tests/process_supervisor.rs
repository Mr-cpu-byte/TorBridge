use std::collections::VecDeque;
use std::sync::{Arc, Mutex};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use torbridge_arti::process::{
    ArtiSupervisor, ManagedChild, ProcessExit, ProcessLauncher, SupervisorError,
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
            Some(0) => Ok(Some(ProcessExit { code: Some(self.exit_code) })),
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
        Ok(ProcessExit { code: Some(if self.killed { 137 } else { self.exit_code }) })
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

fn fake_child(checks_before_exit: Option<usize>, exit_code: i32) -> (
    Box<dyn ManagedChild>,
    Arc<AtomicUsize>,
    Arc<AtomicUsize>,
) {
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

fn supervisor_with(
    children: Vec<Box<dyn ManagedChild>>,
    timeout: Duration,
) -> ArtiSupervisor {
    ArtiSupervisor::new(
        FakeLauncher { children: Arc::new(Mutex::new(children.into())) },
        timeout,
    )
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
fn stop_is_idempotent_when_already_stopped() {
    let mut supervisor = supervisor_with(Vec::new(), Duration::ZERO);
    assert_eq!(supervisor.stop().expect("stop"), ProcessState::Stopped);
    assert_eq!(supervisor.stop().expect("repeat stop"), ProcessState::Stopped);
}
