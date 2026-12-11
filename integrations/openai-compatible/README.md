# OpenAI-compatible API adapter

Use `responses-tools.json` with the OpenAI Responses API function-calling flow, or
`chat-completions-tools.json` with the Chat Completions tool-calling flow.

Create one local executor when your application starts, keep it for the full
conversation, and reuse it for every function call:

```python
from integrations.openai_compatible.adapter import create_executor, execute_local_tool

executor = create_executor()
result = await execute_local_tool(executor, function_name, function_arguments)
# On application shutdown:
await executor.close()
```

The persistent executor is important: multi-step research runs keep in-memory task
state while their event history is stored locally. Do not construct a new executor
for each function call; startup recovery marks runs from a previous process as
interrupted.

Keep API credentials in the host application; never put them in the MCP
configuration or plugin archive. DeepSeek may use the OpenAI-compatible schema
only where the selected endpoint and model document tool-call support.

This is local client-side execution. It does not expose the user's SOCKS5 proxy
or make localhost reachable from a cloud-only model.
