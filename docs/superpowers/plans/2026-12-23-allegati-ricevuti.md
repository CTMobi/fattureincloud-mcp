# Allegati sui documenti ricevuti — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Registrare una spesa con il PDF originale del fornitore in una sola chiamata, o aggiungerlo a una spesa già registrata.

**Architecture:** Tutto in `server.py`, come il resto. Un helper legge il file solo dalla cartella impostata, uno lo carica su FIC e restituisce il token; i rami di `create_received_document` e `update_received_document` aggiungono il token al corpo che già inviano e verificano l'esito rileggendo.

**Tech Stack:** Python ≥ 3.10, `mcp.server.Server` low-level, `fattureincloud-python-sdk<3`, pytest con mock.

**Spec:** `docs/superpowers/specs/2026-12-23-allegati-ricevuti-design.md`

## Global Constraints

- Il codice parte da un ramo nuovo su `main-ctmobi` aggiornato, che contiene già quello della issue 22 (#30, unita in `227a59d`). Il piano è stato provato su quel codice.
- Repository pubblico: niente nomi di fornitori, importi, id, percorsi personali o dati reali in codice, test, documenti, commit, PR e issue.
- Il token FIC non si chiede e non si scrive in chat. Ogni scrittura vera la lancia l'utente nel suo terminale, una alla volta. Il connettore FattureInCloud della sessione non si usa per provare il codice.
- Senza `attachment_path` il corpo e le chiamate a FIC restano quelli di oggi.
- Nessun messaggio al chiamante contiene un percorso locale o l'indirizzo dell'allegato.
- Dopo una scrittura riuscita la risposta è sempre `success: true`.
- Test solo con mock. Durante il lavoro si esegue il file nuovo; la suite completa una volta, nel task 4:
  `uv run --frozen --with pytest pytest -q tests/test_tools_attachments.py`

## Decisioni prese qui, da guardare in review

- **Il rifiuto per i documenti dello SDI** in `update_received_document` oggi parla solo di numero e fornitore: si aggiunge l'allegato.
- **`replace_attachment` vale solo se è `true`** (`is True`): un testo come `"false"` non deve sostituire nulla.
- **Una sola frase per il percorso esterno:** la ricevono anche i percorsi che non si riescono a risolvere (byte nullo, collegamenti in cerchio sulle versioni di Python che danno errore).
- **Prova vera su due spese finte**, così non si toccano documenti veri. Una la crea il tool con l'allegato: è il caso d'uso principale, che la spec non provava. L'altra la inserisce l'utente dal pannello con una riga e una rata pagata, come chiede la spec, e su quella si allega e si sostituisce.

## Fatti da conoscere

Verificati sulla versione in `uv.lock` e su Claude Desktop installato.

- `ReceivedDocument.to_dict()` scarta `attachment_url`: si legge dal modello, `response.data.attachment_url`. Per questo i test usano `ReceivedDocument.from_dict(...)`.
- `upload_received_document_attachment(attachment=...)` accetta una stringa (la apre come percorso), i byte (li invia con nome `attachment`, senza estensione) o la coppia `(nome, byte)`. Si usa solo la coppia.
- Claude Desktop non espande una voce `multiple: true` dentro `env`, e lascia `${user_config.x}` se il campo facoltativo non ha un valore.
- `repr()` di un `OSError` non contiene il percorso, il traceback sì: per il log si usa `_failure_reason(e)`, che lo stampa su stderr e restituisce solo il tipo.

## Review Focus

1. Nome di file come lo scrivono i fornitori, con spazi, accenti, trattini lunghi ed estensione `.PDF`: accettato e inviato identico. (Task 1)
2. Rata diversa da quella inviata e allegato mancante insieme: il `warning` li riporta entrambi, il secondo non copre il primo. (Task 2)
3. `attachment_path` vuoto: rifiuto, non una spesa registrata in silenzio senza PDF. `null` vale come assente. (Task 1 e 2)
4. Foto `.jpeg`, che l'API non elenca: rifiuto che dice le estensioni accettate, così basta rinominarla. (Task 1)
5. File senza permesso di lettura: rifiuto senza percorso, con il dettaglio su stderr. (Task 1)

## File

| File | Cosa cambia |
| --- | --- |
| `server.py` | costanti accanto a `EI_CHECK_TIMEOUT` e `SENDER_EMAIL`; due helper prima di `_verify_e_invoice`; i due `Tool` e i due rami |
| `tests/test_tools_attachments.py` | nuovo: tutti i test di questo piano, circa 320 righe (Codacy segnala oltre 500) |
| `manifest.json`, `server.json`, `.env.example` | la nuova impostazione, nel task 1; le descrizioni dei tool nei task 2 e 3 |
| `README.md`, `docs/PRIVACY.md`, `CHANGELOG.md`, file di versione | task 4 |
| `.claude/rules/fic-api.md` | task 5, con l'esito della prova |

---

### Task 1: leggere il file solo dalla cartella impostata

**Files:** Modify: `server.py`, `manifest.json`, `server.json`, `.env.example`. Test: `tests/test_tools_attachments.py`.

**Interfaces:**

- Consumes: `_failure_reason(e) -> str`.
- Produces: `_read_attachment(path) -> tuple[tuple[str, bytes] | None, str | None]`, cioè `((nome, contenuto), None)` oppure `(None, errore)`. Costanti `ATTACHMENTS_DIR`, `ATTACHMENT_EXTENSIONS`, `MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024`, `ATTACHMENT_TIMEOUT = 60`.

- [ ] **Step 1: Scrivere i test**

Fixture `server_module` copiata da `tests/test_tools_received.py`, con in più `FIC_ATTACHMENTS_DIR`. Serve anche caricare il server con un altro valore, quindi la parte comune sta in una funzione:

```python
PDF = b"%PDF-1.4 prova"

def _load(monkeypatch, tmp_path, folder): ...   # env + sys.modules.pop + import_module("server")

@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "Fatture"
    (path / "sub").mkdir(parents=True)
    (path / "a.pdf").write_bytes(PDF)
    return path

@pytest.fixture
def server_module(tmp_path, monkeypatch, folder):
    return _load(monkeypatch, tmp_path, folder)
```

```python
def test_reads_a_file_by_name_or_by_path(server_module, folder):
    (folder / "sub" / "Fattura nº 1 – è.PDF").write_bytes(b"\xef\xbb\xbf" + PDF)
    read = server_module._read_attachment
    for path in ("a.pdf", str(folder / "a.pdf"), "sub/../a.pdf"):
        assert read(path) == (("a.pdf", PDF), None)
    assert read("sub/Fattura nº 1 – è.PDF")[0][0] == "Fattura nº 1 – è.PDF"

def test_the_name_sent_is_the_one_of_the_resolved_file(server_module, folder):
    (folder / "link.pdf").symlink_to("a.pdf")
    assert server_module._read_attachment("link.pdf")[0][0] == "a.pdf"

@pytest.mark.parametrize("value", ["", "Fatture", "${user_config.attachments_dir}"])
def test_off_without_an_absolute_folder(tmp_path, monkeypatch, value):
    file, error = _load(monkeypatch, tmp_path, value)._read_attachment("a.pdf")
    assert file is None and "FIC_ATTACHMENTS_DIR" in error

def test_folder_from_home_symlinked_or_missing(tmp_path, monkeypatch, folder):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Link").symlink_to(folder)
    for value in ("~/Fatture", tmp_path / "Link"):
        server = _load(monkeypatch, tmp_path, value)
        for path in ("a.pdf", "~/Fatture/a.pdf"):
            assert server._read_attachment(path) == (("a.pdf", PDF), None)
    error = _load(monkeypatch, tmp_path, tmp_path / "Assente")._read_attachment("a.pdf")[1]
    assert "non esiste" in error and str(tmp_path) not in error

def test_outside_the_folder_the_answer_never_changes(server_module, folder, tmp_path):
    near = tmp_path / "Fatture-old"
    near.mkdir()
    (near / "a.pdf").write_bytes(PDF)
    (folder / "out.pdf").symlink_to(near / "a.pdf")
    paths = ["../Fatture-old/a.pdf", "../Fatture-old/assente.pdf", str(near / "a.pdf"),
             str(near / "a.txt"), "out.pdf", "a\0.pdf"]
    errors = {server_module._read_attachment(p)[1] for p in paths}
    assert len(errors) == 1 and "fuori dalla cartella" in errors.pop()
```

`test_refused_files`, parametrizzato: prepara il file nella cartella e verifica `file is None`, il testo atteso nell'errore e l'assenza di `str(folder)`.

| `attachment_path` | contenuto | nell'errore |
| --- | --- | --- |
| `assente.pdf` | non esiste | `non c'è` |
| `sub.pdf` | è una cartella | `non c'è` |
| `vuoto.pdf` | `b""` | `vuoto` |
| `nota.txt`, `foto.jpeg` | `b"x"` | `.jpg` |
| `finto.pdf` | `b"MZ" + b"x" * 2000 + b"%PDF"` | `non è un PDF` |
| `grande.zip` | 11 byte, con `MAX_ATTACHMENT_BYTES` portato a 10 | `supera` |
| `""`, `5` | | `attachment_path` |

```python
def test_link_to_another_type_and_pipe_are_refused(server_module, folder):
    (folder / "nota.txt").write_bytes(b"x")
    (folder / "link.pdf").symlink_to("nota.txt")
    assert "Tipo di file" in server_module._read_attachment("link.pdf")[1]
    os.mkfifo(folder / "pipe.pdf")            # solo se hasattr(os, "mkfifo")
    assert "non c'è" in server_module._read_attachment("pipe.pdf")[1]

def test_unreadable_file_keeps_the_path_on_stderr(server_module, folder, capsys):
    denied = PermissionError(13, "Permission denied", str(folder / "a.pdf"))
    with patch.object(Path, "open", side_effect=denied):
        error = server_module._read_attachment("a.pdf")[1]
    assert "log del server" in error and str(folder) not in error
    assert "a.pdf" in capsys.readouterr().err

def test_manifest_passes_one_optional_folder():
    manifest = json.loads((Path(__file__).parent.parent / "manifest.json").read_text())
    option = manifest["user_config"]["attachments_dir"]
    assert option["type"] == "directory" and option["required"] is False
    assert not option.get("multiple"), "Claude Desktop does not expand a list inside env"
    env = manifest["server"]["mcp_config"]["env"]
    assert env["FIC_ATTACHMENTS_DIR"] == "${user_config.attachments_dir}"
```

- [ ] **Step 2: Eseguirli.** Atteso: FAIL, `_read_attachment` non esiste.

- [ ] **Step 3: Implementare `_read_attachment(path)` in `server.py`**, con le costanti e `ATTACHMENTS_DIR = os.getenv("FIC_ATTACHMENTS_DIR", "")`. Controlli nell'ordine della spec. Scelte che i test da soli non dicono:
  - un argomento che non è una stringa, o è vuoto, si rifiuta prima di ogni altra operazione sul percorso;
  - `os.path.expanduser` sulla cartella e sull'argomento: su una stringa non solleva mai, a differenza di `Path.expanduser`;
  - `(folder / argomento).resolve()`: un percorso assoluto sostituisce la cartella, quindi nome, percorso relativo e assoluto passano dalla stessa riga;
  - `OSError`, `RuntimeError` e `ValueError` nella risoluzione valgono come "fuori";
  - `is_file()` sul file risolto e poi il suo metodo `open("rb")`, non la funzione `open()`: è quello che il test sostituisce. L'ordine conta, perché aprire una pipe bloccherebbe il server. Una sola `read(MAX_ATTACHMENT_BYTES + 1)`, e dimensione e `%PDF` si guardano su quei byte;
  - il messaggio a funzione spenta nomina sia l'impostazione "Attachments folder" sia `FIC_ATTACHMENTS_DIR`.

- [ ] **Step 4: Aggiungere l'impostazione.** In `manifest.json` la voce `env` e, prima di `update_check`:

```json
"attachments_dir": {
  "type": "directory",
  "title": "Attachments folder (optional)",
  "description": "The only folder, subfolders included, from which supplier invoices can be read and attached to received documents. Leave empty to turn attachments off.",
  "required": false
}
```

  In `server.json` una voce di `environmentVariables` con `"format": "filepath"`, `isRequired` e `isSecret` a `false`. In `.env.example`, tra le opzionali, `# FIC_ATTACHMENTS_DIR=~/Fatture`.

- [ ] **Step 5: Eseguire i test e `mcpb validate manifest.json`.** Atteso: PASS.

- [ ] **Step 6: Commit** — `feat: legge gli allegati solo dalla cartella impostata (#28)`

---

### Task 2: `create_received_document` con l'allegato

**Files:** Modify: `server.py`, `manifest.json` (descrizione del tool). Test: `tests/test_tools_attachments.py`.

**Interfaces:**

- Consumes: `_read_attachment(path)`, `ATTACHMENT_TIMEOUT`.
- Produces: `_upload_attachment(file: tuple[str, bytes]) -> tuple[str | None, str | None]`, cioè `(token, None)` o `(None, errore)`. L'errore dice che cosa è andato storto, chi chiama aggiunge che cosa non è stato scritto. Nei test: fixture `fic`, `_call`, `_doc`, `URL`.

- [ ] **Step 1: Scrivere i test**

```python
URL = "https://example.invalid/a.pdf"
RATE = {"id": 3, "amount": 10.0, "due_date": "2026-01-10", "status": "not_paid"}

@pytest.fixture
def fic(server_module):
    """Tutta `received_api` finta: chi non si aspetta chiamate guarda `method_calls`."""
    api = MagicMock()
    api.upload_received_document_attachment.return_value.data.attachment_token = "tok"
    with patch.object(server_module, "received_api", api):
        yield api

def _call(server, tool, **arguments):
    return json.loads(asyncio.run(server.call_tool(tool, arguments))[0].text)

def _doc(**over):
    return ReceivedDocument.from_dict({
        "id": 99, "type": "expense", "invoice_number": "N-1", "e_invoice": False,
        "amount_net": 10.0, "amount_vat": 0.0, "entity": {"id": 7, "name": "Acme Ltd"},
        "payments_list": [RATE], **over})

def _create(server, fic, created=None, stored=None, **arguments):
    """`created` è l'esito della creazione, `stored` la rilettura; un'eccezione li fa fallire."""
    fic.create_received_document.side_effect = [created or MagicMock(data=_doc())]
    fic.get_received_document.side_effect = [stored or MagicMock(data=_doc(attachment_url=URL))]
    return _call(server, "create_received_document", **{
        "supplier_name": "Acme Ltd", "amount_net": 10, "date": "2026-01-10",
        "attachment_path": "a.pdf", **arguments})
```

```python
def test_upload_sends_name_and_content(server_module):
    # il metodo vero dell'SDK: con i soli byte il nome partirebbe senza estensione
    # call_api(method, url, header_params, body, post_params): param_serialize ha già unito
    # filename e file in post_params
    client = server_module.received_api.api_client
    with patch.object(client, "call_api", side_effect=ApiException(status=422, reason="No")) as call:
        token, error = server_module._upload_attachment(("a.pdf", PDF))
    assert token is None and "422" in error
    assert call.call_args.args[4] == [("filename", "a.pdf"), ("attachment", ("a.pdf", PDF, "application/pdf"))]
    assert call.call_args.kwargs["_request_timeout"] == 60
```

| Test | Situazione | Verifiche |
| --- | --- | --- |
| `test_create_attaches_the_file` | tutto bene | `attachment is True`, `attachment_name == "a.pdf"`, nessun `warning`, `URL` assente dalla risposta; un caricamento con `("a.pdf", PDF)`; `attachment_token == "tok"` nel corpo |
| `test_create_without_a_file_is_unchanged` | `attachment_path=None` | nessuno dei due campi in risposta, nessun token nel corpo, unica chiamata `create_received_document` |
| `test_create_checks_the_file_before_any_call` | `assente.pdf` con `cost_center`, `paid_date`, `payment_account`; `fetch_cost_centers` e `resolve_payment_account` finti | `success is False`, nessuno dei due chiamato, `fic.method_calls` vuoto |
| `test_create_stops_when_the_upload_fails` | `ApiException(422)`; token `None` | `La spesa non è stata creata` nell'errore, creazione mai chiamata |
| `test_create_that_fails_after_the_upload` | 422; 502; `ConnectionResetError("/percorso/locale")` | una sola creazione tentata; `list_received_documents` nell'errore solo per gli ultimi due; `/percorso` mai |
| `test_create_without_a_confirmed_attachment` | rilettura senza allegato; rilettura che solleva. In entrambi la rata salvata vale 5.0 | `success is True`, `attachment` `False` e poi `None`; nel `warning` sia `La rata salvata differisce` sia `non registrarla di nuovo`; nel primo caso anche `update_received_document` |

- [ ] **Step 2: Eseguirli.** Atteso: FAIL.

- [ ] **Step 3: Implementare `_upload_attachment(file)`**: `filename=file[0]`, `attachment=file`, `_request_timeout=ATTACHMENT_TIMEOUT`. Ogni eccezione diventa un errore con `_failure_reason(e)`; anche un token assente è un errore.

- [ ] **Step 4: Modificare il ramo di `create_received_document`**
  - `_read_attachment` è la prima istruzione, prima di `fetch_cost_centers`.
  - Il caricamento è l'ultima cosa prima della creazione.
  - Se la creazione solleva: senza file, o con `ApiException` 4xx, si rilancia e risponde il gestore di oggi. Negli altri casi l'errore dice che la spesa può esserci già e di cercarla con `list_received_documents` prima di riprovare.
  - La rilettura (`get_received_document`, `fieldset="detailed"`) si fa solo con un file. Il suo avviso si unisce al `warning` già presente, non lo sostituisce.

- [ ] **Step 5: Dichiarare l'argomento** nel `Tool`: stringa, `minLength: 1`, facoltativa. La descrizione dice che è un nome o un percorso dentro la cartella scelta nelle impostazioni e che un file trascinato in chat non è raggiungibile. Quella del tool dice di indicare il nome del file quando si chiede conferma, e di non registrare di nuovo la spesa davanti a un `warning`. In `manifest.json` si aggiorna la descrizione.

- [ ] **Step 6: Eseguire i test del file, più `tests/test_e2e_cost_centers.py` e `tests/test_tools_payments.py -k create_received`.** Atteso: PASS.

- [ ] **Step 7: Commit** — `feat: create_received_document allega la fattura originale (#28)`

---

### Task 3: `update_received_document` allega e sostituisce

**Files:** Modify: `server.py`, `manifest.json` (descrizione del tool). Test: `tests/test_tools_attachments.py`.

**Interfaces:**

- Consumes: `_read_attachment`, `_upload_attachment`, `_received_update_warnings(before, after, entity, wanted, removed)`, `_corrected_supplier(stored, name, vat_number)`; nei test `fic`, `_call`, `_doc`, `URL`.
- Produces: niente per altri task.

- [ ] **Step 1: Scrivere i test**

```python
def _update(server, fic, before, after=None, put_error=None, **arguments):
    fic.get_received_document.side_effect = [
        r if isinstance(r, Exception) else MagicMock(data=r) for r in (before, after or before)]
    fic.modify_received_document.side_effect = put_error
    fic.list_received_documents.return_value = MagicMock(data=[], last_page=1)
    return _call(server, "update_received_document",
                 **{"document_id": 99, "attachment_path": "a.pdf", **arguments})
```

| Test | Situazione | Verifiche |
| --- | --- | --- |
| `test_update_attaches_the_file_alone` | nessun altro campo | `changes == {}`, `attachment is True`, nessun `warning`; nel corpo token, `entity.id` e rata salvati, senza `invoice_number` né `items_list` |
| `test_update_attaches_the_file_with_a_number` | anche `invoice_number` | numero e token nello stesso PUT, `changes` con il numero |
| `test_update_refuses_without_uploading` | allegato presente, senza `replace_attachment` e con il testo `"false"`; `e_invoice` `True` e poi `None`, con `replace_attachment: true` | errore con `replace_attachment` nei primi due casi, poi `SDI`, `e_invoice`; né caricamento né PUT |
| `test_update_refuses_before_any_call` | file assente; `replace_attachment` senza file; nessun campo | `fic.method_calls` vuoto |
| `test_update_replaces_the_attachment` | con `replace_attachment`: indirizzo nuovo; identico; nessun allegato prima | `attachment is True`; `rimasto quello di prima` nel `warning` solo nel secondo caso |
| `test_update_without_a_confirmed_attachment` | rilettura senza allegato; rilettura che solleva | `success is True`, `attachment` `False` e poi `None`, `warning` presente |
| `test_update_stops_when_the_upload_fails` | `ApiException(500)` | `non è stato modificato` nell'errore, nessun PUT |
| `test_update_that_fails_after_the_upload` | PUT con 422 | errore, un solo PUT, nessuna rilettura |

- [ ] **Step 2: Eseguirli.** Atteso: FAIL.

- [ ] **Step 3: Modificare il ramo di `update_received_document`**
  - Il file si legge insieme alla validazione dei campi, prima di leggere il documento. `replace_attachment` senza file è un rifiuto. "Nessun campo da correggere" nomina anche `attachment_path`.
  - Dopo i rifiuti della issue 22 e la scelta del fornitore: se `before_doc.attachment_url` c'è e `replace_attachment` non è `True`, rifiuto. Dice che serve la conferma dell'utente e che il file attuale non si recupera da qui.
  - "Nessuna modifica" vale solo senza un file. Il caricamento sta subito prima del PUT e il token entra in `data`.
  - `attachment` parte da `None` e si aggiorna solo se la rilettura riesce. I due avvisi (non risulta allegato, può essere rimasto quello di prima) stanno accanto a `_received_update_warnings`, che non cambia.
  - `message` elenca `attachment` tra le modifiche.

- [ ] **Step 4: Dichiarare i due argomenti.** `attachment_path` come nel task 2. `replace_attachment` è booleano, solo su richiesta dell'utente, e la descrizione dice che il vecchio file non si recupera da qui. Le annotazioni del tool non cambiano. Aggiornare anche `manifest.json`.

- [ ] **Step 5: Eseguire i test del file e `tests/test_tools_received.py`.** Atteso: PASS.

- [ ] **Step 6: Commit** — `feat: update_received_document allega o sostituisce la fattura originale (#28)`

---

### Task 4: documentazione, versione, verifiche

**Files:** Modify: `README.md`, `docs/PRIVACY.md`, `CHANGELOG.md`, file di versione.

- [ ] **Step 1: README.** Righe dei due tool nella tabella; `FIC_ATTACHMENTS_DIR` nella tabella di configurazione; una sezione "Attaching the original invoice" con un esempio e: cartella unica e funzione spenta se manca, estensioni e 20 MB, file in chat non raggiungibili, `replace_attachment`, documenti SDI esclusi, campi `attachment` e `attachment_name`. In "Privacy & Data Handling" una riga sui file letti. Il numero dei tool non cambia.
- [ ] **Step 2: `docs/PRIVACY.md`.** Il software legge file solo dalla cartella scelta dall'utente, solo quando gli si chiede di allegarne uno, e li invia ai server di FattureInCloud. Aggiornare "Effective date".
- [ ] **Step 3: Versione.** `./scripts/bump.sh minor`, poi le voci `- NEW:` in `CHANGELOG.md`: un argomento per tool, la nuova impostazione, i rifiuti.
- [ ] **Step 4: Verifiche.** Suite completa, `./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh`, `python3 scripts/release_tools.py check-pr --title "feat: allega la fattura originale ai documenti ricevuti (#28)" --base-ref origin/main-ctmobi`. Atteso: tutto verde.
- [ ] **Step 5: Commit** — `docs: allegati sui ricevuti e versione nuova (#28)`

---

### Task 5: prova vera, prima del merge

La lancia l'utente nel suo terminale, dal checkout del ramo, con `FIC_ACCESS_TOKEN` e `FIC_COMPANY_ID` nell'ambiente. Tre scritture su due spese finte, che poi cancella dal pannello. Gli `id` non si riportano in chat né nel repository.

- [ ] **Step 1: Preparare** una cartella con due PDF qualsiasi, diversi tra loro e che non siano fatture vere, `prova-1.pdf` e `prova-2.pdf`:

```bash
export FIC_ATTACHMENTS_DIR=~/prova-allegati
prova() { uv run --frozen python -c 'import asyncio, json, sys, server
print(asyncio.run(server.call_tool(sys.argv[1], json.loads(sys.argv[2])))[0].text)' "$@"; }
```

- [ ] **Step 2: Creare una spesa con l'allegato**, già pagata. Al posto di `CONTO` un nome da `prova list_payment_accounts '{}'`. Atteso: `attachment: true`, rata `paid` con quel conto, nessun `warning`; dal pannello si apre `prova-1.pdf`.

```bash
prova create_received_document '{"supplier_name": "Prova allegati", "amount_net": 1, "paid_date": "2026-01-10", "payment_account": "CONTO", "attachment_path": "prova-1.pdf"}'
```

- [ ] **Step 3: Allegare a una spesa già registrata.** L'utente ne inserisce una dal pannello, con almeno una riga e una rata pagata da un conto, senza allegato. `ID` è il suo. Prima si controlla che sia adatta, in sola lettura: atteso `righe 1 | rate pagate con conto 1 | allegato False`, o più righe e rate. Con zero righe o zero rate pagate con conto la prova non vale.

```bash
uv run --frozen python -c 'import sys, server
d = server.received_api.get_received_document(company_id=server.COMPANY_ID, document_id=int(sys.argv[1]), fieldset="detailed").data
print("righe", len(d.items_list or []), "| rate pagate con conto", sum(p.paid_date is not None and p.payment_account is not None for p in d.payments_list or []), "| allegato", bool(d.attachment_url))' ID
```

```bash
prova update_received_document '{"document_id": ID, "attachment_path": "prova-1.pdf"}'
```

  Atteso: `attachment: true`, nessun `warning`. Il tool confronta da solo righe, rate, conto, data e importi prima e dopo il PUT, e nel `warning` elenca ciò che è cambiato (issue 8). Gli stessi dati si guardano nel pannello.

- [ ] **Step 4: Sostituire.** Prima si guarda se l'indirizzo cambia da solo, in sola lettura e senza stamparlo. Ogni riga ha due codici e una data: il primo codice è per l'indirizzo intero, il secondo senza i parametri finali, la data è quella dell'ultima modifica del documento.

```bash
indirizzo() { uv run --frozen python -c 'import hashlib, sys, server
from urllib.parse import urlsplit
d = server.received_api.get_received_document(company_id=server.COMPANY_ID, document_id=int(sys.argv[1]), fieldset="detailed").data
u = d.attachment_url or ""
print(*(hashlib.sha256(x.encode()).hexdigest()[:8] for x in (u, urlsplit(u).path)), d.updated_at)' "$1"; }
indirizzo ID; indirizzo ID
```

  Poi il comando qui sotto senza `replace_attachment`: atteso un rifiuto, nessuna scrittura. Infine:

```bash
prova update_received_document '{"document_id": ID, "attachment_path": "prova-2.pdf", "replace_attachment": true}'
```

  Atteso: come allo step 3, e nel pannello c'è solo `prova-2.pdf`. Poi ancora `indirizzo ID`, per vedere quale codice è cambiato e se è cambiata la data.

- [ ] **Step 5: Decidere sull'esito**
  - Righe, rate, conto, data o importi cambiati: fermarsi e rivedere il corpo del PUT con l'utente.
  - Il `warning` "rimasto quello di prima" si tiene solo se l'indirizzo è uguale nelle prime due letture e diverso dopo la sostituzione. Se si comporta così solo il secondo codice, si confronta l'indirizzo senza parametri. Altrimenti si toglie con il suo test, e dopo una sostituzione la risposta dice di controllare dal pannello.
  - La data dell'ultima modifica non cambia dopo la sostituzione: il controllo dopo il caricamento non vede un file sostituito da altri. Si scrive nella spec come limite.
  - Il pannello mostra ancora `prova-1.pdf`, o entrambi: fermarsi e rivedere `replace_attachment` con l'utente.

- [ ] **Step 6: Scrivere l'esito** nella spec, in `.claude/rules/fic-api.md` e nelle issue 8 e 28, senza dati del documento. L'utente cancella le due spese finte dal pannello.
- [ ] **Step 7: Commit** — `docs: esito della prova vera sugli allegati (#28)`
