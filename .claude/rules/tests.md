---
paths:
  - "tests/**/*.py"
---

# Tests

`server` reads env at import, so every test module that exercises it has a `server_module` fixture. Copy an existing one rather than importing `server` at module top level. It:

1. sets the `FIC_*` env vars and `FIC_CACHE_DIR=tmp_path`;
2. deletes `server` and `cache` from `sys.modules` and re-imports `server`;
3. mocks the SDK with `patch.object(server.<api>, "<method>")`.

`get_company_info` and the server startup also run `update_check`, which calls GitHub in a background thread and keeps the result in memory. A test that reaches them sets `FIC_UPDATE_CHECK=0`. If it tests the notice itself, it deletes `update_check` from `sys.modules` too and mocks `urllib.request.urlopen`, as the fixture in `tests/test_update_check.py` does.

Tests call `asyncio.run(server.call_tool(name, args))` and assert the JSON in the returned `TextContent`. For writes, also assert the body sent, through the mock's `call_args.kwargs`.
