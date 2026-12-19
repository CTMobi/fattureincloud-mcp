# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

MCP server (stdio) exposing the FattureInCloud (FIC) API v2 as tools. CTMobi fork of `aringad/fattureincloud-mcp` (MIT); README.md has the user-facing tool list and semantics.

## Commands

No venv is committed; run everything through `uv`:

```bash
uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/
uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_tools_payments.py -k "installment"
```

- Tests are mock-only (no real FIC calls) and must stay green before any PR.
- `./scripts/build.sh` builds `dist/fattureincloud.mcpb`. It needs the `mcpb` CLI from npm.
- `build.sh` prefers `python3.12`, the interpreter Claude Desktop uses. Override it with `BUILD_PYTHON`.
- `./scripts/validate.sh` checks version coherence and that the packed bundle starts and serves exactly the tools in `manifest.json`. Run it after `build.sh` whenever tools or versions change.

## Git workflow

- PRs target `main-ctmobi`, not `main`. `origin/main` is stale; `upstream` (a local remote, if configured) is the original Mediaform repo.
- Conventional commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `ci:`).
- `tests/test_branding.py` fails if an upstream merge brings Mediaform branding back. Keep Mediaform's line in `LICENSE`.

## Architecture

- Two flat modules, no package: `server.py` (everything) and `cache.py`. `pyproject.toml` lists them in `py-modules`; the entry point is `server:run`.
- Uses the **low-level** `mcp.server.Server`, not FastMCP. `list_tools()` declares every `Tool` with its JSON schema and `_ann(...)` annotations. `call_tool()` is one big `if name == ...` dispatch.
- `mcp` is pinned `<2`: 2.x removed the `@list_tools()` / `@call_tool()` decorators and the server fails at import. `fattureincloud-python-sdk` is pinned `<3` because the error path reads its exception attributes.
- Config is read from env **at import time** (`FIC_ACCESS_TOKEN`, `FIC_COMPANY_ID`, `FIC_SENDER_EMAIL`), and the SDK API clients (`issued_api`, `received_api`, `info_api`, ...) are module globals.
- `cache.cached(resource)` wraps the registry fetchers (`fetch_cost_centers`, `fetch_revenue_centers`, `fetch_payment_accounts`, `fetch_vat_types`). It caches JSON per `company_id` for 24h and deliberately never persists an empty result, since it can't be told apart from a failed fetch.
- Refusals and errors go back to the client as `_error(message, **extra)`, i.e. `{success: false, error}`.
  - Never return a traceback: print it to stderr.
  - Only an `ApiException` passes its status/reason/body through.
  - Exception: the unknown-tool fallback at the end of `call_tool()` still returns plain text.

## Adding or changing a tool

Every tool must be added or changed in all of these, or `validate.sh` / the tests fail:

1. the `Tool(...)` in `list_tools()`, with the right `_ann(read_only=..., destructive=..., idempotent=...)`;
2. its branch in `call_tool()`;
3. the `tools` array in `manifest.json` (`name` + `description` only; annotations live in `server.py`);
4. the README tool table (and the tool count in its heading);
5. a `CHANGELOG.md` entry (`- NEW:` / `- FIX:` / `- CHANGE:` under the top `## vX.Y.Z`).

Put caveats the model must know (pagination caps, partial results) in the tool **description**: the model reads that, not the README.

When releasing, bump the version in `pyproject.toml`, `manifest.json`, `server.json` (two places) and the top `## v` heading of `CHANGELOG.md`.

## Testing pattern

`server` reads env at import. So every test module that exercises `server` has a `server_module` fixture that:

1. sets the `FIC_*` env vars and `FIC_CACHE_DIR=tmp_path`;
2. deletes `server` and `cache` from `sys.modules` and re-imports them;
3. mocks the SDK with `patch.object(server.<api>, "<method>")`.

Tests call `asyncio.run(server.call_tool(name, args))` and assert the JSON in the returned `TextContent`. Copy an existing fixture rather than importing `server` at module top level.

## FattureInCloud API pitfalls (all hit in practice)

- A PUT replaces arrays wholesale. Send the **whole** `payments_list` / `items_list` with only the intended entries changed, or the others are lost.
- SDK request models default `type` and `show_totals`. Echo the document's own values in every modify body, or a credit note becomes an invoice.
- VAT is chosen by `vat.id`; `vat.value` is read-only. Resolve rates with `resolve_vat_type` / `resolve_vat_id`, and refuse ambiguous 0% rates rather than guessing.
- `amount_gross` is read-only and the SDK's `to_dict()` drops it. Recompose it from net + VAT, or read totals from the installments (`_stored_totals`).
- `to_dict()` returns enum members, not strings. Normalize with `_enum_value` / `_payment_status`.
- Rebuild paths (`update_document`, `duplicate_invoice`, `convert_proforma_to_invoice`) must echo lines, `payment_terms.type`, `payment_method`, `ei_data` and amount modifiers as stored. Rebuilding from a few fields silently drops data.
- Creation paths send `options.fix_payments` so FIC sizes the installment. The local total ignores ritenuta, cassa, rivalsa, bollo and split payment.
- Received document types are `expense | passive_credit_note | passive_delivery_note | self_invoice` (`credit_note` is only an accepted alias).
- When behaviour is unclear, check the official OpenAPI spec (`fattureincloud/openapi-fattureincloud`). CHANGELOG entries cite its line numbers.

Response field names of the aggregate tools are Italian (`parziale`, `incassato`, `costi_totali`, ...). Keep new fields consistent with the tool they belong to.
