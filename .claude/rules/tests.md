---
paths:
  - "tests/**/*.py"
---

# Tests

`server` reads env at import, so every test module that exercises it has a `server_module` fixture. Copy an existing one rather than importing `server` at module top level. It:

1. sets the `FIC_*` env vars and `FIC_CACHE_DIR=tmp_path`;
2. deletes `server` and `cache` from `sys.modules` and re-imports `server`;
3. mocks the SDK with `patch.object(server.<api>, "<method>")`.

Tests call `asyncio.run(server.call_tool(name, args))` and assert the JSON in the returned `TextContent`. For writes, also assert the body sent, through the mock's `call_args.kwargs`.
