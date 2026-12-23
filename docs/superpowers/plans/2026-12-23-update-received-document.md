# `update_received_document` — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un tool che corregge numero fattura, nome e partita IVA del fornitore di un documento ricevuto già registrato, e dice che cosa è cambiato davvero.

**Architecture:** Tutto in `server.py`, come il resto. Quattro helper puri decidono che fornitore inviare; il ramo in `call_tool()` legge, rifiuta, scrive e rilegge; due helper producono gli avvisi (differenze e doppioni). Il task 1, una lettura vera, blocca gli altri.

**Tech Stack:** Python ≥ 3.10, `mcp.server.Server` low-level, `fattureincloud-python-sdk<3`, pytest con mock.

**Spec:** `docs/superpowers/specs/2026-12-23-update-received-document-design.md`

## Global Constraints

- Il codice (dal task 2) parte dopo il merge di quello della issue 20, confermato dall'utente: tocca gli stessi file.
- Repository pubblico: niente nomi di fornitori, importi, id o numeri reali in codice, test, documenti, commit, PR e issue.
- Ogni scrittura vera la conferma l'utente, una alla volta. Il connettore FattureInCloud della sessione non si usa per provare il codice. Il token non si chiede e non si scrive in chat: i comandi che lo usano li lancia l'utente nel suo terminale.
- Ogni rifiuto esce con `_error(...)` prima di scrivere. Dopo un PUT riuscito la risposta è sempre `success: true`.
- Test solo con mock. Durante il lavoro si esegue il file nuovo, la suite completa una volta nel task 6:
  `uv run --frozen --with pytest pytest -q tests/test_tools_received.py`
- Le righe del documento (`items_list`) non si inviano mai, come in `set_payment`. Il PUT sostituisce gli array che riceve; un campo omesso dovrebbe restare com'è, e per le righe lo conferma solo la prova vera del task 6, prima del merge.

## Decisioni prese qui, da guardare in review

- **Caratteri rifiutati:** `not value.isprintable()`, controllato prima di togliere gli spazi ai bordi. Oltre a `\n` e `\t` ferma gli spazi speciali e i caratteri invisibili che arrivano copiando da un PDF: un numero salvato così non si ritrova più con una ricerca.
- **Valore vuoto:** è vuoto anche ciò che non ha lettere né cifre. `-` come partita IVA si rifiuta se è passato, e vale come assente se è già sul documento.
- **Doppioni:** la ricerca usa numero e fornitore inviati, così parte anche se la rilettura fallisce.

## Fatti dell'SDK che i test con `MagicMock` nascondono

Verificati sulla versione in `uv.lock`. Per questo i test usano `ReceivedDocument.from_dict(...)`.

- `ReceivedDocument.to_dict()` scarta `attachment_url`: si legge dal modello, `response.data.attachment_url`.
- `Entity` ha `default_payment_terms_type: standard` di default: c'è su ogni `entity` letta e viaggia in ogni PUT. Non è un dato del fornitore: non va tra i campi rimossi né tra le differenze, come `created_at` e `updated_at`.
- `to_dict()` toglie i `None`: un `e_invoice` nullo risulta assente. `False` resta.

## Review Focus

1. Testo copiato da un PDF, con uno spazio speciale o un carattere invisibile: rifiuto che nomina il campo, prima ancora di leggere. (Task 3)
2. Partita IVA segnaposto (`-`) già sul documento: vale come assente, quindi il nome si corregge senza doverla ripassare, e il `-` non compare né tra i campi rimossi né negli avvisi. (Task 2 e 4)
3. Piano a più rate con stati e conti diversi: si rimandano tutte, comprese le `reversed`. (Task 3)
4. FIC riporta `0` o una lista vuota dove prima il campo mancava: nessun falso avviso. (Task 4)
5. Stesso numero di fattura da un fornitore diverso: non è un doppione. (Task 5)

## File

| File | Cosa cambia |
| --- | --- |
| `server.py` | sei helper dopo `_payment_entry` (~riga 276), `Tool` dopo `create_received_document` (~1175), ramo in fondo a `call_tool()` (~2490) |
| `tests/test_tools_received.py` | nuovo: tutti i test di questo piano |
| `manifest.json`, `README.md`, `CHANGELOG.md` | task 3; README anche nel task 6, con l'esito della prova |
| spec | esito della lettura preliminare |
| file di versione | li scrive `./scripts/bump.sh minor` nel task 6 |

---

### Task 1: lettura preliminare (blocca gli altri)

**Files:** Modify: spec, sezione "Lettura preliminare, prima del codice".

- [x] **Step 1: L'utente sceglie due documenti**, uno arrivato dallo SDI e uno inserito a mano, e lancia nel suo terminale, con `FIC_ACCESS_TOKEN` e `FIC_COMPANY_ID` nell'ambiente. È sola lettura e non stampa dati del documento:

```bash
uv run --frozen python -c "
import sys, server
for i in map(int, sys.argv[1:]):
    d = server.received_api.get_received_document(company_id=server.COMPANY_ID, document_id=i, fieldset='detailed').data
    print('e_invoice', d.e_invoice, '| locked', d.locked, '| allegato', bool(d.attachment_url), '| entity.id', bool(d.entity and d.entity.id))
" ID_SDI ID_MANUALE
```

  Atteso: `e_invoice True` sul primo, `e_invoice False` sul secondo. `None` vuol dire assente.

- [x] **Step 2: Scrivere l'esito nella spec**, senza id. Se sul documento manuale `e_invoice` è `None`, fermarsi: la regola sui rifiuti si rivede con l'utente.

- [x] **Step 3: Commit** — `docs: esito della lettura preliminare per update_received_document (#22)`

---

### Task 2: scegliere il fornitore da inviare

**Files:** Modify: `server.py`; Create: `tests/test_tools_received.py`

**Interfaces:**

- Produces:
  - `_text_key(value: str | None) -> str`: solo lettere e cifre, `casefold()`; `""` per `None`.
  - `_same_vat_number(a: str | None, b: str | None) -> bool`: chiavi uguali, oppure una è l'altra preceduta da due lettere. Con una chiave vuota è `False`.
  - `_same_supplier(a: dict, b: dict) -> bool`: due `entity` con lo stesso nome (chiave non vuota) o la stessa partita IVA.
  - `_corrected_supplier(stored: dict | None, name: str | None, vat_number: str | None) -> tuple[dict | None, list[str], str | None]`: `entity` da inviare, campi rimossi in ordine alfabetico, errore. Applica la tabella della spec; l'errore nomina l'argomento che manca. Un campo salvato vuoto, o con un segnaposto senza lettere né cifre come `-`, non conta tra i rimossi.

- [ ] **Step 1: Creare il file di test**

```python
"""Mock-only tests for update_received_document. No real FIC API calls."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import ApiException
from fattureincloud_python_sdk.models.received_document import ReceivedDocument


@pytest.fixture
def server_module(tmp_path, monkeypatch):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    monkeypatch.setenv("FIC_SENDER_EMAIL", "test@example.invalid")
    for mod in ("server", "cache"):
        sys.modules.pop(mod, None)
    return importlib.import_module("server")


ACME = {"id": 7, "name": "Acme SRL", "vat_number": "IT00000000001",
        "tax_code": "00000000001", "address_city": "Milano"}
NO_VAT = {"id": 7, "name": "Acme SRL", "address_city": "Milano"}
NO_NAME = {"id": 7, "vat_number": "IT1"}
NEW = {"name": "Beta Ltd", "vat_number": "IE0000002X"}
RATE = {"id": 3, "amount": 610.0, "due_date": "2026-02-10", "status": "paid",
        "paid_date": "2026-01-12", "payment_account": {"id": 110, "type": "bank"}}


def _doc(**over):
    """Il modello vero dell'SDK, non un MagicMock: vedi i fatti dell'SDK nel piano."""
    doc = {
        "id": 99, "type": "expense", "invoice_number": "OLD-1", "date": "2026-01-10",
        "description": "Licenze", "category": "Software", "rc_center": "IT",
        "amount_net": 500.0, "amount_vat": 110.0, "e_invoice": False, "entity": ACME,
        "items_list": [{"id": 1, "name": "Licenza", "qty": 1, "net_price": 500.0}],
        "payments_list": [RATE], "attachment_url": "https://example.invalid/a.pdf",
    }
    doc.update(over)
    return ReceivedDocument.from_dict({k: v for k, v in doc.items() if v is not None})


@pytest.mark.parametrize("a, b, same", [
    ("it 000-1", "IT0001", True), ("CHE-123.456.789", "che123456789", True),
    ("DE123", "123", True), ("123", "DE123", True), ("FRAB123", "AB123", True),
    ("DE123", "FR123", False), ("123", "124", False),
    ("DE", None, False), (None, None, False), ("-", "-", False),
])
def test_same_vat_number(server_module, a, b, same):
    assert server_module._same_vat_number(a, b) is same


@pytest.mark.parametrize("stored, name, vat, expected", [
    # partita IVA sul documento
    (ACME, None, None, ACME),
    (ACME, "Beta Ltd", "00000000001", {**ACME, "name": "Beta Ltd", "vat_number": "00000000001"}),
    (ACME, "ACME S.r.l.", "IT00000000002", {**ACME, "name": "ACME S.r.l.", "vat_number": "IT00000000002"}),
    (ACME, "Beta Ltd", "IE0000002X", NEW),
    (ACME, None, "IT00000000002", "supplier_name"),
    (ACME, "Acme S.r.l.", None, {**ACME, "name": "Acme S.r.l."}),
    (ACME, "Beta Ltd", None, "supplier_vat_number"),
    # nome senza partita IVA, anche con un segnaposto al suo posto
    (NO_VAT, "Acme S.r.l.", None, {**NO_VAT, "name": "Acme S.r.l."}),
    (NO_VAT, None, "IT00000000001", {**NO_VAT, "vat_number": "IT00000000001"}),
    (NO_VAT, "Beta Ltd", None, {"name": "Beta Ltd"}),
    (NO_VAT, "Beta Ltd", "IE0000002X", NEW),
    ({**NO_VAT, "vat_number": "-"}, "Beta Ltd", None, {"name": "Beta Ltd"}),
    # partita IVA senza nome
    (NO_NAME, "Beta Ltd", None, "supplier_vat_number"),
    (NO_NAME, "Beta Ltd", "IE0000002X", NEW),
    (NO_NAME, "Acme", "IT1", {**NO_NAME, "name": "Acme"}),
    # nessun fornitore
    (None, "Beta Ltd", None, {"name": "Beta Ltd"}),
    (None, "Beta Ltd", "IE0000002X", NEW),
    (None, None, None, "supplier_name"),
    ({}, None, "IE0000002X", "supplier_name"),
])
def test_corrected_supplier(server_module, stored, name, vat, expected):
    entity, removed, error = server_module._corrected_supplier(stored, name, vat)
    if isinstance(expected, str):
        assert entity is None and expected in error
    else:
        assert error is None and entity == expected


def test_corrected_supplier_lists_the_removed_fields(server_module):
    stored = _doc().to_dict()["entity"]
    assert server_module._corrected_supplier(stored, *NEW.values())[1] == ["address_city", "id", "tax_code"]
    assert server_module._corrected_supplier(stored, "Acme S.r.l.", None)[1] == []
    placeholder = {**NO_VAT, "vat_number": "-"}
    assert server_module._corrected_supplier(placeholder, "Beta Ltd", None)[1] == ["address_city", "id"]
```

- [ ] **Step 2: Eseguirlo.** Atteso: tutti falliti con `AttributeError` sugli helper.
- [ ] **Step 3: Scrivere i quattro helper** in `server.py`, dopo `_payment_entry`.
- [ ] **Step 4: Rieseguirlo.** Atteso: tutti superati.
- [ ] **Step 5: Commit** — `feat: scelta del fornitore per la correzione dei ricevuti (#22)`

---

### Task 3: il tool

**Files:** Modify: `server.py`, `manifest.json`, `README.md`, `CHANGELOG.md`; Test: `tests/test_tools_received.py`

**Interfaces:**

- Consumes: `_corrected_supplier`, `_text_key` (task 2); `_payment_entry`, `_enum_value`, `_error`.
- Produces:
  - `_CORRECTABLE_FIELDS = ("invoice_number", "supplier_name", "supplier_vat_number")`
  - `_correctable_values(doc: dict) -> dict`: i tre valori salvati, con quei nomi, da un `to_dict()`.
  - il ramo `update_received_document`, che raccoglie gli avvisi in una lista e la unisce in `warning` con uno spazio, come `set_payment`. I task 4 e 5 aggiungono voci a quella lista.

- [ ] **Step 1: Aggiungere i test**

```python
def _update(server, before, after=None, twins=(), put_error=None, **arguments):
    """`before` e `after` sono le due letture, `twins` l'esito della ricerca dei doppioni.
    Una lettura o una ricerca che fallisce si passa come eccezione."""
    reads = [r if isinstance(r, Exception) else MagicMock(data=r) for r in (before, after or before)]
    found = twins if isinstance(twins, Exception) else [MagicMock(data=list(twins), last_page=1)]
    api = server.received_api
    with patch.object(api, "get_received_document", side_effect=reads) as get, \
         patch.object(api, "modify_received_document", side_effect=put_error) as put, \
         patch.object(api, "list_received_documents", side_effect=found) as search:
        out = asyncio.run(server.call_tool("update_received_document",
                                           {"document_id": 99, **arguments}))
    return json.loads(out[0].text), MagicMock(get=get, put=put, search=search)


def _sent(api):
    return api.put.call_args.kwargs["modify_received_document_request"]["data"]


NUMBER = {"invoice_number": "FT-1"}
SUPPLIER = {"supplier_name": "Beta Ltd", "supplier_vat_number": "IE0000002X"}


def test_number_only_echoes_the_rest(server_module):
    unpaid = {"id": 4, "amount": 10.0, "due_date": "2026-03-10", "status": "reversed"}
    stored = {"type": "passive_credit_note", "payments_list": [RATE, unpaid]}
    before, after = _doc(**stored), _doc(**stored, invoice_number="FT 12/A")
    result, api = _update(server_module, before, after, invoice_number=" FT 12/A ")
    sent = _sent(api)
    assert sent.pop("entity") == before.to_dict()["entity"]
    assert sent == {**stored, "invoice_number": "FT 12/A"}
    assert result == {
        "success": True, "id": 99, "type": "passive_credit_note",
        "changes": {"invoice_number": {"old": "OLD-1", "new": "FT 12/A"}},
        "message": "Documento ricevuto 99 aggiornato: invoice_number.",
    }


def test_new_supplier_does_not_inherit_the_old_one(server_module):
    result, api = _update(server_module, _doc(), _doc(entity=NEW), **SUPPLIER)
    assert _sent(api)["entity"] == NEW
    assert "invoice_number" not in _sent(api) and "items_list" not in _sent(api)
    assert result["changes"] == {
        "supplier_name": {"old": "Acme SRL", "new": "Beta Ltd"},
        "supplier_vat_number": {"old": "IT00000000001", "new": "IE0000002X"},
    }
    assert result["removed_supplier_fields"] == ["address_city", "id", "tax_code"]
    assert "warning" not in result


def test_document_without_installments_sends_none(server_module):
    _, api = _update(server_module, _doc(payments_list=None), **NUMBER)
    assert "payments_list" not in _sent(api)


@pytest.mark.parametrize("arguments, field", [
    ({}, "invoice_number"),
    ({"invoice_number": "  "}, "invoice_number"),
    ({"invoice_number": 12}, "invoice_number"),
    ({"invoice_number": "FT\n12"}, "invoice_number"),
    ({"supplier_name": ""}, "supplier_name"),
    ({"supplier_name": "Beta\tLtd"}, "supplier_name"),
    ({"supplier_name": "Beta\u00a0Ltd"}, "supplier_name"),
    ({"supplier_vat_number": "IE\u200b0000002X"}, "supplier_vat_number"),
    ({"supplier_vat_number": "-"}, "supplier_vat_number"),
])
def test_invalid_arguments_are_refused_before_reading(server_module, arguments, field):
    result, api = _update(server_module, _doc(), **arguments)
    assert result["success"] is False and field in result["error"]
    api.get.assert_not_called()
    api.put.assert_not_called()


@pytest.mark.parametrize("over, arguments, words", [
    ({"e_invoice": True}, NUMBER, "SDI"),
    ({"e_invoice": None}, NUMBER, "e_invoice"),
    ({"locked": True}, NUMBER, "bloccato"),
    ({}, {"supplier_name": "Beta Ltd"}, "supplier_vat_number"),
    ({"entity": None}, NUMBER, "supplier_name"),
])
def test_refused_documents_are_not_written(server_module, over, arguments, words):
    result, api = _update(server_module, _doc(**over), **arguments)
    assert result["success"] is False and words in result["error"]
    api.put.assert_not_called()


def test_same_values_write_nothing(server_module):
    result, api = _update(server_module, _doc(), invoice_number="OLD-1",
                          supplier_name="Acme SRL", supplier_vat_number="IT00000000001")
    assert result["success"] is True and result["changes"] == {}
    api.put.assert_not_called()


def test_a_different_spelling_is_written(server_module):
    _, api = _update(server_module, _doc(), supplier_name="Acme S.r.l.")
    assert _sent(api)["entity"]["name"] == "Acme S.r.l." and _sent(api)["entity"]["id"] == 7


def test_failed_put_is_an_error_and_is_not_read_back(server_module):
    result, api = _update(server_module, _doc(),
                          put_error=ApiException(status=409, reason="Conflict"), **NUMBER)
    assert result["success"] is False and "409" in result["error"]
    assert api.get.call_count == 1
    api.search.assert_not_called()


def test_failed_read_back_reports_what_was_requested(server_module):
    result, _ = _update(server_module, _doc(), ApiException(status=500), **NUMBER)
    assert result["success"] is True
    assert result["changes"] == {"invoice_number": {"old": "OLD-1", "requested": "FT-1"}}
    assert "rilettura" in result["warning"].lower()


def test_update_received_document_is_annotated(server_module):
    tool = next(t for t in asyncio.run(server_module.list_tools())
                if t.name == "update_received_document")
    assert tool.annotations.destructiveHint and tool.annotations.idempotentHint
    assert not tool.annotations.readOnlyHint
    assert tool.inputSchema["required"] == ["document_id"]
```

- [ ] **Step 2: Eseguirli.** Atteso: i nuovi falliscono (`Tool 'update_received_document' non trovato`), quelli del task 2 passano.

- [ ] **Step 3: Dichiarare il tool** dopo `create_received_document`, con `_ann(destructive=True, idempotent=True)` e un commento che dica perché è distruttivo (i dati del vecchio fornitore non si ricostruiscono). `document_id` intero; i tre campi stringa con `minLength: 1`. Descrizione:

  > Corregge numero fattura, nome e partita IVA del fornitore di un documento ricevuto già registrato, senza toccare importi, righe e rate. Rifiuta i documenti arrivati dallo SDI e quelli bloccati. Quando cambia il nome passare anche la partita IVA, uguale o nuova: dice se il fornitore è un altro, e in quel caso id, indirizzo e altri dati del vecchio si perdono. Se la risposta riporta un warning, riferirlo all'utente. IMPORTANTE: Chiedere sempre conferma all'utente prima di eseguire.

- [ ] **Step 4: Scrivere il ramo** in fondo a `call_tool()`, nell'ordine del flusso della spec. Punti che i test non dicono:
  - lettura e rilettura con `fieldset="detailed"`; si tiene anche il modello (`response.data`), serve al task 4;
  - "nessuna differenza" confronta i valori passati, senza spazi ai bordi, con `_correctable_values` in modo esatto, dopo i rifiuti;
  - la rilettura sta in un `try` che scrive l'eccezione su stderr e continua, come la lettura dei conti in `set_payment`.

- [ ] **Step 5: `manifest.json`, `README.md`, `CHANGELOG.md`**
  - manifest, dopo `create_received_document`: `"Correct the supplier invoice number, supplier name or supplier VAT number of a recorded received document. Refuses documents received through SDI and locked ones."`
  - README: riga in tabella dopo `create_received_document`; il numero in `## Features (N tools)` aumenta di uno rispetto a quello che c'è (la issue 20 può averlo già cambiato); una sezione breve `## Correcting a received document` dopo quella sui pagamenti, con la tabella dei casi del fornitore, i rifiuti e i significati di `changes`, `removed_supplier_fields` e `warning`.
  - CHANGELOG, sotto `## Unreleased`; se manca si crea subito sotto `# Changelog`, mai sotto una versione già uscita: `- NEW: \`update_received_document\` …`

- [ ] **Step 6: Eseguire il file di test.** Atteso: tutti superati.
- [ ] **Step 7: Commit** — `feat: update_received_document corregge numero e fornitore (#22)`

---

### Task 4: avvisi sulle differenze

**Files:** Modify: `server.py`; Test: `tests/test_tools_received.py`

**Interfaces:**

- Consumes: `_correctable_values` (task 3), `_text_key` (task 2), `_payment_entry`.
- Produces: `_received_update_warnings(before, after, entity: dict, wanted: dict, removed: list[str]) -> list[str]`. `before` e `after` sono i modelli SDK, `entity` quella inviata, `wanted` i soli valori che dovevano cambiare, `removed` i campi rimossi.

Regole, una frase di avviso per gruppo, con i nomi dei campi separati da virgola e l'invito a verificare dal pannello:

| Gruppo | Quando |
| --- | --- |
| non salvati come richiesto (`Non salvati come richiesto: …`) | valore riletto diverso da quello in `wanted`. Per la partita IVA basta che coincida `_text_key` |
| partita IVA rimasta com'era | è in `wanted`, ha la stessa `_text_key` del valore riletto, e questo è identico a prima. Non si può sapere se FIC ha ignorato il PUT o ha riportato il valore alla sua forma, e il testo lo dice: `supplier_vat_number è rimasta com'era: FattureInCloud può aver ignorato la modifica o aver riportato il valore alla sua forma.` |
| dati del vecchio fornitore rimasti | un campo di `removed` riletto con il valore di prima |
| cambiati senza richiesta | i tre campi correggibili fuori da `wanted` e da `removed`; gli altri campi di `entity` inviati; ogni altra chiave di `to_dict()` tranne `updated_at` e `attachment_token`; le rate confrontate con `_payment_entry` senza `id`. `0`, `False`, lista vuota e campo assente si equivalgono; nei dati del fornitore anche un segnaposto come `-` |
| allegato perso | `attachment_url` c'era prima e non c'è dopo |

- [ ] **Step 1: Aggiungere i test**

```python
@pytest.mark.parametrize("arguments, after, words", [
    (NUMBER, {}, "invoice_number"),
    ({"supplier_name": "Acme S.r.l."}, {"entity": {**ACME, "name": "ACME S.R.L."}}, "supplier_name"),
    (SUPPLIER, {"entity": {**ACME, **NEW}}, "address_city, id, tax_code"),  # fornitori fusi
    (NUMBER, {**NUMBER, "entity": NO_VAT}, "supplier_vat_number"),
    (NUMBER, {**NUMBER, "entity": {**ACME, "id": None}}, "id"),
    (NUMBER, {**NUMBER, "items_list": []}, "items_list"),
    (NUMBER, {**NUMBER, "amount_net": 600.0}, "amount_net"),
    (NUMBER, {**NUMBER, "type": "self_invoice"}, "type"),
    (NUMBER, {**NUMBER, "category": None}, "category"),
    (NUMBER, {**NUMBER, "payments_list": [{**RATE, "status": "not_paid"}]}, "payments_list"),
    (NUMBER, {**NUMBER, "attachment_url": None}, "allegato"),
    # partita IVA: prefisso del paese perso, non salvata, oppure cambiata solo nella forma e rimasta identica
    ({"supplier_name": "Acme SRL", "supplier_vat_number": "FR00000000001"},
     {"entity": {**ACME, "vat_number": "00000000001"}}, "supplier_vat_number"),
    ({"supplier_name": "Acme SRL", "supplier_vat_number": "IT00000000002"}, {}, "Non salvati"),
    ({"supplier_vat_number": "IT 00000000001"}, {}, "può aver ignorato"),
])
def test_unexpected_differences_are_reported(server_module, arguments, after, words):
    result, _ = _update(server_module, _doc(), _doc(**after), **arguments)
    assert result["success"] is True and words in result["warning"]


@pytest.mark.parametrize("arguments, after", [
    (NUMBER, NUMBER),
    # FIC salva la partita IVA in un'altra forma
    ({"supplier_name": "Acme SRL", "supplier_vat_number": "it 00000000002"},
     {"entity": {**ACME, "vat_number": "IT00000000002"}}),
    # partita IVA ripassata uguale insieme a un nome nuovo
    ({"supplier_name": "Beta", "supplier_vat_number": "IT00000000001"},
     {"entity": {**ACME, "name": "Beta"}}),
    # id delle rate e updated_at nuovi, zero o False dove il campo mancava
    (NUMBER, {**NUMBER, "payments_list": [{**RATE, "id": 8}],
              "updated_at": "2026-12-23 10:00:00", "amount_withholding_tax": 0, "is_marked": False}),
])
def test_expected_differences_are_not_reported(server_module, arguments, after):
    result, _ = _update(server_module, _doc(), _doc(**after), **arguments)
    assert result["success"] is True and "warning" not in result


def test_a_vat_number_kept_in_its_stored_form_is_not_called_lost(server_module):
    result, _ = _update(server_module, _doc(), _doc(), supplier_vat_number="IT 00000000001")
    assert "Non salvati" not in result["warning"]


@pytest.mark.parametrize("after", [{"name": "Beta Ltd"}, {"name": "Beta Ltd", "vat_number": "-"}])
def test_a_placeholder_vat_number_is_not_reported(server_module, after):
    before = _doc(entity={**NO_VAT, "vat_number": "-"})
    result, _ = _update(server_module, before, _doc(entity=after), supplier_name="Beta Ltd")
    assert result["removed_supplier_fields"] == ["address_city", "id"]
    assert "warning" not in result
```

- [ ] **Step 2: Eseguirli.** Atteso: `test_unexpected_differences_are_reported` e `test_a_vat_number_kept_in_its_stored_form_is_not_called_lost` falliscono con `KeyError: 'warning'`; gli altri passano già.
- [ ] **Step 3: Scrivere l'helper e chiamarlo** dentro il `try` della rilettura: un errore qui è un avviso, non un fallimento.
- [ ] **Step 4: Rieseguire il file.** Atteso: tutti superati.
- [ ] **Step 5: Commit** — `feat: avvisi quando il ricevuto riletto non è quello atteso (#22)`

---

### Task 5: doppioni

**Files:** Modify: `server.py`; Test: `tests/test_tools_received.py`

**Interfaces:**

- Consumes: `_same_supplier` (task 2), `_all_pages`.
- Produces: `_received_twin_warning(doc_id: int, doc_type: str, number: str | None, entity: dict) -> str | None`. Non solleva mai. Senza numero restituisce `None`. Con `'`, `\` o caratteri non stampabili nel numero non cerca e lo dice. Altrimenti cerca con `q=f"invoice_number = '{number}'"`, il tipo del documento e `fieldset="detailed"`, ed elenca id e data degli altri ricevuti con lo stesso fornitore. Se `_all_pages` dice che l'elenco è troncato, avvisa che la ricerca dei doppioni è incompleta, anche quando ne ha trovati.

- [ ] **Step 1: Aggiungere i test**

```python
def test_a_twin_is_reported_even_when_only_the_supplier_changes(server_module):
    itself, twin = _doc(entity=NEW), _doc(id=50, date="2026-01-09", entity=NEW)
    result, api = _update(server_module, _doc(), itself, twins=[itself, twin], **SUPPLIER)
    assert "50" in result["warning"] and "2026-01-09" in result["warning"]
    assert "99" not in result["warning"]
    kwargs = api.search.call_args.kwargs
    assert kwargs["q"] == "invoice_number = 'OLD-1'" and kwargs["type"] == "expense"


def test_the_same_number_from_another_supplier_is_not_a_twin(server_module):
    itself, other = _doc(entity=NEW), _doc(id=50, entity={"name": "Gamma"})
    result, _ = _update(server_module, _doc(), itself, twins=[itself, other], **SUPPLIER)
    assert result["success"] is True and "warning" not in result


@pytest.mark.parametrize("stored, arguments, after", [
    ("OLD-1", {"invoice_number": "12'A"}, {"invoice_number": "12'A"}),
    ("OLD-1", {"invoice_number": "12\\A"}, {"invoice_number": "12\\A"}),
    ("12\tA", SUPPLIER, {"invoice_number": "12\tA", "entity": NEW}),
])
def test_a_number_that_could_change_the_filter_is_not_searched(server_module, stored, arguments, after):
    result, api = _update(server_module, _doc(invoice_number=stored), _doc(**after), **arguments)
    api.search.assert_not_called()
    assert result["success"] is True and "doppioni" in result["warning"]


def test_a_document_without_a_number_is_not_searched(server_module):
    result, api = _update(server_module, _doc(invoice_number=None),
                          _doc(invoice_number=None, entity=NEW), **SUPPLIER)
    api.search.assert_not_called()
    assert result["success"] is True and "warning" not in result


def test_a_failed_search_is_a_warning(server_module):
    result, _ = _update(server_module, _doc(), _doc(**NUMBER), twins=ApiException(status=500), **NUMBER)
    assert result["success"] is True and "doppioni" in result["warning"]


@pytest.mark.parametrize("found, words", [
    ([], ["doppioni"]), ([_doc(id=50, **NUMBER)], ["doppioni", "50"]),
])
def test_a_truncated_search_is_a_warning(server_module, found, words):
    with patch.object(server_module, "_all_pages", return_value=(found, True)):
        result, _ = _update(server_module, _doc(), _doc(**NUMBER), **NUMBER)
    assert result["success"] is True and all(w in result["warning"] for w in words)


def test_twins_are_searched_even_when_the_read_back_fails(server_module):
    result, api = _update(server_module, _doc(), ApiException(status=500),
                          twins=[_doc(id=50, **NUMBER)], **NUMBER)
    assert api.search.call_args.kwargs["q"] == "invoice_number = 'FT-1'"
    assert result["success"] is True and "50" in result["warning"]
```

- [ ] **Step 2: Eseguirli.** Atteso: falliscono tutti tranne `test_the_same_number_from_another_supplier_is_not_a_twin` e `test_a_document_without_a_number_is_not_searched`, che descrivono casi senza avviso.
- [ ] **Step 3: Scrivere l'helper e chiamarlo** dopo la rilettura, fuori dal suo `try`, con numero ed `entity` inviati.
- [ ] **Step 4: Rieseguire il file.** Atteso: tutti superati.
- [ ] **Step 5: Commit** — `feat: segnala un possibile ricevuto doppio dopo la correzione (#22)`

---

### Task 6: versione, prova vera, PR

- [ ] **Step 1: Versione** — unire `origin/main-ctmobi` se è andato avanti, poi `./scripts/bump.sh minor` e rileggere la sezione `## vX.Y.Z` del CHANGELOG.

- [ ] **Step 2: Controlli completi**

```bash
uv run --frozen --with pytest pytest -q tests/ && ./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh
```

  Atteso: nessun test fallito e `OK` in fondo. A mano: le righe della tabella del README sono quante ne dice il titolo.

- [ ] **Step 3: Prova vera, prima del merge.** Tre scritture dal checkout del branch, su documenti che l'utente sceglie tra quelli da correggere davvero. L'utente conferma e lancia ognuna; si guarda l'esito prima di passare alla successiva.

  Prima di ogni scrittura si salva il documento fuori dal repository, per poter ripristinare righe e fornitore se si perdono. Il file contiene dati reali: si cancella a prova finita. La copia non contiene l'allegato: se c'è, prima si scarica dal pannello, e dopo si controlla lì che ci sia ancora. Se qualcosa si perde, il ripristino lo decide l'utente a partire dalla copia; non lo fa il tool.

```bash
uv run --frozen python -c "import json, server; d = server.received_api.get_received_document(company_id=server.COMPANY_ID, document_id=ID, fieldset='detailed').data; print(json.dumps(d.to_dict(), default=str, ensure_ascii=False, indent=2))" > ~/ricevuto-ID-prima.json
```

  Poi la scrittura, con gli argomenti della tabella:

```bash
uv run --frozen python -c "import asyncio, server; print(asyncio.run(server.call_tool('update_received_document', ARGOMENTI))[0].text)"
```

  | Scrittura | `ARGOMENTI` | Che cosa si guarda |
  | --- | --- | --- |
  | solo il numero, su una spesa con righe, rata pagata e possibilmente un allegato | `{'document_id': ID, 'invoice_number': 'NUMERO'}` | righe, rata, conto e allegato intatti anche nel pannello |
  | un altro fornitore, su una spesa il cui fornitore ha un `id` | `{'document_id': ID, 'supplier_name': 'NOME', 'supplier_vat_number': 'PARTITA_IVA'}` | nessun dato del vecchio rimasto |
  | la partita IVA mancante, su un fornitore con `id` | `{'document_id': ID, 'supplier_vat_number': 'PARTITA_IVA'}` | come FIC la salva, e la scheda del fornitore in anagrafica invariata |

  Se le righe si perdono o i fornitori si fondono, fermarsi: il design si rivede con l'utente. Se FIC aggiunge da sola il prefisso del paese (`123` riletto `IT123`), l'avviso è falso: `_received_update_warnings` accetta un prefisso aggiunto, non uno perso o cambiato, con un caso in più in `test_expected_differences_are_not_reported`.

- [ ] **Step 4: Riportare l'esito**, senza dati dei documenti: nella sezione del README e, dopo l'ok dell'utente al testo, in un commento alla issue 8.

- [ ] **Step 5: PR** verso `main-ctmobi`, titolo `feat: update_received_document corregge numero e fornitore di un ricevuto (#22)`, corpo con `Closes #22`, dopo `python3 scripts/release_tools.py check-pr --title "..." --base-ref origin/main-ctmobi`.

- [ ] **Step 6: Dopo la Release**, ricordare all'utente di caricare il `.mcpb` nell'allowlist dell'organizzazione ("Upload new version").
