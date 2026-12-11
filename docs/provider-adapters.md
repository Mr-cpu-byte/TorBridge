# Provider adapter strategy

TorBridge has one local tool contract and provider-specific connection formats.

## Local MCP clients
The same STDIO server can be launched by MCP-capable desktop clients. Configuration templates are under `integrations/providers/`:
- Codex / supported ChatGPT desktop MCP hosts
- Claude Desktop
- Cursor
- VS Code

## Local API hosts
For API applications that own the model request and execute function calls locally:
- OpenAI Responses API and Chat Completions: `integrations/openai-compatible/`
- DeepSeek: use the OpenAI-compatible schema only where the selected DeepSeek endpoint/model documents tool-call support.
- Gemini API: `integrations/gemini/`

Official references:
- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [DeepSeek tool calls](https://api-docs.deepseek.com/guides/tool_calls/)
- [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Claude MCP connectors](https://docs.anthropic.com/en/docs/agents-and-tools/mcp)

## Cloud-hosted chat interfaces
A local STDIO process is not directly reachable by a cloud-hosted chat UI. ChatGPT web and Claude cloud require a supported remote MCP endpoint or secure tunnel. TorBridge 0.1 intentionally has no public relay; the future relay must expose only narrow authenticated MCP tools and must never publish the local SOCKS5 or Tor control port.

## Compatibility rule
Do not claim universal support based only on a provider name. Verify the exact client, API endpoint, model, transport and approval behavior before marking an adapter as supported.
