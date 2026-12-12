use serde_json::json;
use torbridge_arti::rpc::{
    RpcBootstrapStatus, build_rpc_request, decode_success_result, decode_update_payload,
};


#[test]
fn decodes_result_envelope_without_confusing_request_id_for_client_id() {
    let result = decode_success_result(
        r#"{"id":"request-17","result":{"id":"arti-client-object"}}"#,
    )
    .expect("valid success envelope");

    assert_eq!(result, json!({"id": "arti-client-object"}));
    assert_ne!(
        result["id"],
        json!("request-17"),
        "the RPC request ID must never be treated as the client object ID"
    );
}

#[test]
fn decodes_the_actual_bootstrap_status_from_success_result() {
    let result = decode_success_result(
        r#"{"id":"request-18","result":{"ready":false,"fraction":0.625,"blocked":null}}"#,
    )
    .expect("valid success envelope");
    let status =
        RpcBootstrapStatus::from_value(result).expect("valid bootstrap payload");

    assert!(!status.ready);
    assert_eq!(status.fraction, 0.625);
    assert_eq!(status.blocked, None);
}

#[test]
fn decodes_bootstrap_updates_from_the_update_envelope() {
    let update = decode_update_payload(
        r#"{"id":"request-19","update":{"ready":true,"fraction":1.0,"blocked":null}}"#,
    )
    .expect("valid update envelope");
    let status =
        RpcBootstrapStatus::from_value(update).expect("valid bootstrap update");

    assert!(status.ready);
    assert_eq!(status.fraction, 1.0);
}

#[test]
fn rejects_success_or_update_envelopes_with_missing_payloads() {
    assert!(decode_success_result(r#"{"id":"request-1"}"#).is_err());
    assert!(decode_update_payload(r#"{"id":"request-2"}"#).is_err());
    assert!(decode_success_result("{not json").is_err());
    assert!(decode_update_payload("{not json").is_err());
}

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
