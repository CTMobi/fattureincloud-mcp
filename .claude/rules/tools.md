---
paths:
  - "server.py"
  - "manifest.json"
---

# MCP tools

## Adding or changing a tool

Update all of these:

1. the `Tool(...)` in `list_tools()`, with the right `_ann(read_only=..., destructive=..., idempotent=...)`;
2. its branch in `call_tool()`;
3. the `tools` array in `manifest.json` (`name` + `description` only; annotations live in `server.py`);
4. the README tool table, and the tool count in its heading;
5. the `CHANGELOG.md` entry.

`validate.sh` compares only the tool names of 1 and 3. Nothing checks the README, so a missing row goes unnoticed.

Put caveats the model must know (pagination caps, partial results) in the tool **description**: the model reads that, not the README.

## Responses

- Refusals and errors go back to the client as `_error(message, **extra)`, i.e. `{success: false, error}`.
- Never return a traceback: print it to stderr. Only an `ApiException` passes its status/reason/body through.
- Response field names of the aggregate tools are Italian (`parziale`, `incassato`, `costi_totali`, ...). Keep new fields consistent with the tool they belong to.
