# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

MCP server (stdio) exposing the FattureInCloud (FIC) API v2 as tools. CTMobi fork of an MIT project (see the README's Credits section); README.md has the user-facing tool list and semantics.

## Commands

No venv is committed; run everything through `uv`:

```bash
uv run --frozen --with pytest pytest -q tests/
uv run --frozen --with pytest pytest -q tests/test_tools_payments.py -k "installment"
```

- Tests are mock-only (no real FIC calls) and must stay green before any PR. `--frozen` runs them on the versions pinned in `uv.lock`, the ones the bundle installs.
- `./scripts/build.sh` builds `dist/fattureincloud.mcpb`. It needs the `mcpb` CLI from npm.
- The bundle uses the MCPB `uv` server type: Claude Desktop installs the dependencies from `pyproject.toml` + `uv.lock` on the user's machine, so one bundle serves every platform. Commit `uv.lock`; CI runs `uv lock --check`.
- Run `./scripts/validate.sh` after `build.sh` whenever tools or versions change.
  - It checks that the versions agree.
  - It imports the packed `server.py` through `uv run --frozen` and compares `list_tools()` with `manifest.json`. It does not launch the stdio server.
  - It needs `mcpb`, `jq`, `unzip` and `uv`. A missing one only prints a warning and skips its check, so the run can still end `OK`; with `VALIDATE_STRICT=1` (as in CI) it fails instead.

## Git workflow

- PRs target `main-ctmobi`, not `main`. `origin/main` is stale; `upstream` (a local remote, if configured) is the original project.
- Conventional commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `ci:`).
- `tests/test_branding.py` fails if a tracked file names the upstream project.
  - Allowed places: `LICENSE`, `CHANGELOG.md`, `AUDIT_REPORT.md`, `tests/test_branding.py` and the README's Credits section.
  - Keep the original copyright line in `LICENSE`. Don't name the upstream in new files such as this one.

## Architecture

- Three flat modules, no package: `server.py` (everything), `cache.py` and `update_check.py` (new-version notice from GitHub Releases). `pyproject.toml` lists them in `py-modules`; the entry point is `server:run`.
- Uses the **low-level** `mcp.server.Server`, not FastMCP. `list_tools()` declares every `Tool` with its JSON schema and `_ann(...)` annotations. `call_tool()` is one big `if name == ...` dispatch.
- `mcp` is pinned `<2`: 2.x removed the `@list_tools()` / `@call_tool()` decorators and the server fails at import. `fattureincloud-python-sdk` is pinned `<3` because the error path reads its exception attributes.
- Config is read from env **at import time** (`FIC_ACCESS_TOKEN`, `FIC_COMPANY_ID`, `FIC_SENDER_EMAIL`), and the SDK API clients (`issued_api`, `received_api`, `info_api`, ...) are module globals.
- `cache.cached(resource)` wraps the registry fetchers (`fetch_cost_centers`, `fetch_revenue_centers`, `fetch_payment_accounts`, `fetch_vat_types`). It caches JSON per `company_id` for 24h and deliberately never persists an empty result, since it can't be told apart from a failed fetch.
- Refusals and errors go back to the client as `_error(message, **extra)`, i.e. `{success: false, error}`.
  - Never return a traceback: print it to stderr.
  - Only an `ApiException` passes its status/reason/body through.

## Adding or changing a tool

Every tool must be added or changed in all of these, or `validate.sh` / the tests fail:

1. the `Tool(...)` in `list_tools()`, with the right `_ann(read_only=..., destructive=..., idempotent=...)`;
2. its branch in `call_tool()`;
3. the `tools` array in `manifest.json` (`name` + `description` only; annotations live in `server.py`);
4. the README tool table (and the tool count in its heading);
5. a `CHANGELOG.md` entry (`- NEW:` / `- FIX:` / `- CHANGE:` under the top `## vX.Y.Z`).

Put caveats the model must know (pagination caps, partial results) in the tool **description**: the model reads that, not the README.

## Versioning and releases

Every merge to `main-ctmobi` that changes the version publishes a GitHub Release with `fattureincloud-X.Y.Z.mcpb` (`.github/workflows/release.yml`). The PR carries the bump, and its title sets the level:

| PR title | Release |
| --- | --- |
| `feat!:`, `fix(scope)!:` (any type with `!`) | major |
| `feat:` | minor |
| `fix:`, `perf:` | patch |
| `docs:`, `test:`, `ci:`, `chore:`, `refactor:`, `style:`, `build:` | none: the version must not change |

- A `BREAKING CHANGE:` footer in the body does not count: use `!` in the title.
- For a release PR run `./scripts/bump.sh patch|minor|major`. It computes the version from the tip of `main-ctmobi`, writes every version point (`pyproject.toml`, `manifest.json`, `server.json` twice, `update_check.__version__`, the top `## vX.Y.Z` of `CHANGELOG.md`) and refreshes `uv.lock`. Then fill that changelog section: it becomes the Release notes.
- The required checks `version` (`release-check.yml`) and `ci` (`ci.yml`) enforce this; `python3 scripts/release_tools.py check-pr --title "..." --base-ref origin/main-ctmobi` runs the same check locally.
- After each Release, upload its `.mcpb` to the organization allowlist in Claude ("Upload new version"): an installed bundle never updates itself.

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
- `amount_gross` is read-only and the SDK's `to_dict()` drops it. Recompose it with `_gross_of` (net + VAT). The installments (`_stored_totals`) are the payable amount, which `_amount_due_of` gives as gross less withholding: never use them as the gross.
- `to_dict()` returns enum members, not strings. Normalize with `_enum_value` / `_payment_status`.
- Rebuild paths must echo lines, `payment_terms.type`, `payment_method` and `ei_data` as stored. Rebuilding from a few fields silently drops data.
  - `update_document` modifies the stored document: when the lines are untouched it echoes them with their `id`, and it leaves the stored amount modifiers out of the PUT.
  - `duplicate_invoice` and `convert_proforma_to_invoice` create a new document: they strip line `id`s and copy the amount modifiers (`_amount_modifiers_of`).
- `options.fix_payments` makes FIC size the installment. The local total ignores ritenuta, cassa, rivalsa, bollo and split payment.
  - Issued-document creation paths always send it.
  - `update_document` sends it only when it rebuilds the installment.
  - `create_received_document` sends no `options`: it builds one explicit installment from net + VAT.
- Received document types are `expense | passive_credit_note | passive_delivery_note | self_invoice` (`credit_note` is only an accepted alias).
- When behaviour is unclear, check the official OpenAPI spec (`fattureincloud/openapi-fattureincloud`). CHANGELOG entries cite its line numbers.

Response field names of the aggregate tools are Italian (`parziale`, `incassato`, `costi_totali`, ...). Keep new fields consistent with the tool they belong to.
