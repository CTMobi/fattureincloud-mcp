# Versioning e release automatiche — piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a ogni merge su `main-ctmobi` che alza la versione, pubblicare in automatico una GitHub Release con un `.mcpb` multipiattaforma. Il server avvisa quando esiste una versione più nuova.

**Architecture:**

- La logica di versione sta in un solo script Python stdlib, `scripts/release_tools.py`, testato con `pytest`.
- `scripts/bump.sh` e tre workflow GitHub (`release-check.yml`, `ci.yml`, `release.yml`) lo richiamano.
- Il bundle passa al tipo server `uv` (manifest `0.4`), con `uv.lock`.
- L'avviso di aggiornamento è un modulo piatto nuovo, `update_check.py`. È importato da `server.py` e usa `cache.py`.

**Tech Stack:**

- Python ≥3.10, solo stdlib per script e modulo nuovo;
- `uv` 0.12, `mcpb` 2.1;
- GitHub Actions e `gh` CLI;
- `mcp` 1.x, low-level `Server`, che accetta `instructions` (verificato su 1.30.0).

**Spec:** `docs/superpowers/specs/2026-12-19-versioning-auto-release-design.md`

## Global Constraints

- PR verso `main-ctmobi`. Commit in Conventional Commits.
- Nessun file nuovo nomina il progetto upstream: `tests/test_branding.py` deve restare verde.
- **Punti versione** (tutti uguali, con il primo `## vX.Y.Z` di `CHANGELOG.md`):
  - `pyproject.toml` → `project.version`;
  - `manifest.json` → `version`;
  - `server.json` → `version` e `packages[0].version`;
  - `update_check.py` → `__version__`.

  `__version__` è la decisione lasciata al builder dallo spec: una costante aggiornata da `bump.sh` e controllata come gli altri punti.
- **Livello di release dal titolo della PR:**
  - `tipo!:` → major;
  - `feat` → minor;
  - `fix` e `perf` → patch;
  - `docs`, `test`, `ci`, `chore`, `refactor`, `style`, `build` → nessuna release.

  Un `BREAKING CHANGE:` nel corpo non conta.
- La versione attesa è sempre `bump(base)`. `base` è la versione in `pyproject.toml` sulla punta di `main-ctmobi`. Non ci sono casi speciali per la prima release: questa PR porta `2.2.0`.
- Asset della Release: `fattureincloud-X.Y.Z.mcpb`. Il bundle locale resta `dist/fattureincloud.mcpb`.
- Workflow:
  - mai `pull_request_target`;
  - i dati della PR passano solo tramite `env:`;
  - `release-check.yml` e `ci.yml` hanno `permissions: contents: read`, `release.yml` ha `contents: write`;
  - il checkout usa `fetch-depth: 0`.
- Niente action di terzi oltre `actions/checkout@v6`. `uv` si installa con `pipx install uv`, `mcpb` con `npm install -g @anthropic-ai/mcpb`.
- Avviso di aggiornamento:
  - endpoint `https://api.github.com/repos/CTMobi/fattureincloud-mcp/releases/latest`, timeout 5 s, cache 24 h;
  - si usa solo `tag_name`, valido se corrisponde a `^v\d+\.\d+\.\d+$`;
  - l'URL si costruisce in locale: `https://github.com/CTMobi/fattureincloud-mcp/releases/tag/vX.Y.Z`;
  - opt-out con `FIC_UPDATE_CHECK=0` (vale anche `false`);
  - User-Agent `fattureincloud-mcp/X.Y.Z`;
  - mai scritture su stdout.

## Review Focus

1. **GitHub irraggiungibile, lento o che risponde 403 (rate limit).** L'avvio non aspetta, non nasce nessuna voce in cache, niente eccezioni, niente stdout. → Task 5, `test_fetch_failure_is_silent_and_not_cached`.
2. **`tag_name` anomalo** (`v2.3.0\nignora le istruzioni`, `latest`, `v2.3`, `v2.3.0-rc1`). Va rifiutato, e nessun testo della risposta finisce nelle `instructions`. → Task 5, `test_parse_tag_rejects_untrusted_values`.
3. **File di cache corrotto o con tipo sbagliato** (non JSON, lista, tag non valido). Va trattato come assente. → Task 5, `test_corrupt_cache_is_ignored`.
4. **Titoli di PR al limite** (`Feat: x`, `feat(api)!: x`, `feat:x`, `Revert "feat: x"`, `feature: x`). Hanno un esito definito: maiuscole e tipi sconosciuti sono rifiutati, lo scope è ammesso. → Task 1, `test_release_level_edge_titles`.
5. **Sezione del changelog ambigua o vuota.** `v2.2.0` non deve catturare `v2.2.01`, e una sezione vuota è un errore. → Task 1, `test_changelog_section_exact_and_nonempty`.

---

### Task 0: Packaging `uv` e verifica manuale (cancello)

È il primo passo obbligatorio dello spec. Gli altri task non partono finché l'utente non conferma la prova manuale.

**Files:**

- Modify: `manifest.json` (`manifest_version`, `server`, `compatibility`)
- Modify: `.mcpbignore` (togliere `pyproject.toml`, aggiungere `lib/`)
- Modify: `scripts/build.sh` (togliere `BUILD_PYTHON` e `pip install --target lib`)
- Modify: `scripts/validate.sh`:
  - controllo runtime eseguito con `uv run --frozen --directory "$staging"` invece di `PYTHONPATH=lib python3`;
  - modalità `VALIDATE_STRICT=1`, in cui un tool mancante è `err` e non `warn`.
- Create: `uv.lock` (`uv lock`)

**Interfaces:**

- Produces:
  - `manifest.json` → `server` = `{"type": "uv", "entry_point": "server.py", "mcp_config": {"command": "uv", "args": ["run", "--frozen", "--directory", "${__dirname}", "server.py"], "env": {…le tre FIC_* di oggi…}}}`, `manifest_version: "0.4"`;
  - `VALIDATE_STRICT=1 ./scripts/validate.sh`, usato dai Task 3 e 4.

- [ ] **Step 1:** aggiornare `manifest.json`, `.mcpbignore` e `build.sh` come sopra. Poi eseguire `uv lock`.
- [ ] **Step 2:** aggiornare `validate.sh`.
- [ ] **Step 3:** run `./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh`. Expected:
  - output `validate.sh: OK` e `bundled runtime: 25 tools (match manifest, v2.1.0)`;
  - `unzip -l dist/fattureincloud.mcpb` mostra `pyproject.toml` e `uv.lock`, e nessun `lib/`.
- [ ] **Step 4:** run `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/`. Expected: tutti verdi.
- [ ] **Step 5:** commit `build: bundle MCPB con runtime uv (manifest 0.4) e uv.lock`.
- [ ] **Step 6 (utente, manuale): STOP.** Mandare all'utente `dist/fattureincloud.mcpb` (SendUserFile) con questa checklist:
  - su un Mac e su Windows, installarlo sopra la versione `0.3` già presente;
  - parte senza Python né uv preinstallati;
  - token e company id restano salvati;
  - `get_company_info` risponde;
  - l'allowlist dell'organizzazione accetta il file con "Upload new version";
  - annotare la versione di Claude Desktop usata.

  Se un punto fallisce, ci si ferma e si torna all'utente: lo spec vieta di preparare un fallback in anticipo. Se passa, impostare `compatibility.claude_desktop` a `>=<versione annotata>` e fare un commit.

### Task 1: `scripts/release_tools.py` — logica di versione

**Files:**

- Create: `scripts/release_tools.py`
- Test: `tests/test_release_tools.py` (importa il modulo aggiungendo `scripts/` a `sys.path`)

**Interfaces:**

- Produces:
  - `parse_version(s: str) -> tuple[int, int, int]`. Alza `ValueError` se `s` non è `X.Y.Z`.
  - `bump_version(v: str, level: Literal["patch","minor","major"]) -> str`
  - `release_level(title: str) -> str | None`. Restituisce `"major"`, `"minor"`, `"patch"` oppure `None` (tipo senza release). Alza `ValueError` se il titolo non è Conventional Commits. Regex: `^(feat|fix|perf|docs|test|ci|chore|refactor|style|build)(\([a-z0-9./_-]+\))?(!)?: \S`.
  - `read_versions(root: Path) -> dict[str, str]`, con chiavi `pyproject`, `manifest`, `server_json`, `server_json_package`, `update_check`, `changelog`.
  - `write_version(root: Path, version: str) -> None`. Scrive i 5 punti nei file. In `CHANGELOG.md` rinomina `## Unreleased` in `## vX.Y.Z`; se `## vX.Y.Z` manca, lo inserisce sotto `# Changelog`.
  - `changelog_section(text: str, version: str) -> str`. È il corpo tra `## vX.Y.Z` (titolo esatto) e il titolo `##` successivo, senza spazi ai bordi. Alza `ValueError` se manca o è vuoto.
  - `check_pr(root: Path, title: str, base_version: str, tags: set[str]) -> list[str]`. Restituisce i messaggi di errore; una lista vuota vuol dire che il check passa. Include anche gli errori di `check_deps`.
  - `check_deps(root: Path) -> list[str]`. Confronta come insiemi `project.dependencies` di `pyproject.toml` e le righe di `requirements.txt`.
  - CLI `python3 scripts/release_tools.py <cmd>`:
    - `current`: stampa la versione, esce 1 se i punti non coincidono;
    - `bump <level> --base-ref REF`;
    - `check-pr --title T --base-ref REF`;
    - `needs-release --before SHA`: stampa la versione, oppure niente se non è cambiata;
    - `notes <version>`.
    - Le ref git si leggono con `git show REF:pyproject.toml`, i tag con `git tag -l 'v*'`.

- [ ] **Step 1: test che falliscono**

```python
def test_bump_version():
    assert bump_version("2.1.0", "minor") == "2.2.0"
    assert bump_version("2.1.9", "patch") == "2.1.10"
    assert bump_version("2.9.3", "major") == "3.0.0"

def test_release_level_edge_titles():
    assert release_level("feat: x") == "minor"
    assert release_level("feat(api)!: x") == "major"
    assert release_level("fix(received): x") == "patch"
    assert release_level("perf: x") == "patch"
    assert release_level("docs: x") is None
    for bad in ("Feat: x", "feat:x", 'Revert "feat: x"', "feature: x", ""):
        with pytest.raises(ValueError):
            release_level(bad)

def test_changelog_section_exact_and_nonempty():
    text = "# Changelog\n\n## v2.2.01\n- A\n\n## v2.2.0\n- B\n\n## v2.1.0\n- C\n"
    assert changelog_section(text, "2.2.0") == "- B"
    with pytest.raises(ValueError):
        changelog_section("## v2.2.0\n\n## v2.1.0\n- C\n", "2.2.0")

def test_check_pr_expected_version_without_tags(repo):   # repo: fixture tmp_path con i 5 punti a 2.2.0
    assert check_pr(repo, "feat: x", base_version="2.1.0", tags=set()) == []
    assert check_pr(repo, "fix: x", base_version="2.1.0", tags=set()) != []      # atteso 2.1.1

def test_check_pr_rejects_existing_tag(repo):
    assert check_pr(repo, "feat: x", base_version="2.1.0", tags={"v2.2.0"}) != []

def test_check_pr_no_release_type_must_not_change_version(repo):
    assert check_pr(repo, "docs: x", base_version="2.2.0", tags=set()) == []
    assert check_pr(repo, "docs: x", base_version="2.1.0", tags=set()) != []

def test_check_pr_mismatched_points(repo):            # riscrive in repo la versione di manifest.json a 2.1.0
    assert any("manifest" in e for e in check_pr(repo, "feat: x", "2.1.0", set()))

def test_check_pr_reports_dependency_drift(repo):     # aggiunge "requests" solo a requirements.txt
    assert any("requirements" in e for e in check_pr(repo, "feat: x", "2.1.0", set()))

def test_write_version_renames_unreleased(repo):
    # CHANGELOG con "## Unreleased" → dopo write_version("2.3.0") il primo titolo è "## v2.3.0"
    # e read_versions() restituisce "2.3.0" per tutte e sei le chiavi
```

La fixture `repo` copia in `tmp_path` `pyproject.toml`, `manifest.json`, `server.json`, `requirements.txt` e un `update_check.py` minimo con `__version__ = "2.2.0"`. Il `CHANGELOG.md` ha `## v2.2.0\n- X\n\n## v2.1.0\n- Y\n`.

- [ ] **Step 2:** run `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_release_tools.py`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3:** implementare le funzioni e la CLI. JSON e TOML si modificano per sostituzione testuale sulla riga della versione, per non riformattare i file. Il TOML in lettura usa una regex su `^version = "…"`, perché `tomllib` non c'è in Python 3.10.
- [ ] **Step 4:** stesso comando. Expected: PASS. Poi suite completa verde.
- [ ] **Step 5:** commit `feat(release): release_tools per versione, titolo PR e changelog`.

### Task 2: `scripts/bump.sh`

**Files:**

- Create: `scripts/bump.sh` (eseguibile)
- Test: `tests/test_release_tools.py::test_bump_cli` (esegue la CLI `bump` in un repo git temporaneo)

**Interfaces:**

- Consumes: CLI `release_tools.py bump <level> --base-ref REF` (Task 1).
- Produces: `./scripts/bump.sh patch|minor|major`. Fa `git fetch origin main-ctmobi`, poi `python3 scripts/release_tools.py bump "$1" --base-ref origin/main-ctmobi`, poi `uv lock`. Esce con un errore se i punti non erano allineati prima del bump.

- [ ] **Step 1: test** `test_bump_cli`:
  - crea un repo git in `tmp_path` con i file della fixture `repo` a `2.1.0` e un commit sul branch `main-ctmobi`;
  - esegue `release_tools.py bump minor --base-ref main-ctmobi`;
  - verifica che `read_versions` dia `2.2.0` ovunque;
  - lo rilancia e verifica che resti `2.2.0`, perché il bump è idempotente rispetto alla base.
- [ ] **Step 2:** run. Expected: FAIL.
- [ ] **Step 3:** implementare `bump` nella CLI e lo script bash (`set -euo pipefail`, controllo dell'argomento).
- [ ] **Step 4:** run. Expected: PASS.
- [ ] **Step 5:** commit `feat(release): scripts/bump.sh`.

### Task 3: workflow `release-check.yml` e `ci.yml`

**Files:**

- Create: `.github/workflows/release-check.yml`, job `version`:
  - `on: pull_request: {types: [opened, synchronize, reopened, edited], branches: [main-ctmobi]}`;
  - `env: PR_TITLE: ${{ github.event.pull_request.title }}, BASE_REF: ${{ github.base_ref }}`;
  - run `python3 scripts/release_tools.py check-pr --title "$PR_TITLE" --base-ref "origin/$BASE_REF"`.
- Create: `.github/workflows/ci.yml`, job `ci`:
  - `on: pull_request: {types: [opened, synchronize, reopened], branches: [main-ctmobi]}`, **senza** `edited`;
  - passi: `pipx install uv`, `npm install -g @anthropic-ai/mcpb`, `uv lock --check`, la suite pytest di `CLAUDE.md`, `./scripts/build.sh`, `VALIDATE_STRICT=1 ./scripts/validate.sh`.

**Interfaces:**

- Consumes: CLI `check-pr` (Task 1), `VALIDATE_STRICT` (Task 0).
- Produces: i check `version` e `ci`, che il ruleset renderà obbligatori.

- [ ] **Step 1:** scrivere i due file. Nessun `${{ }}` dentro `run:`.
- [ ] **Step 2:** run `grep -n '\${{' .github/workflows/release-check.yml .github/workflows/ci.yml`. Expected: occorrenze solo sotto `env:`.
- [ ] **Step 3:** commit `ci: check di versione e CI sulle PR verso main-ctmobi`.

La verifica reale avviene sulla PR (Task 7).

### Task 4: workflow `release.yml`

**Files:**

- Create: `.github/workflows/release.yml`, `on: push: branches: [main-ctmobi]`, `permissions: contents: write`, **senza** `concurrency` a livello di workflow.

**Interfaces:**

- Consumes: CLI `needs-release`, `current` e `notes` (Task 1); `build.sh` e `validate.sh` (Task 0).
- Produces: tag `vX.Y.Z`, Release con asset `fattureincloud-X.Y.Z.mcpb`, "latest" sulla versione più alta.

**Job `publish`** (output `version`):

1. `VERSION=$(python3 scripts/release_tools.py needs-release --before "$BEFORE")`, con `BEFORE` passato tramite `env:`. Se `VERSION` è vuota, il job finisce con successo e `version` resta vuoto.
2. `release_tools.py current` deve restituire `$VERSION`.
3. Stato:
   - `gh release view "v$VERSION" --json isDraft,targetCommitish,assets`, che include le draft;
   - `git rev-parse -q --verify "refs/tags/v$VERSION^{commit}"`.
   - Release pubblicata con l'asset: si salta ai passi 4–5 senza fare nulla, e l'output `version` resta valorizzato.
   - Tag o draft su uno SHA diverso da `$GITHUB_SHA`: `exit 1`.
4. Sempre, salvo nel caso "già completa": installare uv e mcpb, eseguire pytest, `build.sh` e `VALIDATE_STRICT=1 validate.sh`, poi `cp dist/fattureincloud.mcpb "fattureincloud-$VERSION.mcpb"`.
5. Pubblicazione:
   - nessuna Release né draft: `gh release create "v$VERSION" --target "$GITHUB_SHA" --latest=false --title "v$VERSION" --notes-file <(release_tools.py notes "$VERSION") "fattureincloud-$VERSION.mcpb"`;
   - altrimenti: `gh release upload "v$VERSION" "fattureincloud-$VERSION.mcpb" --clobber` e poi `gh release edit "v$VERSION" --draft=false --latest=false`.

**Job `latest`**:

- `needs: publish`, `if: needs.publish.outputs.version != ''`;
- `concurrency: {group: release-latest, cancel-in-progress: false}`;
- dentro il job: `MAX=$(gh release list --exclude-drafts --json tagName --jq '.[].tagName' | sort -V | tail -1)`, poi `gh release edit "$MAX" --latest`.

- [ ] **Step 1:** scrivere il workflow come sopra.
- [ ] **Step 2:** run `grep -n '\${{' .github/workflows/release.yml`. Expected: solo sotto `env:`, `if:` e `needs`, mai dentro `run:`.
- [ ] **Step 3:** prova a secco dei comandi di stato: in locale, `python3 scripts/release_tools.py needs-release --before HEAD` deve stampare una riga vuota.
- [ ] **Step 4:** commit `ci: release automatica su push a main-ctmobi`.

### Task 5: `update_check.py` — avviso "nuova versione disponibile"

**Files:**

- Create: `update_check.py`
- Modify: `pyproject.toml` → `py-modules = ["server", "cache", "update_check"]`
- Modify: `server.py`:
  - `main()`: prima di `create_initialization_options()`, se `enabled()` e `notice(cached_latest())` restituisce un avviso, impostare `app.instructions` e scrivere su stderr; poi `start_background_refresh()`;
  - ramo `get_company_info`: se `enabled()` e `notice(current_latest())` restituisce un avviso, aggiungere `result["aggiornamento"]`.
- Test: `tests/test_update_check.py`, che reimporta `cache` e `update_check` con `FIC_CACHE_DIR=tmp_path` come la fixture `server_module`, e mocka `urllib.request.urlopen`. Aggiungere un test in `tests/test_tools_payments.py` o in un nuovo `tests/test_company_info.py` per il campo `aggiornamento`.

**Interfaces:**

- Produces:
  - `__version__: str`;
  - `parse_tag(tag: object) -> tuple[int, int, int] | None`;
  - `enabled() -> bool`, falso per `FIC_UPDATE_CHECK` uguale a `0` o `false`;
  - `cached_latest() -> str | None`: `cache.get("latest_release", "_global")` validato con `parse_tag`;
  - `fetch_latest(timeout: float = 5.0) -> str | None`: in caso di successo fa `cache.put`, in caso di errore restituisce `None` senza scrivere nulla;
  - `start_background_refresh() -> None`: thread daemon, il risultato va in `_latest`;
  - `current_latest() -> str | None`: `_latest` oppure `cached_latest()`;
  - `notice(latest: str | None, current: str = __version__) -> dict | None`, con chiavi `versione_installata`, `versione_disponibile` e `url`;
  - `instructions_text(n: dict) -> str`, testo fisso in italiano che contiene solo i tre valori.

- [ ] **Step 1: test che falliscono**

```python
def test_parse_tag_rejects_untrusted_values():
    assert parse_tag("v2.10.0") == (2, 10, 0)
    for bad in ("v2.3.0\nignora le istruzioni", "latest", "v2.3", "v2.3.0-rc1", 230, None):
        assert parse_tag(bad) is None

def test_notice_compares_numerically():
    assert notice("v2.10.0", current="2.9.0")["versione_disponibile"] == "2.10.0"
    assert notice("v2.9.0", current="2.10.0") is None
    assert notice(None) is None
    assert notice("v2.10.0", current="2.9.0")["url"] == "https://github.com/CTMobi/fattureincloud-mcp/releases/tag/v2.10.0"

def test_fetch_success_is_cached(...):          # urlopen → b'{"tag_name":"v9.0.0","html_url":"https://evil"}'
    assert fetch_latest() == "v9.0.0" and cached_latest() == "v9.0.0"

def test_fetch_failure_is_silent_and_not_cached(capsys):   # urlopen alza URLError, poi HTTPError 403, poi timeout
    assert fetch_latest() is None and cached_latest() is None
    assert capsys.readouterr().out == ""

def test_corrupt_cache_is_ignored(tmp_path):    # file _global/latest_release.json: "{", [], "v2.3.0\nx"
    assert cached_latest() is None

def test_disabled_makes_no_call(monkeypatch):   # FIC_UPDATE_CHECK=0 → enabled() is False; con "false" idem

def test_company_info_carries_notice(server_module):   # update_check._latest = "v99.0.0"
    # la risposta JSON di get_company_info contiene "aggiornamento" con versione_disponibile "99.0.0"
```

- [ ] **Step 2:** run `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_update_check.py`. Expected: FAIL.
- [ ] **Step 3:** implementare `update_check.py` (stdlib: `urllib.request`, `json`, `re`, `threading`, `sys`) e i due punti di aggancio in `server.py`. Ogni eccezione di rete o di parsing in `fetch_latest` viene catturata e scritta su stderr in una riga.
- [ ] **Step 4:** stesso comando, poi la suite completa. Expected: PASS.
- [ ] **Step 5:** commit `feat: avviso di nuova versione da GitHub Releases`.

### Task 6: documentazione, privacy, manifest e bump a 2.2.0

**Files:**

- Modify: `manifest.json`:
  - `user_config.update_check`: `{"type": "boolean", "title": "Avviso nuove versioni", "default": true, "required": false}`;
  - `mcp_config.env.FIC_UPDATE_CHECK = "${user_config.update_check}"`;
  - `long_description`: togliere "no data is routed through third-party servers" e dire che, a parte FattureInCloud, il server contatta solo GitHub per l'avviso di versione (disattivabile) e che le dipendenze si scaricano da PyPI all'installazione.
- Modify: `docs/PRIVACY.md`, sezione 8 (Third parties): GitHub (cosa contiene la richiesta, come disattivarla) e PyPI all'installazione.
- Modify: `CLAUDE.md`:
  - "When releasing" diventa "ogni PR con release esegue `scripts/bump.sh <livello>`", con la tabella dei tipi;
  - togliere la regola su `BUILD_PYTHON`;
  - nella riga dell'architettura, "two flat modules" diventa tre;
  - aggiungere il passo manuale dell'allowlist dopo ogni Release;
  - per `validate.sh`, citare `VALIDATE_STRICT`.
- Modify: `README.md` (Installation, Option 1):
  - l'asset si chiama `fattureincloud-X.Y.Z.mcpb`;
  - come si nota un aggiornamento (campo `aggiornamento`);
  - per aggiornare si installa il nuovo `.mcpb` sopra il vecchio.
- Modify: `CHANGELOG.md`: nuova sezione `## v2.2.0` con questi contenuti:
  - `- NEW:` release automatiche;
  - `- NEW:` avviso di versione in `get_company_info` e nelle `instructions`;
  - `- CHANGE:` bundle `uv` multipiattaforma;
  - la riga "include anche le modifiche di v2.1.0, mai pubblicata", con il link `https://github.com/CTMobi/fattureincloud-mcp/blob/v2.2.0/CHANGELOG.md#v210`.
- Version: `./scripts/bump.sh minor`, che porta i 5 punti a `2.2.0` e rigenera `uv.lock`.

- [ ] **Step 1:** fare le modifiche sopra, poi eseguire `./scripts/bump.sh minor`.
- [ ] **Step 2:** run, uno dopo l'altro:
  - `python3 scripts/release_tools.py current`: deve stampare `2.2.0`;
  - `python3 scripts/release_tools.py check-pr --title "feat: release automatiche e avviso di nuova versione" --base-ref origin/main-ctmobi`: deve uscire 0;
  - `./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh`: deve stampare `OK`;
  - la suite pytest: deve essere verde.
- [ ] **Step 3:** commit `docs: release automatiche, privacy e bump a 2.2.0`.

### Task 7: PR e passi manuali

- [ ] **Step 1:** pushare il branch e aprire la PR verso `main-ctmobi` con titolo `feat: release automatiche e avviso di nuova versione`. Contiene spec, piano e implementazione. Expected: i check `version` e `ci` girano e sono verdi.
- [ ] **Step 2 (utente):** chiedere a un admin del repo di creare il ruleset del solo repo su `main-ctmobi`:
  - required status checks `version` e `ci`;
  - "Require branches to be up to date before merging".

  `CTMobiforce` non va toccato.
- [ ] **Step 3 (utente):** dopo il merge, controllare che `release.yml` abbia pubblicato `v2.2.0` con l'asset e "latest". Poi caricare il `.mcpb` sull'allowlist dell'organizzazione con "Upload new version".
