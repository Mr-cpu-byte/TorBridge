# Gemini API adapter

Use `function-declarations.json` as function declarations in the local host application. When Gemini returns a function call, pass its `name` and `args` to `execute_local_tool()` in `adapter.py`, then return the result to Gemini as the function response.

The adapter must run in a local application that owns the Gemini API request. It does not let the Gemini cloud service call a user's localhost process. A future authenticated TorBridge relay would be required for a cloud-only Gemini client.
