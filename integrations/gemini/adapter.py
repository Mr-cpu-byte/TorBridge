"""Compatibility entry point for local API-provider function calling."""
from torbridge.provider_adapters import create_executor, execute_local_tool

__all__ = ["create_executor", "execute_local_tool"]
