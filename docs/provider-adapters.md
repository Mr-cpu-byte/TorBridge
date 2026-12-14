# Provider adapter strategy

TorBridge exposes one canonical local tool contract through the official MCP SDK
and thin function-calling adapters for API hosts.

## Local MCP clients

The same STDIO server can be launched by MCP-capable desktop clients. Configuration
templates are under `integrations/providers/`:

- Codex and supported ChatGPT desktop MCP hosts
- Claude Desktop
- Cursor
- VS Code

These clients receive the full MCP tool set, including multi-source research and
run controls.

## Local API hosts

For applications that own the model request and execute function calls locally:

- OpenAI Responses API and Chat Completions: `integrations/openai-compatible/`
- DeepSeek: use the OpenAI-compatible schema only where the selected endpoint and
  model document tool-call support.
- Gemini API: `integrations/gemini/`

Both adapters use the stable `torbridge.provider_adapters` import surface. Add
TorBridge's `src` directory to `PYTHONPATH`, create one `LocalToolExecutor`
per host application, and reuse it for the entire conversation. It owns active
research tasks and the bounded in-memory result cache; creating a fresh executor
for each tool call loses access to those active tasks and result bodies. Separate
host processes do not yet share a single research execution service.

Example:

```python
executor = create_executor()
result = await execute_local_tool(executor, function_name, function_arguments)
await executor.close()
```

The schemas are kept in sync by contract tests. They expose local connection
status, allowlisted public technical-documentation GETs, bounded research over
1–5 validated URLs, run status/results, pause/resume/cancel controls, and
read-only status for the locally packaged Arti process. Starting and stopping Arti
remain operator-only local actions and are deliberately not exposed as model tools.
Arti status requires a verified local bundle; it does not expose a remote control
port or support arbitrary destinations. Use TorBridge only where Tor use is permitted.

Official references:

- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [DeepSeek tool calls](https://api-docs.deepseek.com/guides/tool_calls/)
- [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Claude MCP connectors](https://docs.anthropic.com/en/docs/agents-and-tools/mcp)

## Cloud-hosted chat interfaces

A local STDIO process is not directly reachable by a cloud-hosted chat UI. ChatGPT
web and Claude cloud require a supported remote MCP endpoint or secure tunnel.
TorBridge 0.1 intentionally has no public relay; a future relay must expose only
narrow authenticated MCP tools and must never publish the local SOCKS5 or Tor
control port.

## Compatibility rule

Do not claim universal support based only on a provider name. Verify the exact
client, API endpoint, model, transport and approval behavior before marking an
adapter as supported.
