"""Mock-only tests for update_received_document and supplier_country. No real FIC API calls."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import ApiException
from fattureincloud_python_sdk.models.create_received_document_request import CreateReceivedDocumentRequest
from fattureincloud_python_sdk.models.detailed_country import DetailedCountry
from fattureincloud_python_sdk.models.modify_received_document_request import ModifyReceivedDocumentRequest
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
UNLINKED = {**NEW, "id": 0}  # FIC tiene l'id salvato se il PUT non lo porta: 0 lo toglie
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


@pytest.mark.parametrize("a, b, same", [
    ({"name": "Acme SRL"}, {"name": "ACME S.r.l.", "vat_number": "IT1"}, True),
    ({"name": "Acme", "vat_number": "IT1"}, {"name": "Acme Italia", "vat_number": "1"}, True),
    ({"name": "Acme", "vat_number": "IT1"}, {"name": "Beta", "vat_number": "IT2"}, False),
    ({"vat_number": "IT1"}, {"name": "-"}, False),
])
def test_same_supplier(server_module, a, b, same):
    assert server_module._same_supplier(a, b) is same


@pytest.mark.parametrize("stored, name, vat, expected", [
    # partita IVA sul documento
    (ACME, None, None, ACME),
    (ACME, "Beta Ltd", "00000000001", {**ACME, "name": "Beta Ltd", "vat_number": "00000000001"}),
    (ACME, "ACME S.r.l.", "IT00000000002", {**ACME, "name": "ACME S.r.l.", "vat_number": "IT00000000002"}),
    (ACME, "Beta Ltd", "IE0000002X", UNLINKED),
    ({k: v for k, v in ACME.items() if k != "id"}, "Beta Ltd", "IE0000002X", NEW),
    (ACME, None, "IT00000000002", "supplier_name"),
    (ACME, "Acme S.r.l.", None, {**ACME, "name": "Acme S.r.l."}),
    (ACME, "Beta Ltd", None, "supplier_vat_number"),
    # nome senza partita IVA, anche con un segnaposto al suo posto
    (NO_VAT, "Acme S.r.l.", None, {**NO_VAT, "name": "Acme S.r.l."}),
    (NO_VAT, None, "IT00000000001", {**NO_VAT, "vat_number": "IT00000000001"}),
    (NO_VAT, "Beta Ltd", None, {"name": "Beta Ltd", "id": 0}),
    (NO_VAT, "Beta Ltd", "IE0000002X", UNLINKED),
    ({**NO_VAT, "vat_number": "-"}, "Beta Ltd", None, {"name": "Beta Ltd", "id": 0}),
    # partita IVA senza nome
    (NO_NAME, "Beta Ltd", None, "supplier_vat_number"),
    (NO_NAME, "Beta Ltd", "IE0000002X", UNLINKED),
    (NO_NAME, "Acme", "IT1", {**NO_NAME, "name": "Acme"}),
    (NO_NAME, None, "IT2", "supplier_name"),
    # nessun fornitore
    (None, "Beta Ltd", None, {"name": "Beta Ltd"}),
    (None, "Beta Ltd", "IE0000002X", NEW),
    (None, None, None, "supplier_name"),
    ({}, None, "IE0000002X", "supplier_name"),
])
def test_corrected_supplier(server_module, stored, name, vat, expected):
    entity, _, error = server_module._corrected_supplier(stored, name, vat)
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


def _update(server, before, after=None, twins=(), put_error=None, **arguments):
    # `before` e `after` sono le due letture, `twins` l'esito della ricerca dei doppioni.
    # Una lettura o una ricerca che fallisce si passa come eccezione.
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


def test_changes_report_what_was_stored_not_what_was_sent(server_module):
    result, _ = _update(server_module, _doc(), _doc(invoice_number="FT-1/2026"), **NUMBER)
    assert result["changes"] == {"invoice_number": {"old": "OLD-1", "new": "FT-1/2026"}}


def test_new_supplier_does_not_inherit_the_old_one(server_module):
    result, api = _update(server_module, _doc(), _doc(entity=NEW), **SUPPLIER)
    assert _sent(api)["entity"] == UNLINKED
    # l'SDK toglie i None: lo zero deve arrivare fino al corpo della richiesta
    body = api.put.call_args.kwargs["modify_received_document_request"]
    assert ModifyReceivedDocumentRequest.from_dict(body).to_dict()["data"]["entity"]["id"] == 0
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


@pytest.mark.parametrize("arguments, after, words", [
    (NUMBER, {}, "invoice_number"),
    ({"supplier_name": "Acme S.r.l."}, {"entity": {**ACME, "name": "ACME S.R.L."}}, "supplier_name"),
    (SUPPLIER, {"entity": {**ACME, **NEW}}, "address_city, id, tax_code"),  # fornitori fusi
    # dati che nessuno ha inviato, per esempio un collegamento all'anagrafica
    (SUPPLIER, {"entity": {**NEW, "id": 55, "address_city": "Dublino"}}, "entity.address_city, entity.id"),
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
    (SUPPLIER | {"supplier_vat_number": "ie 0000002x"}, {"entity": NEW}),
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


@pytest.mark.parametrize("after", [
    _doc(entity={**ACME, "vat_number": "IT00000000002"}), ApiException(status=500)])
def test_kept_supplier_data_is_reported_when_only_the_vat_number_changes(server_module, after):
    result, api = _update(server_module, _doc(), after, supplier_name="Acme S.r.l.",
                          supplier_vat_number="IT00000000002")
    assert _sent(api)["entity"]["tax_code"] == ACME["tax_code"]
    assert "id, tax_code" in result["warning"] and "stessa azienda" in result["warning"]


@pytest.mark.parametrize("stored, vat", [
    (NO_VAT, "IT00000000001"),             # mancava: non ne contraddice un'altra
    (ACME, "00000000001"),                 # la stessa, senza prefisso
    ({"name": "Acme SRL", "vat_number": "IT1"}, "IT2"),  # niente da conservare
])
def test_kept_supplier_data_is_not_reported_when_nothing_contradicts_it(server_module, stored, vat):
    after = _doc(entity={**stored, "vat_number": vat})
    result, _ = _update(server_module, _doc(entity=stored), after,
                        supplier_name="Acme SRL", supplier_vat_number=vat)
    assert result["success"] is True and "warning" not in result


@pytest.mark.parametrize("old_country", ["Irlanda", "Italia", None])
def test_a_country_nobody_sent_is_reported_on_its_own(server_module, old_country):
    """Se il PUT non porta il paese, FIC mette "Italia": non è un dato del vecchio fornitore."""
    before = _doc(entity={**ACME, "country": old_country})
    result, _ = _update(server_module, before, _doc(entity={**NEW, "country": "Italia"}), **SUPPLIER)
    assert "paese" in result["warning"] and "Italia" in result["warning"]
    assert "rimasti" not in result["warning"] and "senza che fosse richiesto" not in result["warning"]


def test_a_country_that_was_sent_and_changed_is_a_difference(server_module):
    after = _doc(**NUMBER, entity={**ACME, "country": "Italia"})
    result, _ = _update(server_module, _doc(entity={**ACME, "country": "Irlanda"}), after, **NUMBER)
    assert "entity.country" in result["warning"]


def test_a_twin_is_reported_even_when_only_the_supplier_changes(server_module):
    itself, twin = _doc(entity=NEW), _doc(id=50, date="2026-01-09", entity=NEW)
    result, api = _update(server_module, _doc(), itself, twins=[itself, twin], **SUPPLIER)
    assert "ID 50 del 2026-01-09" in result["warning"]
    assert "99" not in result["warning"]
    kwargs = api.search.call_args.kwargs
    assert kwargs["q"] == "invoice_number = 'OLD-1'" and kwargs["type"] == "expense"


def test_twins_are_searched_with_what_was_stored(server_module):
    stored = {"invoice_number": "FT-1/2026", "entity": {"name": "Beta Limited", "vat_number": "IE9"}}
    result, api = _update(server_module, _doc(), _doc(**stored), twins=[_doc(id=50, **stored)],
                          **NUMBER, **SUPPLIER)
    assert api.search.call_args.kwargs["q"] == "invoice_number = 'FT-1/2026'"
    assert "ID 50" in result["warning"]


def test_twins_are_searched_when_the_read_back_has_no_type(server_module):
    # senza `type` l'SDK dice "expense", anche per una nota di credito
    _, api = _update(server_module, _doc(type="passive_credit_note"), _doc(**NUMBER, type=None), **NUMBER)
    assert api.search.call_args.kwargs["type"] == "passive_credit_note"


def test_the_same_number_from_another_supplier_is_not_a_twin(server_module):
    itself, other = _doc(entity=NEW), _doc(id=50, entity={"name": "Gamma"})
    result, _ = _update(server_module, _doc(), itself, twins=[itself, other], **SUPPLIER)
    assert result["success"] is True and "warning" not in result


def test_a_result_with_another_number_is_not_a_twin(server_module):
    # il filtro di FattureInCloud non è documentato fino a questo punto
    other = _doc(id=50, invoice_number="ZZ-9")
    result, _ = _update(server_module, _doc(), _doc(**NUMBER), twins=[other], **NUMBER)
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
    ([], ["doppioni"]), ([_doc(id=50, **NUMBER)], ["doppioni", "ID 50"]),
])
def test_a_truncated_search_is_a_warning(server_module, found, words):
    with patch.object(server_module, "_all_pages", return_value=(found, True)):
        result, _ = _update(server_module, _doc(), _doc(**NUMBER), **NUMBER)
    assert result["success"] is True and all(w in result["warning"] for w in words)


def test_twins_are_searched_even_when_the_read_back_fails(server_module):
    result, api = _update(server_module, _doc(), ApiException(status=500),
                          twins=[_doc(id=50, **NUMBER)], **NUMBER)
    assert api.search.call_args.kwargs["q"] == "invoice_number = 'FT-1'"
    assert result["success"] is True and "ID 50" in result["warning"]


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
