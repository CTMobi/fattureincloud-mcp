# CLAUDE.md

<!-- Maintainers: this file loads in every session, so keep only what every task needs. What matters for some files only goes in .claude/rules/ with a `paths` frontmatter. -->

MCP server (stdio) exposing the FattureInCloud (FIC) API v2 as tools. CTMobi fork of an MIT project. README.md has the user-facing tool list and semantics.

## Commands

No venv is committed: run everything through `uv`. `--frozen` uses the versions pinned in `uv.lock`, the ones the bundle installs.

```bash
# full suite
uv run --frozen --with pytest pytest -q tests/
# one topic
uv run --frozen --with pytest pytest -q tests/test_tools_payments.py -k "installment"
# build and check dist/fattureincloud.mcpb (needs mcpb from npm, jq, unzip, uv)
./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh
```

- Without `VALIDATE_STRICT=1`, `validate.sh` skips the checks whose tool is missing and can still end `OK`.
- When a dependency changes, edit `pyproject.toml` and `requirements.txt` together (`release-check` compares them), then run `uv lock` and commit `uv.lock`.

## Working on a change

- While iterating, run the tests for what you changed. Run the full suite once at the end; it must be green before a PR. Run `build.sh` and `validate.sh` when tools, versions or dependencies change. Don't benchmark or re-run passing tests unless asked.
- A change to what is sent to FIC (documents, payments, VAT) needs more care: a wrong body alters real accounting data. Assert the request body in a test and check the field in the official OpenAPI spec.
- Tests mock the SDK and never call FIC. A FattureInCloud connector available in the session runs the installed release on a real account, not this checkout: don't use it to try out a change, and never write through it unless the user asks.
- Do what was asked. If you notice other worthwhile work, list it at the end and leave it alone.

## Git and releases

- Branch from `main-ctmobi` and target it with PRs, not `main`: `origin/main` is stale. `upstream` (a local remote, if configured) is the original project.
- Commits and PR titles are Conventional Commits. The PR title sets the release level, and every merge that changes the version publishes a GitHub Release:

| PR title | Release |
| --- | --- |
| any type with `!` (`feat!:`, `fix(scope)!:`) | major |
| `feat:` | minor |
| `fix:`, `perf:` | patch |
| `docs:`, `test:`, `ci:`, `chore:`, `refactor:`, `style:`, `build:` | none: the version must not change |

- A `BREAKING CHANGE:` footer does not count: use `!` in the title.
- For a release PR run `./scripts/bump.sh patch|minor|major` instead of editing versions by hand. Then fill the `## vX.Y.Z` section it adds to `CHANGELOG.md` (`- NEW:` / `- FIX:` / `- CHANGE:`): it becomes the Release notes.
- The checks `version` and `ci` are required. Run the first one locally with `python3 scripts/release_tools.py check-pr --title "..." --base-ref origin/main-ctmobi`.
- An installed bundle never updates itself. After a Release, remind the user to upload its `.mcpb` to the organization allowlist in Claude ("Upload new version").
- `tests/test_branding.py` fails if a tracked file names the upstream project outside `LICENSE`, `CHANGELOG.md`, `AUDIT_REPORT.md`, that test and the README's Credits section. Keep the original copyright line in `LICENSE`.

## Architecture

- Three flat modules, no package: `server.py` (everything), `cache.py`, and `update_check.py` (new-version notice from GitHub Releases). A new module must be added to `py-modules` in `pyproject.toml`, or the installed package lacks it. The entry point is `server:run`.
- `server.py` uses the **low-level** `mcp.server.Server`, not FastMCP: `list_tools()` declares every tool and `call_tool()` is one big `if name == ...` dispatch.
- `mcp` is pinned `<2` because 2.x removed the `@list_tools()` / `@call_tool()` decorators. `fattureincloud-python-sdk` is pinned `<3` because the error path reads its exception attributes.
- The `FIC_*` credentials are read from env **at import time**, and the SDK API clients (`issued_api`, `received_api`, `info_api`, ...) are module globals.
- `cache.cached(resource)` caches the registry fetchers (`fetch_vat_types`, `fetch_payment_accounts`, ...) as JSON per `company_id` for 24h. It deliberately never persists an empty result, which can't be told apart from a failed fetch.
- The bundle uses the MCPB `uv` server type: Claude Desktop installs the dependencies on the user's machine, so one bundle serves every platform.

## Path-specific rules

These load when you read or edit a matching file. A grep, `sed -i` or a script does not load them: if that is how you change `server.py`, read them first:

- `.claude/rules/tools.md`: the places a tool must be declared, errors, response fields.
- `.claude/rules/fic-api.md`: FIC API pitfalls that silently lose or corrupt data.
- `.claude/rules/tests.md`: the fixture every `server` test needs.
