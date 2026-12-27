# Pagamenti senza conto e paese del fornitore — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nessuna risposta dice registrato un pagamento che FattureInCloud ha ignorato, e il paese del fornitore si può indicare in `create_received_document` e correggere con `update_received_document`.

**Architecture:** Tutto in `server.py`. `set_payment` confronta le rate rilette con quelle richieste; `create_received_document` riconosce la rata rimasta da pagare per mancanza del conto; `resolve_country` traduce nome o codice nel nome italiano, con l'elenco in cache come gli altri registri.

**Tech Stack:** Python ≥ 3.10, `mcp.server.Server` low-level, `fattureincloud-python-sdk<3`, pytest con mock.

**Spec:** `docs/superpowers/specs/2026-12-27-conto-e-paese-ricevuti-design.md`

## Global Constraints

- Il codice parte da un ramo nuovo su `main-ctmobi` aggiornato (v2.6.0 o successiva).
- Repository pubblico: niente nomi di fornitori, importi, id o dati reali in codice, test, documenti, commit e PR.
- Nessuna chiamata a FattureInCloud dalla sessione, nemmeno col connettore. Il comportamento è già stato provato dal vivo: non serve un'altra prova.
- Il corpo inviato da `set_payment` non cambia. Senza `supplier_country` non cambiano nemmeno quelli degli altri due tool, e l'elenco dei paesi non si legge.
- Dopo una scrittura riuscita la risposta resta `success: true` con `warning`.
- Test solo con mock. Nei task 1-3 si eseguono i test indicati; la suite completa una volta, nel task 4.

## Decisioni prese qui, da guardare in review

- Il nome del paese si confronta con `_text_key`, come i nomi dei fornitori: ignora maiuscole, spazi e punteggiatura. Nei codici si ignorano solo maiuscole e spazi ai bordi: con `_text_key` il segnaposto `N/A` diventerebbe `NA`, la Namibia. Dopo la scrittura il nome salvato si confronta invece alla lettera con quello inviato, che viene dall'elenco di FattureInCloud: al peggio esce un avviso di troppo.
- Se il fornitore è un altro e si passa il paese, `country` non compare in `removed_supplier_fields`, nemmeno quando è lo stesso di prima: è un dato inviato, non uno perso.
- In creazione `supplier_country` c'è sempre nella risposta, `null` se FattureInCloud non lo riporta.
- L'avviso per la spesa rimasta da pagare dice anche di non registrarla di nuovo.
- Il confronto di `set_payment` riguarda solo lo stato della rata: se su una rata già pagata FattureInCloud ignorasse una data o un conto nuovi, non lo segnala. `payments` li mostra riletti.

## Review Focus

1. Ripetere `set_payment` su una rata già pagata: nessun avviso. (Task 1)
2. Conto inviato ma rata non salvata: l'avviso non dà la colpa al conto. (Task 1)
3. `supplier_country` vuoto o con un segnaposto (`""`, `-`, `N/A`): rifiuto, non un paese senza codice scelto per caso. (Task 3)
4. Fornitore nuovo nello stesso paese del vecchio: nessun avviso di "dato rimasto". (Task 3)
5. Elenco dei paesi non leggibile: errore dell'API e nessuna scrittura, in entrambi i tool. (Task 3)

## File

| File | Cosa cambia |
| --- | --- |
| `server.py` | `fetch_countries` e `resolve_country` prima di `resolve_payment_account`; `_corrected_supplier`, `_CORRECTABLE_FIELDS`, `_correctable_values`, `_received_update_warnings`; i tre `Tool` e i tre rami |
| `tests/test_tools_payments.py` | test dei task 1 e 2, in fondo |
| `tests/test_tools_received.py` | test del task 3, in fondo |
| `README.md`, `manifest.json`, `CHANGELOG.md`, `.claude/rules/fic-api.md`, design TD17, file di versione | task 4 |

Tutti i test qui sotto sono stati provati su una copia usa e getta: falliscono sul codice attuale, salvo quelli che fissano un comportamento già giusto, e passano con le modifiche descritte. La suite completa era verde.

---

### Task 1: `set_payment` riferisce quello che è stato salvato

**Files:** Modify `server.py` (`Tool` e ramo `set_payment`); Test `tests/test_tools_payments.py`

- [ ] **Step 1: scrivere i test, in fondo al file**

```python
# --- set_payment: requested against stored ----------------------------------
# Without an account FattureInCloud answers 200 and leaves an expense unpaid.

UNPAID = _rate(610.0, "2026-02-09")
PAID = _rate(610.0, "2026-02-09", "paid", paid_date="2026-02-05", payment_account={"id": 110})


def _pay_received(server, before, after, **arguments):
    with patch.object(server.received_api, "get_received_document",
                      return_value=_doc_response(_received_doc(before))), \
         patch.object(server.received_api, "modify_received_document",
                      return_value=_doc_response(after)):
        out = _run(server.call_tool("set_payment", {
            "document_id": 99, "document_type": "received", "status": "paid", **arguments}))
    payload = json.loads(out[0].text)
    assert payload["success"] is True
    return payload["message"], payload.get("warning", "")


def test_set_payment_without_an_account_does_not_claim_a_payment(server_module):
    message, warning = _pay_received(server_module, [UNPAID], _received_doc([UNPAID]),
                                     paid_date="2026-02-05")
    assert message == "Nessuna rata aggiornata sul documento #2026/123."
    assert "payment_index 0" in warning and "payment_account" in warning
    # the unpaid installment does not keep it: a retry without it would use today
    assert "paid_date 2026-02-05" in warning


def test_set_payment_replayed_on_a_paid_installment_does_not_warn(server_module):
    message, warning = _pay_received(server_module, [PAID], _received_doc([PAID]))
    assert message == "Pagamento registrato su 1 rata/e del documento #2026/123."
    assert warning == ""


def test_set_payment_all_names_only_the_installments_not_saved(server_module):
    message, warning = _pay_received(server_module, [PAID, UNPAID], _received_doc([PAID, UNPAID]),
                                     payment_index="all")
    assert message == "Pagamento registrato su 1 di 2 rata/e del documento #2026/123."
    # repeating "all" with an account would move the installment already paid
    assert "(payment_index 1)" in warning and "solo per queste rate" in warning


def test_set_payment_does_not_blame_an_account_that_was_sent(server_module):
    _, warning = _pay_received(server_module, [UNPAID], _received_doc([UNPAID]), payment_account=110)
    assert "payment_index 0" in warning and "senza conto" not in warning


@pytest.mark.parametrize("after, message", [
    (UNPAID, "Pagamento annullato su 1 rata/e del documento #2026/123."),
    (PAID, "Nessuna rata aggiornata sul documento #2026/123."),
])
def test_set_payment_not_paid_reports_what_was_stored(server_module, after, message):
    result, warning = _pay_received(server_module, [PAID], _received_doc([after]), status="not_paid")
    assert result == message
    assert "senza conto" not in warning and bool(warning) is (after is PAID)


def test_set_payment_without_a_schedule_in_the_response_is_not_verified(server_module):
    silent = {k: v for k, v in _received_doc([]).items() if k != "payments_list"}
    message, warning = _pay_received(server_module, [UNPAID], silent)
    assert message.startswith("Richiesta inviata") and "totali" in warning


@pytest.mark.parametrize("status", ["paid", "not_paid"])
def test_set_payment_without_a_status_in_the_response_is_not_verified(server_module, status):
    """Lo schema ammette status null: non è una conferma, né un rifiuto."""
    message, warning = _pay_received(
        server_module, [UNPAID], _received_doc([_rate(610.0, "2026-02-09", None)]), status=status)
    assert message.startswith("Richiesta inviata")
    assert "non riporta lo stato" in warning and "senza conto" not in warning


def test_set_payment_does_not_match_a_different_number_of_installments(server_module):
    message, warning = _pay_received(server_module, [UNPAID], _received_doc([PAID, UNPAID]))
    assert message.startswith("Richiesta inviata")
    assert "Inviate 1 rate" in warning and "2" in warning
```

- [ ] **Step 2: correggere il test che simulava una rata non salvata**

`test_set_payment_does_not_warn_on_a_normal_response` rimanda dalla PUT il documento ancora da pagare. La risposta di `modify_issued_document` diventa `_issued_doc([_rate(1220.0, "2026-02-09", "paid", paid_date="2026-02-05")])`.

- [ ] **Step 3: vederli fallire**

Run: `uv run --frozen --with pytest pytest -q tests/test_tools_payments.py -k set_payment`
Expected: 8 falliti, tutti tra quelli nuovi. Passano già la ripetizione su una rata pagata e l'annullamento riuscito.

- [ ] **Step 4: implementare il confronto**

Dopo la costruzione di `view`, accanto agli altri avvisi, `saved` è la lista degli indici di `targets` con `view[i]["status"] == status`, oppure `None` se non si può sapere:

| Caso | `saved` | `warning` |
| --- | --- | --- |
| `stored is None` | `None` | quello di oggi, con "le rate e i totali qui sotto vengono dalle rate inviate, non da quelle rilette" |
| `len(stored) != len(payments)` | `None` | "Inviate {n} rate, il documento ne riporta {m}: non si può dire quali siano state salvate come richiesto. Verificale dal pannello FattureInCloud." |
| una rata richiesta torna senza `status` (lo schema lo ammette) | `None` | "La risposta dell'API non riporta lo stato di tutte le rate: quelle senza stato qui sotto figurano not_paid. Verificale dal pannello FattureInCloud." |
| rate mancanti, almeno una inviata pagata e senza conto, né passato né già salvato sulla rata | lista | "Rate non salvate come richiesto (payment_index {i, j}): FattureInCloud non registra un pagamento senza conto. Ripeti la chiamata solo per queste rate, una per payment_index, con paid_date {data inviata} e payment_account (vedi list_payment_accounts)." |
| rate mancanti negli altri casi | lista | "Rate non salvate come richiesto (payment_index {i, j}): verificale dal pannello FattureInCloud." |

`message`:

| `saved` | Testo |
| --- | --- |
| `None` | "Richiesta inviata per il documento #{number}: stato delle rate da verificare." |
| vuota | "Nessuna rata aggiornata sul documento #{number}." |
| tutte | quello di oggi: "{verb} {azione} su {n} rata/e del documento #{number}." |
| alcune | lo stesso, con "{n} di {totale}" al posto di "{n}" |

Nello schema, `payment_account`: "Conto su cui registrare: id numerico o nome (vedi list_payment_accounts). Serve se la rata non ha già un conto: senza, una spesa resta da pagare e una fattura emessa viene rifiutata da FattureInCloud. Ignorato con status not_paid". Nella descrizione del tool, prima di "IMPORTANTE": "Se la risposta riporta un warning, riferirlo all'utente."

- [ ] **Step 5: vederli passare** — stesso comando dello step 3, tutti verdi.

- [ ] **Step 6: commit** — `fix: set_payment non dichiara registrato un pagamento ignorato`

---

### Task 2: spesa creata senza conto

**Files:** Modify `server.py` (`Tool` e ramo `create_received_document`); Test `tests/test_tools_payments.py`

**Interfaces:** Produces: nel ramo, una lista `warnings` creata prima della rilettura della rata e unita con uno spazio in `result["warning"]` alla fine, dopo il controllo dell'allegato. La usa anche il task 3.

- [ ] **Step 1: scrivere il test**

```python
def test_create_received_document_paid_without_an_account_says_it_is_unpaid(server_module):
    payload, create = _create_received(
        server_module, _created_received([_rate(13.12, "2025-12-14")]), paid_date="2025-12-14")
    assert create.call_count == 1 and payload["success"] is True
    assert "set_payment" in payload["warning"] and "payment_account" in payload["warning"]
    assert "Non registrarla di nuovo" in payload["warning"]
    # without it set_payment would register the payment as of today
    assert "paid_date 2025-12-14" in payload["warning"]
    assert "differisce" not in payload["warning"]


def test_create_received_document_without_a_stored_status_does_not_say_it_is_unpaid(server_module):
    payload, _ = _create_received(
        server_module, _created_received([_rate(13.12, "2025-12-14", None)]), paid_date="2025-12-14")
    assert "differisce" in payload["warning"] and "rimasta da pagare" not in payload["warning"]
```

- [ ] **Step 2: vederlo fallire** — `uv run --frozen --with pytest pytest -q tests/test_tools_payments.py -k create_received`. Expected: 1 fallito, "set_payment" non è nell'avviso.

- [ ] **Step 3: implementare**

I tre punti che oggi scrivono `result["warning"]` aggiungono alla lista `warnings`. Se la rata inviata era `paid`, senza conto, e quella salvata è tornata `not_paid` in modo esplicito, si tolgono `status` e `paid_date` da `diff` e si aggiunge: "La spesa è registrata, ma la rata è rimasta da pagare: FattureInCloud non registra un pagamento senza conto. Non registrarla di nuovo: usa set_payment con paid_date {data inviata} e payment_account (vedi list_payment_accounts)." Le altre differenze restano nell'avviso di oggi.

Nello schema, in coda a `paid_date`: "Serve anche payment_account: senza conto FattureInCloud lascia la rata da pagare".

- [ ] **Step 4: vederlo passare**, insieme agli allegati, che condividono l'avviso: `uv run --frozen --with pytest pytest -q tests/test_tools_attachments.py tests/test_tools_payments.py -k "create_received or attach"`

- [ ] **Step 5: commit** — `fix: create_received_document spiega perché la rata resta da pagare`

---

### Task 3: `supplier_country`

**Files:** Modify `server.py`; Test `tests/test_tools_received.py`

**Interfaces:**

- Consumes: la lista `warnings` del task 2; `_text_key(value) -> str`; `cache.cached(resource, ttl)`.
- Produces: `fetch_countries(*, company_id) -> list[dict]`; `resolve_country(value) -> tuple[str | None, str | None]`, cioè `(nome, errore)`; `_corrected_supplier(stored, name, vat_number, country=None)`, che restituisce sempre `(entity, removed, error)`.

- [ ] **Step 1: scrivere i test, in fondo al file**

Import da aggiungere in testa: `CreateReceivedDocumentRequest` da `fattureincloud_python_sdk.models.create_received_document_request` e `DetailedCountry` da `fattureincloud_python_sdk.models.detailed_country`. Il docstring del file nomina anche `supplier_country`.

```python
# --- supplier_country --------------------------------------------------------

COUNTRIES = [
    {"name": "Italia", "settings_name": "Italy", "iso": "IT", "fiscal_iso": "IT"},
    {"name": "Germania", "settings_name": "Germany", "iso": "DE", "fiscal_iso": "DE"},
    {"name": "Grecia", "settings_name": "Greece", "iso": "GR", "fiscal_iso": "EL"},
    {"name": "Namibia", "settings_name": "Namibia", "iso": "NA", "fiscal_iso": "NA"},
    # inventati: XB è iso di uno e fiscal_iso di un altro, XC è ripetuto in fiscal_iso
    {"name": "Alfa", "iso": "XA", "fiscal_iso": "XB"},
    {"name": "Beta", "iso": "XB", "fiscal_iso": "XC"},
    {"name": "Gamma", "iso": "XD", "fiscal_iso": "XC"},
    {"name": "Senza codici"},
]
GERMAN = {**ACME, "country": "Germania"}


@pytest.fixture
def countries(server_module):
    data = [DetailedCountry(**c) for c in COUNTRIES]
    with patch.object(server_module.info_api, "list_detailed_countries",
                      return_value=MagicMock(data=data)) as api:
        yield api


@pytest.mark.parametrize("value, name", [
    ("germania", "Germania"), ("DE", "Germania"), ("gr", "Grecia"), ("EL", "Grecia"), ("XB", "Beta")])
def test_resolve_country(server_module, countries, value, name):
    assert server_module.resolve_country(value) == (name, None)


@pytest.mark.parametrize("value, words", [
    ("Germany", "non riconosciuto"), ("", "non riconosciuto"), ("-", "non riconosciuto"),
    ("N/A", "non riconosciuto"), ("n.a.", "non riconosciuto"),
    ("XC", "Beta, Gamma")])
def test_resolve_country_refuses(server_module, countries, value, words):
    name, error = server_module.resolve_country(value)
    assert name is None and words in error


def test_countries_are_read_once(server_module, countries):
    server_module.resolve_country("DE")
    server_module.resolve_country("GR")
    countries.assert_called_once_with()  # the SDK method takes no company_id


def _create(server, stored, **arguments):
    created = MagicMock(data=_doc(entity=stored, payments_list=[
        {"amount": 100.0, "due_date": "2026-01-10", "status": "not_paid"}]))
    with patch.object(server.received_api, "create_received_document", return_value=created) as post:
        out = asyncio.run(server.call_tool("create_received_document", {
            "supplier_name": "Acme SRL", "amount_net": 100.0, "date": "2026-01-10", **arguments}))
    return json.loads(out[0].text), post


def test_create_sends_the_country_by_name(server_module, countries):
    result, post = _create(server_module, GERMAN, supplier_country="de")
    sent = post.call_args.kwargs["create_received_document_request"]
    assert sent["data"]["entity"] == {"name": "Acme SRL", "country": "Germania"}
    assert CreateReceivedDocumentRequest.from_dict(sent).to_dict()["data"]["entity"]["country"] == "Germania"
    assert result["supplier_country"] == "Germania" and "warning" not in result


def test_create_without_a_country_reports_the_stored_one(server_module, countries):
    result, post = _create(server_module, {**ACME, "country": "Italia"})
    assert "country" not in post.call_args.kwargs["create_received_document_request"]["data"]["entity"]
    assert result["supplier_country"] == "Italia" and "warning" not in result
    countries.assert_not_called()


def test_create_reports_a_country_not_saved(server_module, countries):
    result, _ = _create(server_module, {**ACME, "country": "Italia"}, supplier_country="DE")
    assert "Germania" in result["warning"] and "Italia" in result["warning"]


def test_create_without_the_supplier_in_the_response(server_module, countries):
    result, _ = _create(server_module, None, supplier_country="DE")
    assert "non riporta" in result["warning"] and "None" not in result["warning"]


@pytest.mark.parametrize("value", ["Germany", "", "XC"])
def test_an_unusable_country_writes_nothing(server_module, countries, value):
    result, post = _create(server_module, ACME, supplier_country=value)
    assert result["success"] is False and "supplier_country" in result["error"]
    post.assert_not_called()
    result, api = _update(server_module, _doc(), supplier_country=value)
    assert result["success"] is False and "supplier_country" in result["error"]
    api.put.assert_not_called()


def test_an_unreadable_country_list_writes_nothing(server_module, countries):
    countries.side_effect = ApiException(status=503, reason="Service Unavailable")
    result, post = _create(server_module, ACME, supplier_country="DE")
    assert result["success"] is False and "503" in result["error"]
    post.assert_not_called()
    result, api = _update(server_module, _doc(), supplier_country="DE")
    assert result["success"] is False and "503" in result["error"]
    api.put.assert_not_called()


def test_update_corrects_the_country_alone(server_module, countries):
    before = _doc(entity={**ACME, "country": "Italia", "country_iso": "IT"})
    result, api = _update(server_module, before, _doc(entity={**GERMAN, "country_iso": "DE"}),
                          supplier_country="DE")
    rest = {k: v for k, v in before.to_dict()["entity"].items() if k != "country_iso"}
    assert _sent(api)["entity"] == {**rest, "country": "Germania"}
    assert result["changes"] == {"supplier_country": {"old": "Italia", "new": "Germania"}}
    assert "removed_supplier_fields" not in result and "warning" not in result


def test_update_with_the_stored_country_writes_nothing(server_module, countries):
    result, api = _update(server_module, _doc(entity=GERMAN), supplier_country="DE")
    assert result["success"] is True and result["changes"] == {}
    api.put.assert_not_called()


def test_update_reports_a_country_not_saved(server_module, countries):
    before = _doc(entity={**ACME, "country": "Italia"})
    result, _ = _update(server_module, before, before, supplier_country="DE")
    assert "Non salvati come richiesto: supplier_country." in result["warning"]
    assert "senza che fosse richiesto" not in result["warning"]


def test_update_reports_a_code_left_from_the_old_country(server_module, countries):
    before = _doc(entity={**ACME, "country": "Italia", "country_iso": "IT"})
    result, _ = _update(server_module, before, _doc(entity={**GERMAN, "country_iso": "IT"}),
                        supplier_country="DE")
    assert "entity.country_iso" in result["warning"]


@pytest.mark.parametrize("old_country, old_code", [("Italia", "IT"), ("Germania", "DE")])
def test_a_new_supplier_with_its_country(server_module, countries, old_country, old_code):
    """Anche se è lo stesso paese del vecchio fornitore, non è un dato rimasto."""
    before = _doc(entity={**ACME, "country": old_country, "country_iso": old_code})
    after = _doc(entity={**NEW, "country": "Germania", "country_iso": "DE"})
    result, api = _update(server_module, before, after, **SUPPLIER, supplier_country="DE")
    assert _sent(api)["entity"] == {**UNLINKED, "country": "Germania"}
    assert "country" not in result["removed_supplier_fields"] and "warning" not in result


@pytest.mark.parametrize("new_code, reported", [("IT", False), ("XX", True)])
def test_without_a_requested_country_only_a_changed_code_is_reported(server_module, new_code, reported):
    before = _doc(entity={**ACME, "country": "Italia", "country_iso": "IT"})
    after = _doc(entity={**NEW, "country": "Italia", "country_iso": new_code})
    result, _ = _update(server_module, before, after, **SUPPLIER)
    assert ("country_iso" in result["warning"]) is reported
```

- [ ] **Step 2: vederli fallire** — `uv run --frozen --with pytest pytest -q tests/test_tools_received.py`. Expected: 27 falliti, tutti nuovi. Passano i 103 di prima e il caso `XX`, che fissa un avviso di oggi.

- [ ] **Step 3: elenco e ricerca**

`fetch_countries` legge `info_api.list_detailed_countries()`, decorata con `@cache.cached("countries", ttl=timedelta(hours=24))`, e restituisce ogni paese con `to_dict()`, perché la cache lo salva in JSON. Non ripiega su `[]`: un errore deve arrivare al chiamante. `resolve_country` confronta il nome con `_text_key` e i codici senza maiuscole e spazi ai bordi, nell'ordine `name`, `iso`, `fiscal_iso` e si ferma al primo campo che corrisponde. Una chiave vuota non corrisponde mai: nell'elenco ci sono paesi senza codice.

| Caso | Errore |
| --- | --- |
| elenco vuoto | "L'elenco dei paesi (/info/detailed_countries) è vuoto: supplier_country non si può verificare." |
| più nomi nello stesso campo | "supplier_country '{value}' indica più paesi: passa il nome, uno tra {nomi in ordine alfabetico}." |
| nessuno | "supplier_country '{value}' non riconosciuto: passa il nome italiano del paese, per esempio Germania, o il suo codice ISO, per esempio DE." |

- [ ] **Step 4: creazione**

Se `supplier_country` non è `None` si risolve prima del corpo e del caricamento dell'allegato, e il nome va in `entity["country"]`. La risposta riporta `supplier_country` dall'`entity` salvata. Se è stato chiesto e non coincide, avviso: "Paese del fornitore richiesto {chiesto}, salvato {salvato}: verificalo dal pannello FattureInCloud." Se la risposta non riporta il paese, al posto di "salvato {salvato}" dice "la risposta non riporta quello salvato".

- [ ] **Step 5: modifica**

- `_CORRECTABLE_FIELDS` e `_correctable_values` hanno anche `supplier_country`, letto da `entity["country"]`. Il valore si risolve subito dopo i controlli sul testo, prima di leggere il documento, e in `wanted` va il nome risolto ("Germania"), non quello passato ("DE").
- `_corrected_supplier`: il paese non entra nella scelta tra stesso fornitore e fornitore nuovo. Si aggiunge ai dati inviati dopo quella scelta, quindi non risulta tra i `removed`. Se il fornitore resta lo stesso e il paese cambia, `country_iso` si toglie dall'`entity`.
- `_received_update_warnings`: se `supplier_country` è in `wanted`, `explained` contiene `country`, già controllato tra i valori richiesti. Il codice `country_iso` lo ricava FattureInCloud: si segnala quando il paese è cambiato e il codice è rimasto quello di prima, non quando sono rimasti uguali tutti e due. Quest'ultima regola vale per ogni chiamata, anche senza `supplier_country`. Un codice cambiato senza che il paese fosse richiesto si segnala come oggi. Il confronto usa solo le due letture del documento, non l'elenco dei paesi, che dopo la scrittura potrebbe non essere leggibile.
- L'avviso sul paese non richiesto finisce con "se è sbagliato, ripeti la chiamata con supplier_country."

- [ ] **Step 6: schemi**

`supplier_country`, `{"type": "string", "minLength": 1}`, facoltativo in entrambi. Descrizione: "Paese del fornitore: nome italiano (Germania) o codice ISO (DE)", poi in creazione "Passarlo per i fornitori esteri: senza, FattureInCloud mette Italia". `update_received_document` "Corregge numero fattura, nome, partita IVA e paese del fornitore", e dove parla del fornitore nuovo dice di passare anche `supplier_country` se è estero.

- [ ] **Step 7: vederli passare** — stesso comando dello step 2, 131 verdi.

- [ ] **Step 8: commit** — `feat: supplier_country su create_received_document e update_received_document`

---

### Task 4: documenti, versione e PR

- [ ] **Step 1: README**
  - Pagamenti: al posto di "Without an account the payment is registered but does not land in FattureInCloud's cash flow." va "It is needed unless the installment already has an account: without one FattureInCloud refuses the payment on an issued document, and on a received one it accepts the request and leaves the installment unpaid. `set_payment` compares what was stored with what was asked, and a `warning` names the installments that did not change."
  - "Received documents with no schedule": la rata nasce pagata con `paid_date` **e** `payment_account`; senza conto la spesa si registra da pagare, con un `warning`.
  - "How the write works": senza rate nella risposta `message` dice che la richiesta è stata inviata, e l'avviso riguarda anche i totali.
  - "Correcting a received document": `supplier_country?` nella firma e nel testo; la frase "The tool has no country argument" diventa la regola nuova (nome italiano, poi `iso`, poi `fiscal_iso`, dall'elenco di FattureInCloud).
  - Tabella dei tool: `supplier_country` nelle due righe. Il numero dei tool non cambia.
- [ ] **Step 2: `manifest.json`** — descrizioni di `create_received_document` (conto necessario per la rata pagata, `supplier_country`), `update_received_document` (`supplier_country`) e `set_payment` (`payment_account` necessario se la rata non ne ha già uno).
- [ ] **Step 3: `.claude/rules/fic-api.md`**, due punti con la data 2026-12-27: una rata `paid` senza `payment_account` è rifiutata con 422 sugli emessi e ignorata con 200 sui ricevuti; `entity.country` vuole il nome italiano (`resolve_country`), un nome inglese dà 422 e tra `country` e `country_iso` vince il primo.
- [ ] **Step 4: `docs/superpowers/specs/2026-12-23-autofatture-td17-design.md`** — la spesa saldata con un credito si registra con `paid_date` e un conto dedicato, creato nel pannello: senza conto resta da pagare. La prova dal vivo prevista su questo punto risulta fatta, con questo esito.
- [ ] **Step 5: versione** — `./scripts/bump.sh minor`, poi la sezione in `CHANGELOG.md`: `- NEW:` per `supplier_country`, `- FIX:` per `set_payment` e per l'avviso di `create_received_document`.
- [ ] **Step 6: verifica completa**

```bash
uv run --frozen --with pytest pytest -q tests/
./scripts/build.sh && VALIDATE_STRICT=1 ./scripts/validate.sh
python3 scripts/release_tools.py check-pr --title "feat: paese del fornitore e avvisi sui pagamenti senza conto" --base-ref origin/main-ctmobi
```

Expected: suite verde, `validate.sh` termina con `OK` senza controlli saltati, `version check OK`.

- [ ] **Step 7: commit, push e PR** verso `main-ctmobi`, con lo stesso titolo. Dopo la Release, ricordare all'utente di caricare il nuovo `.mcpb` nell'elenco dell'organizzazione.
