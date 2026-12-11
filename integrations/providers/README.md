# Provider setup templates

Replace `<TORBRIDGE_PROJECT_PATH>` with the absolute source directory. These files are templates, not proof of a connected account.

- Codex: merge `codex.toml` into the Codex MCP configuration.
- Claude Desktop: merge the `mcpServers` object from `claude-desktop.json`.
- Cursor: merge the `mcpServers` object from `cursor.json`.
- VS Code: merge `servers.torbridge` into the MCP servers configuration supported by the installed version.
- Gemini API: use the function declarations and local adapter under `integrations/gemini/`.

Local STDIO clients can launch the process. ChatGPT web and Claude cloud need a supported remote MCP endpoint or secure tunnel; TorBridge 0.1 has no relay. Do not expose port 9050 or bind the MCP process to `0.0.0.0`.
