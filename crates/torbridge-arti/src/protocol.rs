use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::runtime::RuntimeManager;
use crate::status::StatusSnapshot;

pub const PROTOCOL_VERSION: u16 = 1;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub protocol_version: u16,
    pub request_id: String,
    pub operation: String,
    #[serde(default)]
    pub arguments: Value,
}

#[derive(Debug, Serialize)]
pub struct Response {
    pub protocol_version: u16,
    pub request_id: String,
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<ProtocolError>,
}

#[derive(Debug, Serialize)]
pub struct ProtocolError {
    pub code: String,
    pub message: String,
}

impl Response {
    pub fn success(request_id: String, result: Value) -> Self {
        Self {
            protocol_version: PROTOCOL_VERSION,
            request_id,
            ok: true,
            result: Some(result),
            error: None,
        }
    }

    pub fn failure(request_id: String, code: &str, message: &str) -> Self {
        Self {
            protocol_version: PROTOCOL_VERSION,
            request_id,
            ok: false,
            result: None,
            error: Some(ProtocolError {
                code: code.to_owned(),
                message: message.to_owned(),
            }),
        }
    }
}

pub fn dispatch(request: Request, runtime: &mut RuntimeManager) -> Response {
    if request.protocol_version != PROTOCOL_VERSION {
        return Response::failure(
            request.request_id,
            "unsupported_protocol_version",
            "The sidecar protocol version is not supported.",
        );
    }

    if request.request_id.trim().is_empty() {
        return Response::failure(
            "unknown".to_owned(),
            "invalid_request_id",
            "A non-empty request_id is required.",
        );
    }

    match request.operation.as_str() {
        "version" => Response::success(
            request.request_id,
            json!({
                "component": "torbridge-arti",
                "version": env!("CARGO_PKG_VERSION"),
                "stage": "managed_arti"
            }),
        ),
        "status" => {
            let status =
                serde_json::to_value(runtime.status()).unwrap_or_else(|_| json!({}));
            Response::success(request.request_id, status)
        }
        "start" => match runtime.start() {
            Ok(status) => {
                let value = serde_json::to_value(status).unwrap_or_else(|_| json!({}));
                Response::success(request.request_id, value)
            }
            Err(message) => Response::failure(request.request_id, "arti_start_failed", &message),
        },
        "stop" | "shutdown" => match runtime.stop() {
            Ok(status) => {
                let value = serde_json::to_value(status).unwrap_or_else(|_| json!({}));
                Response::success(request.request_id, value)
            }
            Err(message) => Response::failure(request.request_id, "arti_stop_failed", &message),
        },
        _ => Response::failure(
            request.request_id,
            "unknown_operation",
            "The requested sidecar operation is not supported.",
        ),
    }
}
