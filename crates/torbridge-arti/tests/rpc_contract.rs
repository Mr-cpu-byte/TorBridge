use serde_json::json;
use torbridge_arti::rpc::{build_rpc_request, RpcBootstrapStatus};

#[test]
fn parses_ready_bootstrap_status() {
    let status = RpcBootstrapStatus::from_value(json!({
        "ready": true,
        "fraction": 1.0,
        "blocked": null
    }))
    .expect("valid Arti status");

    assert!(status.ready);
    assert_eq!(status.fraction, 1.0);
    assert_eq!(status.blocked, None);
}

#[test]
fn rejects_malformed_bootstrap_status() {
    for value in [
        json!({}),
        json!({"ready": "yes", "fraction": 0.5, "blocked": null}),
        json!({"ready": false, "fraction": 1.5, "blocked": null}),
        json!({"ready": false, "fraction": true, "blocked": null}),
        json!({"ready": false, "fraction": 0.5, "blocked": 17}),
    ] {
        assert!(
            RpcBootstrapStatus::from_value(value).is_err(),
            "invalid status should be rejected"
        );
    }
}

#[test]
fn builds_session_bound_status_request() {
    let request = build_rpc_request("client-123", "arti:get_client_status", false);
    assert_eq!(request["obj"], "client-123");
    assert_eq!(request["method"], "arti:get_client_status");
    assert_eq!(request["params"], json!({}));
    assert!(request.get("meta").is_none());
}

#[test]
fn requests_updates_for_status_watch() {
    let request = build_rpc_request("client-123", "arti:watch_client_status", true);
    assert_eq!(request["meta"]["updates"], true);
}
