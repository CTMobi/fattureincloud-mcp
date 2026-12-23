# Autofatture TD17, parte 1: bozza, invio, scarti — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Creare la bozza TD17 da una spesa o da una nota di credito estera già registrata, inviarla solo se l'XML è quello atteso, e leggere il motivo di uno scarto SDI.

**Architecture:** Tutto in `server.py`, come il resto. Tre helper leggono e controllano l'XML e servono sia a `send_to_sdi` sia al nuovo `create_self_invoice`; fornitore, duplicati e serie sono helper a parte. Il passo 0 (lettura di due autofatture vere) blocca i task 5 e 6.

**Tech Stack:** Python ≥ 3.10, `mcp.server.Server` low-level, `fattureincloud-python-sdk<3`, `xml.etree.ElementTree`, pytest con mock.

**Spec:** `docs/superpowers/specs/2026-12-23-autofatture-td17-design.md` (parte 1 e passo 0). La parte 2 ha un piano suo, dopo il primo TD17 vero.

## Global Constraints

- Il repository è pubblico: niente nomi di fornitori, importi, id o numeri reali in codice, test, documenti, commit e PR. I test usano dati inventati.
- `create_self_invoice` (task 5 e 6) non si scrive prima di avere gli esiti del passo 0.
- Codice TD costante `TD17`; valori in `ei_raw` sempre stringhe; `type` sempre `self_supplier_invoice`, mai `credit_note`.
- Rata unica `reversed`, scadenza pari a `date`, `options.fix_payments: true`. `number` non si invia.
- Ogni rifiuto esce con `_error(...)` prima di qualsiasi scrittura; il test asserisce che il metodo che scrive non è stato chiamato.
- Una volta creata la bozza la risposta è sempre `success: true` con l'id.
- Un tool nuovo o cambiato si aggiorna nei cinque punti di `.claude/rules/tools.md`. Nessun controllo guarda il README: va riletto a mano.
- Le voci del CHANGELOG vanno sotto `## Unreleased`, in cima; `bump.sh` lo rinomina nel task 7.
- Test solo con mock: `uv run --frozen --with pytest pytest -q tests/test_tools_self_invoices.py`. La suite completa si esegue una volta, nel task 7.
- Il connettore FattureInCloud della sessione non si usa per provare il codice. Il token non si chiede e non si scrive mai in chat: ciò che lo usa lo lancia l'utente nel proprio terminale.

## Fatti dell'SDK che i test non rivelano da soli

Verificati sulla versione in `uv.lock`:

- `IssuedDocument.to_dict()` **scarta** `amount_net`, `amount_vat` e `amount_gross`: il netto si legge dalle righe (`_item_net`), il totale da `_stored_totals`.
- `to_dict()` rende `ei_data.invoice_date` come `datetime.date`: `json.dumps` senza `default=str` va in errore.
- `verify_e_invoice_xml` con 422 solleva `UnprocessableEntityException`. Gli errori stanno in `e.data.error.validation_result.xml_errors` oppure in `e.data.extra.errors`; se manca tutto resta `e.data.error.message`, poi `e.body`.
- `get_e_invoice_xml` restituisce una stringa solo se il content type è `text/*`. Con `application/xml` l'SDK solleva `ApiException(status=0)`.
- `CreateIssuedDocumentRequest` conserva `numeration`, `ei_raw`, `ei_data.invoice_number`/`invoice_date`, `entity.ei_code`, importi negativi e stato `reversed`.
- `_iso_date(None)` restituisce **oggi**: `date` è obbligatoria, quindi assente o `null` si rifiuta prima di chiamarla.

## Review Focus

1. Numero originale oltre 20 caratteri: `IdDocumento` ne ammette 20. Ci si aspetta un rifiuto che lo dica, non una bozza da buttare. (Task 6)
2. XML servito come `application/xml`, o illeggibile: la bozza esiste, la risposta è `success: true` con l'id e un `warning`; `send_to_sdi` rifiuta. (Task 2 e 6)
3. Verifica che risponde 200 con `success` assente: non verificato, quindi non si invia. (Task 2)
4. Autofatture in elenco senza `ei_raw`, senza rate o senza `numeration`: nessun errore, e la serie viene dalla più recente che ne ha una. (Task 5)
5. `amount_net` con più di due decimali: si arrotonda al centesimo prima dell'invio, senza falsi `warning` sull'imponibile. (Task 6)

## File

| File | Cosa cambia |
| --- | --- |
| `server.py` | helper, un tool nuovo, sei tool modificati, tre descrizioni |
| `tests/test_tools_self_invoices.py` | nuovo: tutti i test di questo piano |
| `manifest.json`, `README.md`, `CHANGELOG.md` | in ogni task che tocca un tool |
| spec del 2026-12-23 | esiti del passo 0 |

---

### Task 1: passo 0, leggere due autofatture vere (blocca i task 5 e 6)

**Files:**

- Modify: `docs/superpowers/specs/2026-12-23-autofatture-td17-design.md` (sezione "Passo 0")
- Lo script sta fuori dal repository e non si committa.

**Interfaces:**

- Produces: i valori di `SELF_INVOICE_REGIME`, `SELF_INVOICE_PAYMENT_METHOD`, `SELF_INVOICE_EI_CODE`; il campo del riferimento alla fattura originale; l'anagrafica in cui sta il fornitore. Il task 2 usa l'ipotesi della spec e si corregge qui se cade.

- [x] **Step 1: Scrivere lo script**, solo libreria standard e solo `GET` su `https://api-v2.fattureincloud.it`. Token e azienda da `FIC_ACCESS_TOKEN` e `FIC_COMPANY_ID`; tre id come argomenti: autofattura normale, autofattura negativa, spesa creata dal server.

  L'output si può incollare in chat, quindi stampa in chiaro **solo**: `numeration`, `TipoDocumento`, `RegimeFiscale`, `ei_code`, `ei_data.payment_method`, content type dell'XML, segni (`+`, `-`, `0`), nomi dei campi presenti e confronti sì/no. Mai token, nomi, partite IVA, numeri di fattura o importi. Legge:

  | Lettura | Stampa |
  | --- | --- |
  | dettaglio delle due autofatture | campi presenti in `ei_data` ed `ei_raw`, `numeration`, `payment_method`, `entity.ei_code`, `entity.id` presente |
  | XML delle due autofatture | content type, `TipoDocumento`, `RegimeFiscale`, percorso dei nodi con `IdDocumento`, se numero e data coincidono con `ei_data`, segno di `PrezzoUnitario`, `PrezzoTotale`, `ImponibileImporto`, `Imposta` |
  | `entities/suppliers/{id}` ed `entities/clients/{id}` con l'`entity.id` trovato | stato HTTP e nome uguale sì/no |
  | elenco `type=self_supplier_invoice&fieldset=detailed&per_page=5` | per ogni documento: `ei_data`, `numeration`, `items_list`, `payments_list` presenti sì/no |
  | dettaglio della spesa | `entity.id` presente sì/no, `currency.id` |

- [x] **Step 2: L'utente lo lancia** nel proprio terminale e riporta l'output.

- [x] **Step 3: Scrivere gli esiti nella spec**: la colonna "Ipotesi fino ad allora" diventa "Esito", con il valore letto. Se il fornitore sta tra i clienti, o l'elenco non riporta `ei_data`, fermarsi: cambiano ricerca o controllo dei duplicati, quindi si aggiorna la spec e la approva l'utente. Se l'autofattura del pannello non riporta la fattura originale, il controllo dei duplicati vale solo per i TD17 del tool: lo dice la descrizione (task 6).

- [x] **Step 4: Commit** — `docs: esiti del passo 0 per le autofatture TD17 (#20)`

**Esito** (dettagli nella spec): il riferimento originale sta in `ei_raw`, non in `ei_data`; il codice destinatario è `M5UXCR1`; l'elenco riporta `ei_raw`. Le altre ipotesi reggono. I task seguenti sono già aggiornati.

---

### Task 2: `send_to_sdi` controlla l'XML prima di inviare

**Files:**

- Modify: `server.py` — helper dopo `_ei_data_of` (~riga 473); `send_to_sdi` (descrizione ~1030, handler ~1904)
- Modify: `manifest.json`, `README.md` (riga `send_to_sdi`), `CHANGELOG.md`
- Create: `tests/test_tools_self_invoices.py`

**Interfaces:**

- Produces:
  - `_verify_e_invoice(document_id: int) -> tuple[bool | None, list[str]]`: `(True, [])` solo se `data.success is True`; `(False, errori)` con 422 o `success` falso; `(None, [motivo])` per ogni altra eccezione o risposta. Non solleva mai.
  - `_read_e_invoice_xml(document_id: int) -> dict`: `{"td_code": str | None, "references": list[tuple[str, str | None]], "taxable": float}`. I riferimenti sono le coppie `IdDocumento`/`Data` di `DatiFattureCollegate`, `taxable` la somma di `ImponibileImporto`. Solleva se l'XML non si scarica o non si legge.
  - `_original_references(doc: dict) -> list[tuple[str, str | None]]`: numero senza spazi ai bordi e data ISO di ogni fattura collegata in `ei_raw`. È l'unico punto che sa dove stanno.
  - `_self_invoice_xml_error(doc: dict, xml: dict) -> str | None`: motivo per non inviare un `self_supplier_invoice`.

- [ ] **Step 1: Creare il file di test** con il fixture `server_module` copiato da `tests/test_tools_payments.py` (serve il mock di `list_vat_types`) e questi helper:

```python
def _raw(td="TD17", refs=(("INV-1", "2026-03-05"),)):
    """ei_raw come lo salva il pannello."""
    linked = [{"IdDocumento": n, **({"Data": d} if d else {})} for n, d in refs]
    return {"FatturaElettronicaBody": {"DatiGenerali": {
        "DatiGeneraliDocumento": {"TipoDocumento": td},
        **({"DatiFattureCollegate": linked} if linked else {})}}}


def _self_doc(**over):
    """Come la restituisce l'SDK: enum, oggetti date, niente campi read-only."""
    doc = {
        "id": 42, "number": 3, "numeration": "Autofattura", "date": "2026-03-20",
        "type": "self_supplier_invoice", "ei_status": "not_sent", "e_invoice": True,
        "entity": {"id": 7, "name": "Example Cloud Ltd", "vat_number": "IE0000000X"},
        "items_list": [{"name": "Servizio", "qty": 1, "net_price": 100.0, "vat": {"id": 0}}],
        "payments_list": [{"amount": 122.0, "due_date": "2026-03-20", "status": "reversed"}],
        "ei_data": {"payment_method": "MP05"},
        "ei_raw": _raw(),
    }
    doc.update(over)
    return IssuedDocument.from_dict({k: v for k, v in doc.items() if v is not None}).to_dict()


def _xml(td="TD17", refs=(("INV-1", "2026-03-05"),), taxable="100.00"):
    linked = "".join(f"<DatiFattureCollegate><IdDocumento>{n}</IdDocumento><Data>{d}</Data>"
                     "</DatiFattureCollegate>" for n, d in refs)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<p:FatturaElettronica xmlns:p="urn:test"><FatturaElettronicaBody><DatiGenerali>'
            f"<DatiGeneraliDocumento><TipoDocumento>{td}</TipoDocumento></DatiGeneraliDocumento>"
            f"{linked}</DatiGenerali><DatiBeniServizi><DatiRiepilogo><ImponibileImporto>{taxable}"
            "</ImponibileImporto></DatiRiepilogo></DatiBeniServizi></FatturaElettronicaBody>"
            "</p:FatturaElettronica>")


VERIFIED = MagicMock(data=MagicMock(success=True))


def _send(server, doc, verify=VERIFIED, xml=None):
    """Chiama send_to_sdi. verify e xml: valore, oppure eccezione da sollevare."""
    def result(value):
        return {"side_effect": value} if isinstance(value, Exception) else {"return_value": value}
    with patch.object(server.issued_api, "get_issued_document", return_value=_doc_response(doc)), \
         patch.object(server.einvoice_api, "verify_e_invoice_xml", **result(verify)), \
         patch.object(server.einvoice_api, "get_e_invoice_xml", **result(xml or _xml())), \
         patch.object(server.einvoice_api, "send_e_invoice") as send:
        out = _run(server.call_tool("send_to_sdi", {"document_id": 42}))
    return json.loads(out[0].text), send
```

- [ ] **Step 2: Scrivere i test**

```python
INVOICE = {"type": "invoice", "ei_raw": None, "ei_data": None}


@pytest.mark.parametrize("status", [None, "not_sent", "rejected", "discarded", "error"])
def test_send_to_sdi_sends_a_valid_invoice(server_module, status):
    payload, send = _send(server_module, _self_doc(**INVOICE, ei_status=status))
    assert payload["success"] is True
    send.assert_called_once()


@pytest.mark.parametrize("status", ["attempt", "missing", "sent", "pending", "processing",
                                    "not_delivered", "accepted", "no_response",
                                    "manual_accepted", "manual_rejected"])
def test_send_to_sdi_refuses_the_other_states(server_module, status):
    payload, send = _send(server_module, _self_doc(ei_status=status))
    assert payload["success"] is False and status in payload["error"]
    send.assert_not_called()


@pytest.mark.parametrize("body", [
    {"error": {"message": "x", "validation_result": {"xml_errors": ["CAP mancante"]}}},
    {"error": {"message": "x"}, "extra": {"errors": ["CAP mancante"]}},
])
def test_send_to_sdi_refuses_an_invalid_xml(server_module, body):
    refusal = UnprocessableEntityException(
        status=422, data=VerifyEInvoiceXmlErrorResponse.from_dict(body))
    payload, send = _send(server_module, _self_doc(**INVOICE), verify=refusal)
    assert payload["success"] is False and payload["xml_errors"] == ["CAP mancante"]
    send.assert_not_called()


@pytest.mark.parametrize("verify", [
    ServiceException(status=503, reason="Service Unavailable"), TimeoutError("lento"),
    MagicMock(data=MagicMock(success=None)),
])
def test_send_to_sdi_does_not_send_what_it_could_not_verify(server_module, verify):
    payload, send = _send(server_module, _self_doc(**INVOICE), verify=verify)
    assert payload["success"] is False and "riprova" in payload["error"]
    send.assert_not_called()


@pytest.mark.parametrize("doc,xml", [
    ({}, _xml(td="TD01")),                                    # TD17 senza ei_raw
    ({"ei_raw": None}, _xml(td="TD01")),
    ({}, _xml(td="TD18")),                                    # diverso dal codice salvato
    ({}, _xml(refs=())),                                      # senza riferimento
    ({"ei_raw": _raw(refs=())}, _xml(refs=())),
    ({}, _xml(refs=(("INV-2", "2026-03-05"),))),              # numero diverso
    ({}, _xml(refs=(("INV-1", "2026-03-06"),))),              # data diversa
    ({}, "non è xml"),
    ({}, ApiException(status=0, reason="Unsupported content type: application/xml")),
])
def test_send_to_sdi_refuses_a_self_invoice_with_the_wrong_xml(server_module, doc, xml):
    payload, send = _send(server_module, _self_doc(**doc), xml=xml)
    assert payload["success"] is False
    send.assert_not_called()


@pytest.mark.parametrize("doc,xml", [
    ({}, _xml()),
    ({"ei_status": "discarded"}, _xml()),
    # dal pannello, altro codice e niente ei_raw: nessun valore atteso
    ({"ei_raw": None, "ei_data": None}, _xml(td="TD18", refs=())),
])
def test_send_to_sdi_sends_a_coherent_self_invoice(server_module, doc, xml):
    payload, send = _send(server_module, _self_doc(**doc), xml=xml)
    assert payload["success"] is True
    send.assert_called_once()
```

- [ ] **Step 3: Eseguirli** — `uv run --frozen --with pytest pytest -q tests/test_tools_self_invoices.py`. Atteso: falliscono gli invii da `discarded` ed `error`, l'XML non valido, la verifica non riuscita e l'XML sbagliato.

- [ ] **Step 4: Scrivere gli helper e usarli in `send_to_sdi`**, in quest'ordine: stato, `_verify_e_invoice`, poi per `self_supplier_invoice` `_read_e_invoice_xml` e `_self_invoice_xml_error`, infine l'invio. I nodi si cercano con `{*}` (`.//{*}DatiGeneraliDocumento/{*}TipoDocumento`): la radice ha un namespace e i figli no. `_self_invoice_xml_error` rifiuta, nell'ordine: codice assente o `TD01`; codice diverso da quello in `ei_raw`, se c'è; `TD17` senza riferimenti; un riferimento salvato assente dall'XML (solo il numero, se la data non è salvata). Il rifiuto per XML non valido porta `xml_errors`; una lettura fallita dice di riprovare e che non è stato inviato nulla.

- [ ] **Step 5: Aggiornare descrizione, manifest, README e CHANGELOG.** La descrizione del tool dice: che verifica l'XML prima di inviare; che un XML non valido si corregge, mentre una verifica non riuscita si riprova; che accetta anche documenti `discarded` ed `error`. Nel CHANGELOG: `- CHANGE:` per la verifica su **tutti** i documenti (se non risponde, nessuna fattura parte) e `- FIX:` per il reinvio degli scarti.

- [ ] **Step 6: Rieseguire i test** (stesso comando). Atteso: tutti verdi.

- [ ] **Step 7: Commit** — `feat: send_to_sdi verifica l'XML e reinvia gli scarti (#20)`

---

### Task 3: `get_invoice_status` riporta il motivo dello scarto

**Files:** Modify `server.py` (descrizione ~1042, handler ~1928), `manifest.json`, `README.md`, `CHANGELOG.md`; Test `tests/test_tools_self_invoices.py`

- [ ] **Step 1: Scrivere i test**

```python
SPEC_STATUSES = ["attempt", "missing", "not_sent", "sent", "pending", "processing", "error",
                 "discarded", "not_delivered", "accepted", "rejected", "no_response",
                 "manual_accepted", "manual_rejected"]


def _status(server, status, reason=None):
    kwargs = {"side_effect": reason} if isinstance(reason, Exception) else {"return_value": reason}
    with patch.object(server.issued_api, "get_issued_document",
                      return_value=_doc_response(_self_doc(ei_status=status))), \
         patch.object(server.einvoice_api, "get_e_invoice_rejection_reason", **kwargs) as read:
        out = _run(server.call_tool("get_invoice_status", {"document_id": 42}))
    return json.loads(out[0].text), read


REASON = GetEInvoiceRejectionReasonResponse.from_dict({"data": {
    "code": "00404", "reason": "Fattura duplicata", "solution": "Correggere il numero",
    "ei_status": "discarded", "date": "2026-03-21T10:00:00Z"}})


@pytest.mark.parametrize("status", SPEC_STATUSES)
def test_every_status_has_a_description(server_module, status):
    payload, _ = _status(server_module, status, REASON)
    assert payload["ei_status_description"] != status


def test_sent_does_not_promise_an_answer(server_module):
    payload, read = _status(server_module, "sent")
    assert payload["ei_status_description"] == "Inviata allo SDI"
    assert "rejection_reason" not in payload
    read.assert_not_called()


@pytest.mark.parametrize("status", ["discarded", "rejected", "error"])
def test_a_refused_document_carries_the_reason(server_module, status):
    payload, _ = _status(server_module, status, REASON)
    assert payload["rejection_reason"]["code"] == "00404"
    assert payload["rejection_reason"]["reason"] == "Fattura duplicata"
    assert payload["rejection_reason"]["solution"] == "Correggere il numero"
    assert payload["rejection_reason"]["date"].startswith("2026-03-21")


def test_an_unreadable_reason_does_not_hide_the_status(server_module):
    payload, _ = _status(server_module, "discarded", ServiceException(status=503))
    assert payload["ei_status"] == "discarded" and payload["warning"]
    assert "rejection_reason" not in payload


@pytest.mark.parametrize("reason", [
    NotFoundException(status=404), GetEInvoiceRejectionReasonResponse(data=None)])
def test_a_missing_reason_is_not_a_failed_read(server_module, reason):
    payload, _ = _status(server_module, "error", reason)
    assert payload["rejection_reason"] is None and "warning" not in payload
```

- [ ] **Step 2: Eseguirli.** Atteso: falliscono gli stati mancanti, `sent`, il motivo, il motivo assente e il `warning`.

- [ ] **Step 3: Implementare.** Il documento è appena stato letto, quindi un 404 sul motivo vuol dire che FIC non ne ha uno: `rejection_reason: null`, senza `warning`. Restano le descrizioni di oggi per `not_sent`, `pending`, `accepted`, `not_delivered`, `delivered` e assente. Le altre:

  | Stato | Descrizione |
  | --- | --- |
  | `sent` | Inviata allo SDI |
  | `attempt` | Invio in corso: può richiedere fino a 2 ore |
  | `processing` | In consegna al destinatario da parte dello SDI |
  | `error` | Errore durante l'invio: da reinviare |
  | `discarded` | Scartata dallo SDI: da correggere e reinviare |
  | `rejected` | Rifiutata dal cliente: da correggere |
  | `no_response` | Nessuna risposta del cliente entro i termini |
  | `manual_accepted` | Accettata (registrata a mano) |
  | `manual_rejected` | Rifiutata (registrata a mano) |
  | `missing` | Fattura elettronica assente |

- [ ] **Step 4: Aggiornare descrizione, manifest, README e CHANGELOG** (`- NEW:` per `rejection_reason`, `- FIX:` per gli stati), rieseguire i test (tutti verdi) e **commit** — `feat: get_invoice_status riporta il motivo dello scarto SDI (#20)`

---

### Task 4: letture e rifiuti sulle autofatture

**Files:** Modify `server.py` — `_NOT_RECEIVABLE_TYPES` (245), `list_invoices` (~803 e ~1211), `get_invoice` (~1263), `update_document` (~973 e ~1564), `set_payment` (~1125 e ~2191), descrizioni di `delete_invoice` (~1018), `list_received_documents` (~1070) e `create_received_document` (~1175); `manifest.json`, `README.md`, `CHANGELOG.md`; Test `tests/test_tools_self_invoices.py`

- [ ] **Step 1: Scrivere i test**

```python
@pytest.mark.parametrize("doc_type", ["self_supplier_invoice", "self_invoice"])
def test_a_self_invoice_is_neither_collected_nor_paid(server_module, doc_type):
    doc = {"type": doc_type, "payments_list": [
        {"amount": 122.0, "due_date": "2026-03-20", "status": "reversed"}]}
    assert server_module._payment_summary(doc) == \
        {"payment_status": None, "due_date": None, "outstanding": None}


def test_get_invoice_reports_the_e_invoice_fields(server_module):
    doc = _self_doc(ei_data={"payment_method": "MP05", "invoice_date": "2026-03-05"})
    payload, _ = _call(server_module, "get_invoice", {"document_id": 42}, doc)
    assert payload["numeration"] == "Autofattura"
    assert payload["ei_data"]["invoice_date"] == "2026-03-05"  # date, non str, nell'SDK
    assert payload["ei_raw"] == _raw()


def test_get_invoice_omits_them_when_absent(server_module):
    doc = _self_doc(numeration=None, ei_data=None, ei_raw=None)
    payload, _ = _call(server_module, "get_invoice", {"document_id": 42}, doc)
    assert not {"numeration", "ei_data", "ei_raw"} & payload.keys()


@pytest.mark.parametrize("name,arguments,doc", [
    ("update_document", {"document_id": 42, "visible_subject": "x"}, _self_doc()),
    ("set_payment", {"document_id": 42, "document_type": "issued", "status": "paid"}, _self_doc()),
    ("set_payment", {"document_id": 42, "document_type": "received", "status": "paid"},
     {"id": 42, "type": "self_invoice", "date": "2026-03-20", "payments_list": [
         {"amount": 122.0, "due_date": "2026-03-20", "status": "reversed"}]}),
])
def test_a_self_invoice_is_not_rewritten(server_module, name, arguments, doc):
    payload, modify = _call(server_module, name, arguments, doc)
    assert payload["success"] is False and "autofattura" in payload["error"].lower()
    modify.assert_not_called()
```

  `_call(server, name, arguments, doc) -> tuple[dict, MagicMock]` sta accanto a `_send`: fa restituire `doc` a `get_issued_document` e `get_received_document` e mette **lo stesso** mock su `modify_issued_document` e `modify_received_document`; `clients_api.get_client` è finto anche lui, o il test rosso chiamerebbe FIC. Un test su `list_invoices` con `type: "self_supplier_invoice"` asserisce `documents[0]["numeration"] == "Autofattura"`.

- [ ] **Step 2: Eseguirli.** Atteso: falliscono tutti, tranne quello sui campi assenti.

- [ ] **Step 3: Implementare.** I rifiuti stanno subito dopo la lettura del documento. Quello di `update_document` dice di eliminare la bozza con `delete_invoice` e ricrearla. `get_invoice` serializza con `default=str`. Descrizioni: `list_invoices` elenca `self_supplier_invoice` tra i tipi e lo mette tra quelli con `payment_status` null; `list_received_documents`, che usa lo stesso `_payment_summary`, dice lo stesso di `self_invoice` accanto al DDT passivo, e la sezione Listings del README lo dice di entrambi; `create_received_document` dice che `self_invoice` non genera un TD17 e rimanda a `create_self_invoice`; `delete_invoice` cita le autofatture.

- [ ] **Step 4: Aggiornare manifest, README e CHANGELOG** (`- FIX:` per i riepiloghi, `- CHANGE:` per i rifiuti, `- NEW:` per i campi letti), rieseguire i test più `tests/test_tools_payments.py` (tutti verdi) e **commit** — `feat: riconosce le autofatture in letture e pagamenti (#20)`

---

### Task 5: fornitore, duplicati e serie (dopo il passo 0)

**Files:** Modify `server.py` — `suppliers_api = SuppliersApi(api_client)` accanto agli altri client; helper dopo quelli del task 2; Test `tests/test_tools_self_invoices.py`

**Interfaces:**

- Consumes: `_original_references` (task 2), `_all_pages`, `get_total_from_doc`.
- Produces:
  - `_resolve_supplier(supplier_id: int | None, entity: dict) -> tuple[dict | None, str | None, list[dict]]`: fornitore, errore, candidati `{"id", "name"}`.
  - `_entity_of_supplier(supplier: dict) -> dict`: l'anagrafica da copiare nel documento. Prende da `supplier` i campi non vuoti tra `id`, `name`, `vat_number`, `tax_code`, `address_street`, `address_city`, `address_postal_code`, `address_province` e `country`, e aggiunge `ei_code: "M5UXCR1"`, perché il destinatario è l'azienda. Non si riusa `build_entity_from_client`: cerca il codice destinatario tra i **clienti**, dove lo stesso id è un'altra azienda.
  - `_self_invoices_since(year: int) -> tuple[list[dict], bool]`: documenti con `date >= '{year}-01-01'`, `fieldset="detailed"`, e il flag di elenco troncato.
  - `_duplicate_self_invoice(documents, *, number: str, date: datetime.date, supplier: dict, negative: bool) -> dict | None`
  - `_latest_numeration(documents) -> str | None`

- [ ] **Step 1: Scrivere i test**

```python
SUPPLIER = {"id": 7, "name": "Example Cloud Ltd", "vat_number": "IE0000000X",
            "address_street": "1 Example Street", "address_city": "Dublin",
            "address_postal_code": "D01", "country": "Irlanda"}


def _duplicate(server, docs, number="INV-1", date="2026-03-05", negative=False, supplier=SUPPLIER):
    return server._duplicate_self_invoice(
        docs, number=number, date=datetime.strptime(date, "%Y-%m-%d").date(),
        supplier=supplier, negative=negative)


@pytest.mark.parametrize("number,date,found", [
    ("INV-1", "2026-03-05", True),
    (" inv-1 ", "2026-03-05", True),
    ("INV-2", "2026-03-05", False),
    ("INV-1", "2026-08-31", True),     # 179 giorni
    ("INV-1", "2026-09-01", False),    # 180 giorni
    ("INV-1", "2027-03-05", False),
])
def test_duplicate_key(server_module, number, date, found):
    assert bool(_duplicate(server_module, [_self_doc()], number, date)) is found


def test_duplicate_across_new_year(server_module):
    doc = _self_doc(ei_raw=_raw(refs=(("INV-1", "2025-12-30"),)))
    assert _duplicate(server_module, [doc], date="2026-01-03")


def test_duplicate_looks_at_every_linked_invoice(server_module):
    doc = _self_doc(ei_raw=_raw(refs=(("INV-0", "2026-02-05"), ("INV-1", "2026-03-05"))))
    assert _duplicate(server_module, [doc])


def test_duplicate_ignores_the_opposite_sign(server_module):
    negative = _self_doc(payments_list=[
        {"amount": -122.0, "due_date": "2026-03-20", "status": "reversed"}])
    assert not _duplicate(server_module, [negative])
    assert _duplicate(server_module, [negative], negative=True)


@pytest.mark.parametrize("entity,found", [
    ({"id": 7}, True), ({"vat_number": "IE0000000X"}, True),
    ({"name": " example cloud ltd "}, True), ({"id": 8, "name": "Altro"}, False),
])
def test_duplicate_matches_the_supplier_on_any_key(server_module, entity, found):
    assert bool(_duplicate(server_module, [_self_doc(entity=entity)])) is found


def test_doubt_counts_as_a_duplicate(server_module):
    undated = _self_doc(ei_raw=_raw(refs=(("INV-1", None),)))
    assert _duplicate(server_module, [undated], date="2024-01-01")
    assert _duplicate(server_module, [_self_doc(payments_list=None)], negative=True)


def test_incomplete_self_invoices_are_skipped(server_module):
    bare = _self_doc(ei_raw=None, payments_list=None, numeration=None, entity=None,
                     date="2026-05-01")
    assert _duplicate(server_module, [bare]) is None
    assert server_module._latest_numeration([_self_doc(), bare]) == "Autofattura"
    assert server_module._latest_numeration([bare]) is None
```

  Per `_resolve_supplier`, con `get_supplier` e `list_suppliers` finti:

  | Test | Dati | Atteso |
  | --- | --- | --- |
  | `test_supplier_id_wins` | `supplier_id=7`, spesa con un'altra partita IVA | fornitore 7, `list_suppliers` non chiamato |
  | `test_supplier_by_expense_id_vat_then_name` | id sulla spesa; poi solo partita IVA; poi solo nome con maiuscole diverse | fornitore 7 in tutti e tre |
  | `test_unknown_supplier_id_is_refused` | `NotFoundException` su `supplier_id` | errore, nessuna ricerca per nome |
  | `test_ambiguous_supplier_lists_candidates` | due fornitori con la stessa partita IVA | errore, candidati con i due id |
  | `test_missing_supplier_lists_similar_names` | nessuna corrispondenza | errore, candidati il cui nome contiene quello cercato o ne è contenuto, al massimo 10 |
  | `test_truncated_registry_asks_for_the_id` | `last_page` oltre `MAX_PAGES` | errore che chiede `supplier_id` |
  | `test_incomplete_supplier_names_the_fields` | senza `country` e `address_city` | errore che nomina paese e città |

- [ ] **Step 2: Eseguirli.** Atteso: `AttributeError` sugli helper mancanti.

- [ ] **Step 3: Implementare.** Il fornitore si confronta in locale sull'elenco completo (`_all_pages(suppliers_api.list_suppliers, ...)`), non con il filtro `q`: un apostrofo nel nome romperebbe la query. Nessuna cache. `_latest_numeration` ordina per data e poi id. Un totale assente o zero non esclude il duplicato.

- [ ] **Step 4: Rieseguire i test** (tutti verdi) e **commit** — `feat: risolve fornitore e duplicati per le autofatture (#20)`

---

### Task 6: `create_self_invoice` (dopo il passo 0)

**Files:** Modify `server.py` — costanti `SELF_INVOICE_*`, `Tool` dopo `create_proforma`, ramo in `call_tool()`; `manifest.json`, `README.md` (tabella, `25 tools` → `26 tools`, permessi alla riga 95), `CHANGELOG.md`; Test `tests/test_tools_self_invoices.py`

**Interfaces:**

- Consumes: tutti gli helper dei task 2 e 5, `build_items_list`, `_strip_local_fields`, `_iso_date`, `_stored_totals`.
- Produces: il tool `create_self_invoice`, argomenti come nella tabella della spec, `required: ["received_document_id", "date"]`, annotazione `_ann()`. Risposta: `success`, `id`, `number`, `numeration`, `type`, `status: "bozza"`, `date`, `supplier`, `amount_net`, `amount_vat`, `total`, `ei_status`, `original_invoice: {number, date}`, `td_code`, `xml_valid` (`true`/`false`/`null`), `xml_errors`; se serve `nota`, `nota_importo`, `warning`.

- [ ] **Step 1: Scrivere l'helper e i test del corpo inviato.** `_create(server, args=None, expense=None, supplier=SUPPLIER, existing=(), pages=1, verify=VERIFIED, xml=None) -> tuple[dict, MagicMock]` sostituisce `get_received_document`, `get_supplier`, `list_suppliers`, `list_issued_documents`, `create_issued_document`, `verify_e_invoice_xml` e `get_e_invoice_xml`. Sostituisce anche `clients_api.get_client`, con un cliente 7 che ha `ei_code` `ABCDEFG`: se il codice destinatario venisse dai clienti, il test del corpo fallirebbe. La spesa di base è `expense`, numero `INV-1`, data `2026-03-05`, netto 100, IVA 0, EUR, nome del fornitore; `existing` di base contiene un'autofattura con numero `OLD-1`; `create_issued_document` restituisce il corpo ricevuto passato da `CreateIssuedDocumentRequest`, con `id` 42 e `number` 4, così ciò che l'SDK perderebbe si vede.

```python
def test_create_self_invoice_body(server_module):
    payload, create = _create(server_module)
    request = create.call_args.kwargs["create_issued_document_request"]
    body = request["data"]
    assert request["options"] == {"fix_payments": True}
    assert body["type"] == "self_supplier_invoice" and body["e_invoice"] is True
    assert body["date"] == "2026-03-20" and body["numeration"] == "Autofattura"
    assert "number" not in body
    assert body["entity"] == {**SUPPLIER, "ei_code": "M5UXCR1"}
    assert body["items_list"][0]["qty"] == 1
    assert body["items_list"][0]["net_price"] == 100.0
    assert body["items_list"][0]["vat"] == {"id": 0}  # il 22% attivo in VAT_TYPES
    assert body["items_list"][0]["name"] == \
        "integrazione/autofattura per acquisto servizi dall'estero"
    assert body["payments_list"] == [
        {"amount": 122.0, "due_date": "2026-03-20", "status": "reversed"}]
    assert body["ei_data"] == {"payment_method": "MP05"}
    raw = body["ei_raw"]
    assert raw["FatturaElettronicaBody"]["DatiGenerali"] == {
        "DatiGeneraliDocumento": {"TipoDocumento": "TD17"},
        "DatiFattureCollegate": [{"IdDocumento": "INV-1", "Data": "2026-03-05"}]}
    assert raw["FatturaElettronicaHeader"]["CedentePrestatore"]["DatiAnagrafici"] == \
        {"RegimeFiscale": "RF01"}
    assert (payload["amount_net"], payload["amount_vat"], payload["total"]) == (100.0, 22.0, 122.0)
    assert payload["xml_valid"] is True and payload["td_code"] == "TD17"
    assert not {"warning", "nota", "nota_importo"} & payload.keys()


@pytest.mark.parametrize("expense", [
    {"type": "passive_credit_note", "amount_net": 100.0},
    {"type": "passive_credit_note", "amount_net": -100.0},
    {"type": "expense", "amount_net": -100.0},
])
def test_a_reduction_is_a_negative_td17(server_module, expense):
    payload, create = _create(server_module, expense=expense, xml=_xml(taxable="-100.00"))
    body = create.call_args.kwargs["create_issued_document_request"]["data"]
    assert body["type"] == "self_supplier_invoice"
    assert body["items_list"][0]["net_price"] == -100.0
    assert body["payments_list"][0]["amount"] == -122.0
    assert payload["total"] == -122.0 and payload["nota"] and "warning" not in payload


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("args,vat_id,total", [
    ({"vat_rate": 10}, 3, 110.0),
    ({"vat_id": 3}, 3, 110.0),
    ({"vat_rate": 0}, 6, 100.0),       # un solo 0% attivo: non è ambiguo
])
def test_the_vat_rate_reaches_the_line(server_module, args, vat_id, total, sign):
    payload, create = _create(server_module, args, {"amount_net": sign * 100.0},
                              xml=_xml(taxable=f"{sign * 100:.2f}"))
    body = create.call_args.kwargs["create_issued_document_request"]["data"]
    assert body["items_list"][0]["vat"] == {"id": vat_id}
    assert body["payments_list"][0]["amount"] == payload["total"] == sign * total


@pytest.mark.parametrize("doc_type,net,sign", [
    ("expense", 100.0, 1), ("expense", -100.0, -1), ("passive_credit_note", 100.0, -1)])
def test_amount_net_replaces_the_expense_net(server_module, doc_type, net, sign):
    payload, create = _create(server_module, {"amount_net": 150.004},
                              {"type": doc_type, "amount_net": net},
                              xml=_xml(taxable=f"{sign * 150:.2f}"))
    body = create.call_args.kwargs["create_issued_document_request"]["data"]
    assert body["items_list"][0]["net_price"] == sign * 150.0
    assert "100" in payload["nota_importo"] and "150" in payload["nota_importo"]
    assert "warning" not in payload
```

- [ ] **Step 2: Scrivere i test dei rifiuti e dei controlli dopo la creazione**

```python
LONG = "X" * 21


@pytest.mark.parametrize("args,expense,word", [
    ({"date": None}, {}, "date"),
    ({"date": "2099-01-01"}, {}, "futuro"),
    ({"date": "2026-03-04"}, {}, "precede"),
    ({}, {"type": "self_invoice"}, "self_invoice"),
    ({}, {"amount_net": 0}, "netto"),
    ({}, {"amount_vat": 22.0}, "IVA"),
    ({}, {"currency": {"id": "USD"}}, "USD"),
    ({"amount_net": 0}, {}, "amount_net"),
    ({"amount_net": -5}, {}, "amount_net"),
    ({}, {"invoice_number": None}, "original_invoice_number"),
    ({"original_invoice_number": "INV-9"}, {}, "original_invoice_date"),
    ({"original_invoice_number": LONG, "original_invoice_date": "2026-03-05"}, {}, "20 caratteri"),
    ({}, {"invoice_number": LONG}, "20 caratteri"),
])
def test_create_self_invoice_refuses(server_module, args, expense, word):
    payload, create = _create(server_module, args, expense)
    assert payload["success"] is False and word in payload["error"]
    create.assert_not_called()


@pytest.mark.parametrize("net", [100.0, -100.0])
def test_an_ambiguous_zero_rate_is_refused(server_module, net):
    rates = MagicMock(data=[_sdk_obj({"id": i, "value": 0.0, "description": f"Natura {i}",
                                      "is_disabled": False, "default": False}) for i in (6, 7)])
    with patch.object(server_module.info_api, "list_vat_types", return_value=rates):
        payload, create = _create(server_module, {"vat_rate": 0}, {"amount_net": net})
    assert payload["success"] is False and "vat_id" in payload["error"]
    create.assert_not_called()


def test_a_duplicate_is_refused_with_its_details(server_module):
    payload, create = _create(server_module, existing=[_self_doc(id=9, ei_status="discarded")])
    assert payload["success"] is False
    assert payload["autofattura_esistente"] == {
        "id": 9, "number": 3, "date": "2026-03-20", "ei_status": "discarded"}
    assert "send_to_sdi" in payload["error"]
    create.assert_not_called()


@pytest.mark.parametrize("kwargs,word", [
    ({"existing": []}, "numeration"),
    ({"pages": 11}, "pannello"),
])
def test_an_unusable_listing_is_refused(server_module, kwargs, word):
    payload, create = _create(server_module, **kwargs)
    assert payload["success"] is False and word in payload["error"]
    create.assert_not_called()


INVALID = UnprocessableEntityException(status=422, data=VerifyEInvoiceXmlErrorResponse.from_dict(
    {"error": {"validation_result": {"xml_errors": ["CAP mancante"]}}}))


@pytest.mark.parametrize("kwargs,valid", [
    ({"verify": INVALID}, False),
    ({"verify": TimeoutError("lento")}, None),
    ({"xml": _xml(td="TD01")}, True),
    ({"xml": _xml(refs=())}, True),
    ({"xml": _xml(taxable="99.00")}, True),
    ({"xml": ApiException(status=0, reason="Unsupported content type: application/xml")}, True),
])
def test_a_wrong_draft_is_reported_not_hidden(server_module, kwargs, valid):
    payload, _ = _create(server_module, **kwargs)
    assert payload["success"] is True and payload["id"] == 42
    assert payload["xml_valid"] is valid and payload["warning"]


def test_a_credit_with_a_positive_xml_is_flagged(server_module):
    payload, _ = _create(server_module, expense={"type": "passive_credit_note"}, xml=_xml())
    assert "imponibile" in payload["warning"]
```

  Altri tre test: `numeration` passata vince anche con elenco vuoto; `list_issued_documents` riceve `type="self_supplier_invoice"` e un `q` con `2025-01-01` per una fattura del 2026; `original_invoice_date` da sola sostituisce la data della spesa.

- [ ] **Step 3: Eseguirli.** Atteso: `Tool 'create_self_invoice' non trovato`.

- [ ] **Step 4: Implementare.** Ordine: argomenti, spesa, fornitore, elenco delle autofatture (duplicati, poi serie), riga con `build_items_list`, creazione, verifica, lettura dell'XML. Verifica e lettura non fanno mai uscire un'eccezione. `amount_net` si arrotonda a due decimali ed è un valore senza segno: il segno resta quello del documento, quindi su un `expense` negativo 150 diventa -150. Un XML sbagliato produce un `warning` che dice di non inviare e di usare `delete_invoice`; un controllo non riuscito ne produce uno diverso, che dice di non ricreare la bozza. I valori del passo 0 stanno nelle costanti `SELF_INVOICE_*`; se differiscono da quelli nei test, si aggiornano entrambi.

- [ ] **Step 5: Dichiarare il tool.** La descrizione dice: crea una bozza e non invia mai; chiede conferma all'utente; `warning` vuol dire non inviare; niente chiamate in parallelo sulla stessa spesa; una nota di credito produce un TD17 negativo; il fornitore deve avere paese, indirizzo e città in anagrafica. Aggiungere manifest, riga e conteggio nel README, permessi `issued_documents.self_invoices:a` ed `entity.suppliers:r`, voce `- NEW:` nel CHANGELOG.

- [ ] **Step 6: Rieseguire i test** (tutti verdi) e **commit** — `feat: create_self_invoice crea la bozza TD17 da una spesa (#20)`

---

### Task 7: prova della bozza e PR

- [ ] **Step 1: Versione** — `./scripts/bump.sh minor`, poi rileggere la sezione `## vX.Y.Z` del CHANGELOG. Se nel frattempo è uscita la PR della issue 22, prima si unisce `origin/main-ctmobi` e si rieseguono i test.

- [ ] **Step 2: Controlli completi**

```bash
uv run --frozen --with pytest pytest -q tests/ && ./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh
```

  Atteso: nessun test fallito e `OK` in fondo. A mano: 26 righe nella tabella del README.

- [ ] **Step 3: Prova dal vivo, prima del merge.** L'utente sceglie una spesa di importo piccolo, conferma e lancia dal checkout, con `FIC_ACCESS_TOKEN` e `FIC_COMPANY_ID` nel proprio ambiente:

```bash
uv run --frozen python -c "import asyncio, server; print(asyncio.run(server.call_tool('create_self_invoice', {'received_document_id': ID, 'date': 'AAAA-MM-GG'}))[0].text)"
```

  Poi rilegge la bozza con lo stesso comando e `get_invoice`. Si confronta con un'autofattura del pannello: serie, codice, regime, riferimento, rata, importi. Ogni valore reale resta fuori da PR e commit.

- [ ] **Step 4: Decidere su `ei_raw`.** Se `get_invoice` non lo riporta, FIC non lo conserva: il controllo dei duplicati non vede i TD17 del tool, quindi ci si ferma e si rivede la spec con l'utente; inoltre in `_self_invoice_xml_error` si accetta solo `TD17`, l'ultimo caso di `test_send_to_sdi_sends_a_coherent_self_invoice` passa tra i rifiuti, e descrizione e spec lo dicono.

- [ ] **Step 5: PR** verso `main-ctmobi`, titolo `feat: autofatture TD17, bozza, invio e scarti (#20)`, dopo `python3 scripts/release_tools.py check-pr --title "..." --base-ref origin/main-ctmobi`. La issue 20 resta aperta: manca la parte 2.

- [ ] **Step 6: Dopo il merge**, ogni scrittura confermata dall'utente: caricare il `.mcpb` nell'allowlist; inviare la prima bozza e attendere l'esito SDI; alla prima fattura saldata con un credito, controllare che la spesa senza conto risulti pagata; alla prima nota di credito estera, ripetere il confronto con l'autofattura negativa. Poi si pianifica la parte 2.
