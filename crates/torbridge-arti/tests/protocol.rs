use serde_json::json;
use torbridge_arti::{
    protocol::{Request, dispatch},
    runtime::RuntimeManager,
    status::{BootstrapState, ProcessState, RpcState, SocksState, StatusSnapshot},
};

fn request(protocol_version: u16, operation: &str) -> Request {
    Request {
        protocol_version,
        request_id: "test-1".to_owned(),
        operation: operation.to_owned(),
        arguments: json!({}),
    }
}

#[test]
fn rejects_an_unsupported_protocol_version() {
    let mut runtime = RuntimeManager::unconfigured("test runtime is not configured");
    let response = dispatch(request(99, "status"), &mut runtime);

    assert!(!response.ok);
    assert_eq!(
        response.error.expect("typed protocol error").code,
        "unsupported_protocol_version"
    );
}

#[test]
fn reports_the_managed_arti_sidecar_version() {
    let mut runtime = RuntimeManager::unconfigured("test runtime is not configured");
    let response = dispatch(request(1, "version"), &mut runtime);

    assert!(response.ok);
    let result = response.result.expect("version result");
    assert_eq!(result["component"], "torbridge-arti");
    assert_eq!(result["stage"], "managed_arti");
}

#[test]
fn readiness_requires_process_rpc_bootstrap_and_socks() {
    let ready = StatusSnapshot {
        process: ProcessState::Running,
        rpc: RpcState::Ready,
        bootstrap: BootstrapState::Ready,
        socks: SocksState::Ready,
        ..StatusSnapshot::default()
    };
    assert!(ready.is_ready());
    let attached = StatusSnapshot {
        process: ProcessState::ExternallyManaged,
        ..ready.clone()
    };
    assert!(attached.is_ready());

    let not_bootstrapped = StatusSnapshot {
        bootstrap: BootstrapState::Bootstrapping,
        ..ready.clone()
    };
    assert!(!not_bootstrapped.is_ready());

    let rpc_missing = StatusSnapshot {
        rpc: RpcState::Unavailable,
        ..ready.clone()
    };
    assert!(!rpc_missing.is_ready());

    let process_stopped = StatusSnapshot {
        process: ProcessState::Stopped,
        ..ready.clone()
    };
    assert!(!process_stopped.is_ready());

    let socks_missing = StatusSnapshot {
        socks: SocksState::Unavailable,
        ..ready
    };
    assert!(!socks_missing.is_ready());
}

#[test]
fn rejects_unknown_operations_without_panicking() {
    let mut runtime = RuntimeManager::unconfigured("test runtime is not configured");
    let response = dispatch(request(1, "run_arbitrary_command"), &mut runtime);

    assert!(!response.ok);
    assert_eq!(
        response.error.expect("typed protocol error").code,
        "unknown_operation"
    );
}
