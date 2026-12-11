use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProcessState {
    Stopped,
    Starting,
    Running,
    ExternallyManaged,
    Stopping,
    Failed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RpcState {
    Unavailable,
    Connecting,
    Ready,
    Failed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BootstrapState {
    Unknown,
    Bootstrapping,
    Ready,
    Blocked,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SocksState {
    Unknown,
    Unavailable,
    Listening,
    Ready,
    Failed,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StatusSnapshot {
    pub process: ProcessState,
    pub rpc: RpcState,
    pub bootstrap: BootstrapState,
    pub socks: SocksState,
    #[serde(default)]
    pub bootstrap_percent: Option<u8>,
    #[serde(default)]
    pub blocked_reason: Option<String>,
    #[serde(default)]
    pub error: Option<String>,
}

impl StatusSnapshot {
    /// True only when every independent readiness layer is healthy.
    pub fn is_ready(&self) -> bool {
        matches!(
            self.process,
            ProcessState::Running | ProcessState::ExternallyManaged
        ) && self.rpc == RpcState::Ready
            && self.bootstrap == BootstrapState::Ready
            && self.socks == SocksState::Ready
    }
}

impl Default for StatusSnapshot {
    fn default() -> Self {
        Self {
            process: ProcessState::Stopped,
            rpc: RpcState::Unavailable,
            bootstrap: BootstrapState::Unknown,
            socks: SocksState::Unavailable,
            bootstrap_percent: None,
            blocked_reason: None,
            error: None,
        }
    }
}
