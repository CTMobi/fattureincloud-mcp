# Stato di pagamento negli elenchi e conti freschi — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ogni riga di `list_invoices` / `list_received_documents` dice cosa resta da incassare/pagare, e `resolve_payment_account` trova un conto creato dopo l'ultima lettura della cache.

**Architecture:** Un helper puro in `server.py` riassume `payments_list` in tre campi, chiamato da entrambi i tool di elenco. `resolve_payment_account` invalida la cache `payment_accounts` e rilegge una volta sola quando l'id/nome non corrisponde.

**Tech Stack:** Python, low-level `mcp.server.Server`, `fattureincloud-python-sdk<3`, pytest con mock.

**Spec:** `docs/superpowers/specs/2026-12-19-payment-status-in-lists-design.md`

## Global Constraints

- Nessun tool nuovo; `manifest.json` cambia solo nelle `description` dei due tool di elenco; nel README cambia solo il paragrafo "Listings", non la tabella.
- Test solo mock; comando: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/`.
- Stato normalizzato sempre con `_payment_status` (`paid` / `not_paid` / `reversed`).
- `reversed` conta come non pagata.
- Importi di `outstanding` in valore assoluto, `round(..., 2)`, calcolati sulle rate (per i passivi: lordo meno ritenuta). Le `description` dicono che non va sottratto da `total`.
- Proforma: i tre campi sono `null` (una proforma non è un credito). Esteso in review finale a quote, order, delivery_note, work_report, supplier_order, passive_delivery_note.
- Nessun fallback sul "primo conto disponibile".
- Voci CHANGELOG sotto `## v2.1.0` (non ancora taggata): `- CHANGE:` per i campi, `- FIX:` per il refetch.
- Nessun nuovo file nomina il progetto upstream (`tests/test_branding.py`).

## Review Focus

1. Rata con `status` mancante/`None` (`_payment_status` → `""`): va trattata come non pagata, non come pagata.
2. Rata con `amount` `None`: conta 0 in `outstanding` e in `total`, nessun `TypeError` né nell'helper né nel tool (oggi `get_total_from_doc` solleva `TypeError` già prima dell'helper).
3. `due_date` come oggetto `date` dell'SDK (non stringa): va serializzato `YYYY-MM-DD` e il minimo calcolato correttamente.
4. Refetch su conto mancante quando la rilettura stessa fallisce (eccezione API): l'eccezione propaga come oggi, nessun loop.
5. `payments_list` presente ma vuota (`[]`): stessi `null` del caso assente.

Test per 1, 2, 3, 5 in Task 1; per 4 in Task 2.

---

### Task 1: campi di pagamento negli elenchi

**Files:**

- Modify: `server.py` — nuovo helper vicino a `_payment_status` (~riga 197); `get_total_from_doc` (riga 72, `amount: None`); handler `list_invoices` (~1163) e `list_received_documents` (riga dei `docs.append`); `description` dei due `Tool` (~733, ~999)
- Modify: `manifest.json` — `description` di `list_invoices` e `list_received_documents` (aggiungere "with payment status per document")
- Modify: `README.md` — paragrafo "Listings" (~riga 127): citare `payment_status`, `due_date`, `outstanding` e che `outstanding` è sulle rate, non da sottrarre a `total`
- Modify: `CHANGELOG.md`
- Test: `tests/test_tools_payments.py`

**Interfaces:**

- Produces: `_payment_summary(doc: dict) -> dict` con chiavi esatte `payment_status`, `due_date`, `outstanding`.

- [ ] **Step 1: Test dell'helper** (in `tests/test_tools_payments.py`, usando `_issued_doc` / `_rate` esistenti)

```python
def test_payment_summary_states(server_module):
    s = server_module._payment_summary
    assert s(_issued_doc([_rate(1220.0, "2026-02-09", "paid")])) == \
        {"payment_status": "paid", "due_date": None, "outstanding": 0.0}
    assert s(_issued_doc([_rate(610.0, "2026-02-09", "paid"), _rate(610.0, "2026-03-09")])) == \
        {"payment_status": "partially_paid", "due_date": "2026-03-09", "outstanding": 610.0}
    assert s(_issued_doc([_rate(500.0, "2026-04-01"), _rate(720.0, "2026-03-01")])) == \
        {"payment_status": "not_paid", "due_date": "2026-03-01", "outstanding": 1220.0}

def test_payment_summary_reversed_counts_as_open(server_module):
    out = server_module._payment_summary(_issued_doc([_rate(1220.0, "2026-02-09", "reversed")]))
    assert out == {"payment_status": "not_paid", "due_date": "2026-02-09", "outstanding": 1220.0}

def test_payment_summary_credit_note_negative_amounts(server_module):
    out = server_module._payment_summary(_issued_doc([_rate(-244.0, "2026-02-09")]))
    assert out["outstanding"] == 244.0

def test_payment_summary_without_installments(server_module):
    nulls = {"payment_status": None, "due_date": None, "outstanding": None}
    assert server_module._payment_summary(_received_doc(None)) == nulls
    assert server_module._payment_summary(_received_doc([])) == nulls

def test_payment_summary_proforma_is_null(server_module):
    doc = _issued_doc([_rate(1220.0, "2026-02-09")])
    doc["type"] = "proforma"
    assert server_module._payment_summary(doc) == \
        {"payment_status": None, "due_date": None, "outstanding": None}

def test_payment_summary_tolerates_missing_status_and_amount(server_module):
    out = server_module._payment_summary(_issued_doc([{"amount": None, "due_date": "2026-02-09"}]))
    assert out == {"payment_status": "not_paid", "due_date": "2026-02-09", "outstanding": 0.0}

def test_payment_summary_sdk_shaped_dates(server_module):
    doc = _sdk_shaped(_issued_doc([_rate(1220.0, "2026-02-09")]))
    out = server_module._payment_summary(doc)
    assert out["due_date"] == "2026-02-09"
    assert out["payment_status"] == "not_paid"
```

- [ ] **Step 2: Verifica che falliscano**

Run: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_tools_payments.py -k payment_summary`
Expected: FAIL, `AttributeError: ... '_payment_summary'`

- [ ] **Step 3: Implementa `_payment_summary(doc: dict) -> dict` in `server.py`**

Lista vuota/assente, o `_enum_value(doc.get("type")) == "proforma"` → tutti `None`. Altrimenti: "aperta" = `_payment_status(p) != "paid"`; `payment_status` `paid` se nessuna aperta, `not_paid` se tutte aperte, sennò `partially_paid`; `due_date` = min di `str(p["due_date"])[:10]` tra le aperte che ne hanno una, `None` se nessuna; `outstanding` = `round(sum(abs(p.get("amount") or 0) for aperte), 2)`.

- [ ] **Step 4: Verifica che passino**

Run: stesso comando dello Step 2. Expected: PASS

- [ ] **Step 5: Test dei due tool**

```python
def test_list_invoices_reports_payment_status(server_module):
    server = server_module
    doc = MagicMock()
    doc.to_dict.return_value = _issued_doc([_rate(610.0, "2026-02-09", "paid"), _rate(610.0, "2026-03-09")])
    listed = MagicMock(); listed.data = [doc]; listed.last_page = 1
    with patch.object(server.issued_api, "list_issued_documents", return_value=listed):
        row = json.loads(_run(server.call_tool("list_invoices", {"year": 2026}))[0].text)["documents"][0]
    assert row["payment_status"] == "partially_paid"
    assert row["due_date"] == "2026-03-09"
    assert row["outstanding"] == 610.0

def test_list_invoices_credit_note_payment_status(server_module):
    server = server_module
    payload = _issued_doc([_rate(-244.0, "2026-02-09")]); payload["type"] = "credit_note"
    doc = MagicMock(); doc.to_dict.return_value = payload
    listed = MagicMock(); listed.data = [doc]; listed.last_page = 1
    with patch.object(server.issued_api, "list_issued_documents", return_value=listed):
        row = json.loads(_run(server.call_tool("list_invoices", {"year": 2026, "type": "credit_note"}))[0].text)["documents"][0]
    assert row["total"] == -244.0
    assert row["payment_status"] == "not_paid"
    assert row["outstanding"] == 244.0

def test_list_received_documents_reports_payment_status(server_module):
    server = server_module
    doc = MagicMock()
    doc.to_dict.return_value = _received_doc([_rate(610.0, "2026-01-10")])
    listed = MagicMock(); listed.data = [doc]; listed.last_page = 1
    with patch.object(server.received_api, "list_received_documents", return_value=listed):
        row = json.loads(_run(server.call_tool("list_received_documents", {"year": 2026}))[0].text)["documents"][0]
    assert row["payment_status"] == "not_paid"
    assert row["outstanding"] == 610.0

def test_list_received_documents_outstanding_is_net_of_withholding(server_module):
    server = server_module
    payload = _received_doc([_rate(510.0, "2026-01-10")]); payload["amount_withholding_tax"] = 100.0
    doc = MagicMock(); doc.to_dict.return_value = payload
    listed = MagicMock(); listed.data = [doc]; listed.last_page = 1
    with patch.object(server.received_api, "list_received_documents", return_value=listed):
        row = json.loads(_run(server.call_tool("list_received_documents", {"year": 2026}))[0].text)["documents"][0]
    assert row["total"] == 610.0
    assert row["outstanding"] == 510.0

def test_list_invoices_tolerates_installment_without_amount(server_module):
    server = server_module
    doc = MagicMock()
    doc.to_dict.return_value = _issued_doc([{"amount": None, "due_date": "2026-02-09"}, _rate(1220.0, "2026-03-09")])
    listed = MagicMock(); listed.data = [doc]; listed.last_page = 1
    with patch.object(server.issued_api, "list_issued_documents", return_value=listed):
        row = json.loads(_run(server.call_tool("list_invoices", {"year": 2026}))[0].text)["documents"][0]
    assert row["total"] == 1220.0
    assert row["outstanding"] == 1220.0
```

- [ ] **Step 6: Verifica che falliscano**, poi aggiungi `**_payment_summary(d)` al dict di riga in entrambi gli handler; in `get_total_from_doc` (`server.py:72`) somma `p.get('amount') or 0` invece di `p.get('amount', 0)`; aggiungi alle due `description` dei `Tool` la frase: "Ogni documento riporta payment_status (paid / not_paid / partially_paid; null se il documento non ha rate o è una proforma, che non è un credito), due_date (prima scadenza aperta) e outstanding: importo ancora da incassare/pagare, sempre positivo e calcolato sulle rate (le stornate contano come aperte). Non sottrarlo da total: total ha il segno del documento e, sui documenti passivi, è il lordo, mentre le rate sono al netto della ritenuta d'acconto." Aggiorna il paragrafo "Listings" del README nello stesso senso. Aggiorna le due `description` in `manifest.json`.

- [ ] **Step 7: Suite completa**

Run: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/`
Expected: tutti PASS (incluso `test_branding.py`).

- [ ] **Step 8: CHANGELOG** — sotto `## v2.1.0`: `- CHANGE: list_invoices e list_received_documents riportano per ogni documento payment_status, due_date (prima scadenza aperta) e outstanding, letti da payments_list senza chiamate aggiuntive; reversed conta come aperta, gli importi sono in valore assoluto e calcolati sulle rate, un documento senza rate o una proforma dà null.` e `- FIX: list_invoices non va più in TypeError su una rata con amount null: get_total_from_doc la conta 0.`

- [ ] **Step 9: Commit**

```bash
git add server.py manifest.json README.md CHANGELOG.md tests/test_tools_payments.py
git commit -m "feat: stato di pagamento per riga in list_invoices e list_received_documents"
```

---

### Task 2: refetch dei conti su mancato match

**Files:**

- Modify: `server.py:158-188` (`resolve_payment_account`)
- Modify: `CHANGELOG.md`
- Test: `tests/test_tools_payments.py`

**Interfaces:**

- Consumes: `cache.invalidate(resource, company_id)`, `fetch_payment_accounts(*, company_id)`.
- Produces: `resolve_payment_account(value)` — firma e ritorno `(account, error)` invariati; helper interno `_match_payment_account(accounts, value) -> (account, error, retryable: bool)`.

- [ ] **Step 1: Test** (la fixture patcha già `list_payment_accounts` con `ACCOUNTS`; ogni test parte da `cache.invalidate_all(100)`)

```python
NEW_ACCOUNT = {"id": 112, "name": "Carta aziendale", "type": "standard", "virtual": False}

def test_resolve_payment_account_refetches_on_miss(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)  # popola la cache con ACCOUNTS
    with patch.object(server.info_api, "list_payment_accounts",
                      return_value=_accounts_response(ACCOUNTS + [NEW_ACCOUNT])) as call:
        account, error = server.resolve_payment_account("Carta aziendale")
    assert error is None and account["id"] == 112
    assert call.call_count == 1
    assert server.fetch_payment_accounts(company_id=100)[-1]["id"] == 112  # cache aggiornata

def test_resolve_payment_account_no_refetch_on_hit(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)
    with patch.object(server.info_api, "list_payment_accounts") as call:
        account, _ = server.resolve_payment_account(110)
    assert account["id"] == 110
    call.assert_not_called()

def test_resolve_payment_account_still_missing_after_refetch(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)
    with patch.object(server.info_api, "list_payment_accounts",
                      return_value=_accounts_response(ACCOUNTS)) as call:
        account, error = server.resolve_payment_account(999)
    assert account is None and "999" in error
    assert call.call_count == 1

def test_resolve_payment_account_no_refetch_on_ambiguous(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)
    with patch.object(server.info_api, "list_payment_accounts") as call:
        account, error = server.resolve_payment_account("a")  # Banca Intesa e Cassa contanti
    assert account is None and "ambiguo" in error
    call.assert_not_called()

def test_resolve_payment_account_no_refetch_on_empty_registry(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    with patch.object(server.info_api, "list_payment_accounts",
                      return_value=_accounts_response([])) as call:
        account, error = server.resolve_payment_account(110)
    assert account is None and "vuota" in error
    assert call.call_count == 1  # un registro vuoto non va in cache: la prima lettura era già fresca

def test_resolve_payment_account_no_refetch_on_blank_name(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)
    with patch.object(server.info_api, "list_payment_accounts") as call:
        account, error = server.resolve_payment_account("   ")
    assert account is None and error
    call.assert_not_called()

def test_resolve_payment_account_refetch_failure_propagates(server_module):
    server = server_module
    import cache as cache_mod; cache_mod.invalidate_all(100)
    server.fetch_payment_accounts(company_id=100)
    with patch.object(server.info_api, "list_payment_accounts",
                      side_effect=RuntimeError("503")) as call:
        with pytest.raises(RuntimeError):
            server.resolve_payment_account(999)
    assert call.call_count == 1
```

- [ ] **Step 2: Verifica che falliscano**

Run: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_tools_payments.py -k resolve_payment_account`
Expected: FAIL su `refetches_on_miss` (error non None) e sui `call_count == 1` (0 chiamate).

- [ ] **Step 3: Implementa** — estrai la ricerca attuale (id / nome esatto / sottostringa unica) nell'helper `_match_payment_account(accounts, value) -> (account, error, retryable)`: `retryable` è `True` solo per un id o un nome non vuoto che non corrisponde a nessun conto, `False` per un nome ambiguo o vuoto/di soli spazi (niente da cercare in un'anagrafica più fresca). Non riconoscere il caso dal testo del messaggio. In `resolve_payment_account` chiamala, e se `retryable`, fai `cache.invalidate("payment_accounts", COMPANY_ID)`, rileggi con `fetch_payment_accounts(company_id=COMPANY_ID)` e richiama il match una volta. Nessun refetch se il nome è ambiguo (il conto esiste, va solo specificato) né se l'anagrafica è vuota (l'uscita anticipata attuale resta: `cache.cached` non salva un risultato vuoto, quindi la prima lettura era già dall'API). Verifica che `cache` sia già importato in `server.py`.

- [ ] **Step 4: Suite completa**

Run: `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/`
Expected: tutti PASS (inclusi i test esistenti `test_resolve_payment_account_*` e `test_payment_accounts_api_failure_is_not_cached`).

- [ ] **Step 5: CHANGELOG** — sotto `## v2.1.0`: `- FIX: resolve_payment_account rilegge l'anagrafica conti una volta, saltando la cache, quando l'id o il nome non corrisponde: un conto creato dopo l'ultima lettura restava irrisolvibile in set_payment e create_received_document fino alla scadenza della cache di 24h.`

- [ ] **Step 6: Commit**

```bash
git add server.py CHANGELOG.md tests/test_tools_payments.py
git commit -m "fix: conto di saldo non trovato rilegge l'anagrafica senza cache"
```
