//! Adapter for Arti's supported local RPC client API.

use arti_rpc_client_core::{RpcConn, RpcConnBuilder};
use serde::Deserialize;
use serde_json::{Value, json};
use std::fmt;
use std::fs;
use std::path::Path;

#[derive(Debug, Clone, PartialEq)]
pub enum RpcAdapterError {
    EnvironmentOverride,
    MissingDataDirectory,
    ConnectDirectoryMissing,
    ConnectionFailed,
    SessionUnavailable,
    MissingClientId,
    TransportFailed,
    RemoteMethodFailed,
    InvalidResponse,
}

impl fmt::Display for RpcAdapterError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        let message = match self {
            Self::EnvironmentOverride => "Explicit Arti RPC endpoint overrides are not allowed",
            Self::MissingDataDirectory => {
                "ARTI_LOCAL_DATA must identify the managed Arti data directory"
            }
            Self::ConnectDirectoryMissing => {
                "The managed Arti RPC connect directory is missing or empty"
            }
            Self::ConnectionFailed => "Unable to connect to the managed local Arti RPC endpoint",
            Self::SessionUnavailable => "Arti RPC did not provide an authenticated session",
            Self::MissingClientId => "Arti RPC did not return a client object identifier",
            Self::TransportFailed => "Arti RPC transport failed",
            Self::RemoteMethodFailed => "Arti RPC method returned an error",
            Self::InvalidResponse => "Arti RPC returned an invalid response",
        };
        formatter.write_str(message)
    }
}

impl std::error::Error for RpcAdapterError {}

#[derive(Debug, Clone, Deserialize, PartialEq)]
pub struct RpcBootstrapStatus {
    pub ready: bool,
    pub fraction: f64,
    #[serde(default)]
    pub blocked: Option<String>,
}

impl RpcBootstrapStatus {
    /// Parse and validate the documented arti:get_client_status result.
    pub fn from_value(value: Value) -> Result<Self, String> {
        let mut status: Self =
            serde_json::from_value(value).map_err(|_| "invalid Arti status payload".to_owned())?;

        if !status.fraction.is_finite() || !(0.0..=1.0).contains(&status.fraction) {
            return Err("Arti bootstrap fraction must be between 0 and 1".to_owned());
        }

        if let Some(reason) = status.blocked.take() {
            let cleaned: String = reason
                .chars()
                .filter(|character| !character.is_control())
                .take(256)
                .collect();
            let cleaned = cleaned.trim().to_owned();
            status.blocked = (!cleaned.is_empty()).then_some(cleaned);
        }

        Ok(status)
    }
}

/// Decode the `result` field from a complete Arti success response.
pub fn decode_success_result(response: &str) -> Result<Value, String> {
    let envelope: Value =
        serde_json::from_str(response).map_err(|_| "invalid Arti success response".to_owned())?;
    envelope
        .get("result")
        .cloned()
        .ok_or_else(|| "Arti success response is missing its result field".to_owned())
}

/// Decode the `update` field from a complete Arti incremental update.
pub fn decode_update_payload(response: &str) -> Result<Value, String> {
    let envelope: Value =
        serde_json::from_str(response).map_err(|_| "invalid Arti update response".to_owned())?;
    envelope
        .get("update")
        .cloned()
        .ok_or_else(|| "Arti update response is missing its update field".to_owned())
}

/// Construct a request addressed to a specific Arti RPC object.
pub fn build_rpc_request(object_id: &str, method: &str, updates: bool) -> Value {
    let mut request = json!({
        "obj": object_id,
        "method": method,
        "params": {}
    });
    if updates {
        request["meta"] = json!({"updates": true});
    }
    request
}

pub struct ArtiRpcAdapter {
    connection: RpcConn,
    client_id: String,
}

impl ArtiRpcAdapter {
    /// Connect using the RPC library's built-in local connect-point discovery.
    ///
    /// Explicit environment overrides are rejected so an agent cannot redirect
    /// the sidecar to an arbitrary RPC endpoint.
    pub fn connect() -> Result<Self, RpcAdapterError> {
        let data_dir =
            std::env::var_os("ARTI_LOCAL_DATA").ok_or(RpcAdapterError::MissingDataDirectory)?;
        Self::connect_with_data_dir(data_dir)
    }

    /// Connect only after the managed Arti instance has created its local
    /// connect file under data_dir/rpc/connect.d.
    pub fn connect_with_data_dir(data_dir: impl AsRef<Path>) -> Result<Self, RpcAdapterError> {
        if std::env::var_os("ARTI_RPC_CONNECT_PATH_OVERRIDE").is_some()
            || std::env::var_os("ARTI_RPC_CONNECT_PATH").is_some()
        {
            return Err(RpcAdapterError::EnvironmentOverride);
        }

        let data_dir = data_dir
            .as_ref()
            .canonicalize()
            .map_err(|_| RpcAdapterError::ConnectDirectoryMissing)?;
        let connect_dir = data_dir.join("rpc").join("connect.d");
        let has_connect_file = fs::read_dir(&connect_dir)
            .map_err(|_| RpcAdapterError::ConnectDirectoryMissing)?
            .filter_map(Result::ok)
            .any(|entry| {
                entry
                    .path()
                    .extension()
                    .and_then(|extension| extension.to_str())
                    == Some("toml")
            });
        if !has_connect_file {
            return Err(RpcAdapterError::ConnectDirectoryMissing);
        }

        let mut builder = RpcConnBuilder::new();
        builder.prepend_path(connect_dir.to_string_lossy().into_owned());
        let connection = builder
            .connect()
            .map_err(|_| RpcAdapterError::ConnectionFailed)?;

        let session_id = connection
            .session()
            .ok_or(RpcAdapterError::SessionUnavailable)?
            .as_ref()
            .to_owned();

        let result = execute_value(
            &connection,
            build_rpc_request(&session_id, "arti:get_client", false),
        )?;

        let client_id = result
            .get("id")
            .and_then(Value::as_str)
            .filter(|value| !value.trim().is_empty())
            .ok_or(RpcAdapterError::MissingClientId)?
            .to_owned();

        Ok(Self {
            connection,
            client_id,
        })
    }

    /// Fetch one authoritative bootstrap snapshot from Arti.
    pub fn status(&self) -> Result<RpcBootstrapStatus, RpcAdapterError> {
        let result = execute_value(
            &self.connection,
            build_rpc_request(&self.client_id, "arti:get_client_status", false),
        )?;
        RpcBootstrapStatus::from_value(result).map_err(|_| RpcAdapterError::InvalidResponse)
    }

    /// Receive status changes from arti:watch_client_status.
    ///
    /// This call blocks until Arti ends the watch or the RPC connection fails.
    pub fn watch_status<F>(&self, mut on_update: F) -> Result<(), RpcAdapterError>
    where
        F: FnMut(RpcBootstrapStatus) + Send + Sync,
    {
        let request = build_rpc_request(&self.client_id, "arti:watch_client_status", true);
        let response = self
            .connection
            .execute_with_updates(&request.to_string(), |update| {
                // UpdateResponse in the pinned crates.io release exposes its
                // JSON representation through AsRef<str>; decode the envelope
                // here rather than relying on an unavailable public helper.
                if let Ok(value) = decode_update_payload(update.as_ref())
                    && let Ok(status) = RpcBootstrapStatus::from_value(value)
                {
                    on_update(status);
                }
            })
            .map_err(|_| RpcAdapterError::TransportFailed)?;

        match response {
            Ok(_) => Ok(()),
            Err(_) => Err(RpcAdapterError::RemoteMethodFailed),
        }
    }
}

fn execute_value(connection: &RpcConn, request: Value) -> Result<Value, RpcAdapterError> {
    let response = connection
        .execute(&request.to_string())
        .map_err(|_| RpcAdapterError::TransportFailed)?;
    let success = response.map_err(|_| RpcAdapterError::RemoteMethodFailed)?;
    decode_success_result(success.as_ref()).map_err(|_| RpcAdapterError::InvalidResponse)
}
