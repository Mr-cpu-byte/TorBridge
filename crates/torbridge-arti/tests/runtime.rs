use torbridge_arti::{
    runtime::RuntimeManager,
    status::{ProcessState, StatusSnapshot},
};

#[test]
fn unconfigured_runtime_reports_a_safe_status_and_refuses_start() {
    let mut runtime = RuntimeManager::unconfigured("Arti bundle is not configured");
    let status: StatusSnapshot = runtime.status();

    assert_eq!(status.process, ProcessState::Stopped);
    assert_eq!(
        status.error.as_deref(),
        Some("Arti bundle is not configured")
    );
    assert!(runtime.start().is_err());
    assert!(runtime.stop().is_err());
}
