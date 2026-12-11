# OpenAI-compatible API adapter

Use `responses-tools.json` with the OpenAI Responses API function-calling flow, or `chat-completions-tools.json` with the Chat Completions tool-calling flow.

When the model returns a function call, the application running locally must execute it with `execute_local_tool(name, arguments)` and return the result to the same API conversation. Keep API credentials in the host application; never put them in the MCP configuration or plugin archive.

The same Chat Completions tool schema can be adapted for API providers that explicitly document OpenAI-compatible tool calling, including DeepSeek. Provider compatibility and model support should be checked against the provider's current documentation before enabling the adapter.

This is local client-side execution. It does not expose the user's SOCKS5 proxy or make localhost reachable from a cloud-only model.
