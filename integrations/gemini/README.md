# Gemini API adapter

Use `function-declarations.json` as function declarations in the local host
application. Add TorBridge's `src` directory to `PYTHONPATH`, create one
executor at application startup, and reuse it for every function call:

```python
from torbridge.provider_adapters import create_executor, execute_local_tool

executor = create_executor()
result = await execute_local_tool(executor, function_name, function_args)
# On application shutdown:
await executor.close()
```

The persistent executor owns active research tasks and local run state. Do not
create a new executor for each function call; startup recovery marks runs from a
previous process as interrupted.

The adapter must run in a local application that owns the Gemini API request. It
does not let the Gemini cloud service call a user's localhost process. A future
authenticated TorBridge relay would be required for a cloud-only Gemini client.
