"""Mock-only tests for TD17 self-invoices and for the e-invoice checks they rely on.

Covers:
- send_to_sdi verifying the XML first, for every document, and resending a discarded one
- get_invoice_status reporting every SDI status and the reason of a refusal
- self-invoices kept out of receivables and payables, and never rewritten
- create_self_invoice: supplier, duplicates, numeration, body sent, checks on the draft

No real FIC API calls. All SDK methods are mocked. Safe to run in CI.
"""

import asyncio
import importlib
import json
import sys
from datetime import datetime

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import (
    ApiException, NotFoundException, ServiceException, UnprocessableEntityException)
from fattureincloud_python_sdk.models.create_issued_document_request import (
    CreateIssuedDocumentRequest)
from fattureincloud_python_sdk.models.get_e_invoice_rejection_reason_response import (
    GetEInvoiceRejectionReasonResponse)
from fattureincloud_python_sdk.models.issued_document import IssuedDocument
from fattureincloud_python_sdk.models.received_document import ReceivedDocument
from fattureincloud_python_sdk.models.verify_e_invoice_xml_error_response import (
    VerifyEInvoiceXmlErrorResponse)


VAT_TYPES = [
    {"id": 0, "value": 22.0, "description": "22%", "is_disabled": False, "default": True},
    {"id": 1, "value": 4.0, "description": "4%", "is_disabled": False, "default": False},
    {"id": 3, "value": 10.0, "description": "10%", "is_disabled": False, "default": False},
    {"id": 6, "value": 0.0, "description": "Non imponibile", "is_disabled": False, "default": False},
    {"id": 9, "value": 22.0, "description": "22% dismessa", "is_disabled": True, "default": False},
]


@pytest.fixture
def server_module(tmp_path, monkeypatch):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("FIC_CACHE_DISABLED", raising=False)
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    monkeypatch.setenv("FIC_SENDER_EMAIL", "test@example.invalid")

    for mod in ("server", "cache"):
        if mod in sys.modules:
            del sys.modules[mod]

    server = importlib.import_module("server")

    rates = MagicMock(data=[_sdk_obj(v) for v in VAT_TYPES])
    with patch.object(server.info_api, "list_vat_types", return_value=rates):
        yield server


def _sdk_obj(payload):
    """A stand-in for an SDK model instance exposing to_dict()."""
    obj = MagicMock()
    obj.to_dict = lambda: payload
    return obj


def _doc_response(doc):
    return MagicMock(data=_sdk_obj(doc))


def _run(coroutine):
    return asyncio.run(coroutine)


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


def _xml(td="TD17", refs=(("INV-1", "2026-03-05"),), taxable="100.00", country="IE"):
    linked = "".join(f"<DatiFattureCollegate><IdDocumento>{n}</IdDocumento><Data>{d}</Data>"
                     "</DatiFattureCollegate>" for n, d in refs)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<p:FatturaElettronica xmlns:p="urn:test"><FatturaElettronicaHeader>'
            f"<CedentePrestatore><DatiAnagrafici><IdFiscaleIVA><IdPaese>{country}</IdPaese>"
            "</IdFiscaleIVA></DatiAnagrafici></CedentePrestatore><CessionarioCommittente>"
            "<DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese></IdFiscaleIVA></DatiAnagrafici>"
            "</CessionarioCommittente></FatturaElettronicaHeader>"
            "<FatturaElettronicaBody><DatiGenerali>"
            f"<DatiGeneraliDocumento><TipoDocumento>{td}</TipoDocumento></DatiGeneraliDocumento>"
            f"{linked}</DatiGenerali><DatiBeniServizi><DatiRiepilogo><ImponibileImporto>{taxable}"
            "</ImponibileImporto></DatiRiepilogo></DatiBeniServizi></FatturaElettronicaBody>"
            "</p:FatturaElettronica>")


VERIFIED = MagicMock(data=MagicMock(success=True))


def _outcome(value):
    """Argomenti di un mock che restituisce `value`, o lo solleva se è un'eccezione."""
    return {"side_effect": value} if isinstance(value, Exception) else {"return_value": value}


def _send(server, doc, verify=VERIFIED, xml=None):
    """Chiama send_to_sdi. verify e xml: valore, oppure eccezione da sollevare."""
    with patch.object(server.issued_api, "get_issued_document", return_value=_doc_response(doc)), \
         patch.object(server.einvoice_api, "verify_e_invoice_xml", **_outcome(verify)), \
         patch.object(server.einvoice_api, "get_e_invoice_xml", **_outcome(xml or _xml())), \
         patch.object(server.einvoice_api, "send_e_invoice") as send:
        out = _run(server.call_tool("send_to_sdi", {"document_id": 42}))
    return json.loads(out[0].text), send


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
    # scarto SDI 00473: il cedente di un'integrazione non può essere italiano
    ({}, _xml(country="IT")),
    ({"ei_raw": None}, _xml(td="TD18", refs=(), country="IT")),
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
    # reverse charge interno: qui il cedente è italiano
    ({"ei_raw": None, "ei_data": None}, _xml(td="TD16", refs=(), country="IT")),
])
def test_send_to_sdi_sends_a_coherent_self_invoice(server_module, doc, xml):
    payload, send = _send(server_module, _self_doc(**doc), xml=xml)
    assert payload["success"] is True
    send.assert_called_once()




SPEC_STATUSES = ["attempt", "missing", "not_sent", "sent", "pending", "processing", "error",
                 "discarded", "not_delivered", "accepted", "rejected", "no_response",
                 "manual_accepted", "manual_rejected"]


def _status(server, status, reason=None):
    with patch.object(server.issued_api, "get_issued_document",
                      return_value=_doc_response(_self_doc(ei_status=status))), \
         patch.object(server.einvoice_api, "get_e_invoice_rejection_reason",
                      **_outcome(reason)) as read:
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




def _call(server, name, arguments, doc):
    """Chiama un tool che legge `doc`. Restituisce la risposta e il mock di entrambe le modifiche."""
    client = MagicMock(data=_sdk_obj({"id": 7, "name": "Example Cloud Ltd"}))
    with patch.object(server.issued_api, "get_issued_document", return_value=_doc_response(doc)), \
         patch.object(server.received_api, "get_received_document", return_value=_doc_response(doc)), \
         patch.object(server.clients_api, "get_client", return_value=client), \
         patch.object(server.issued_api, "modify_issued_document") as modify, \
         patch.object(server.received_api, "modify_received_document", new=modify):
        out = _run(server.call_tool(name, arguments))
    return json.loads(out[0].text), modify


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


def test_list_invoices_reports_the_numeration(server_module):
    listing = MagicMock(data=[_sdk_obj(_self_doc())], last_page=1)
    with patch.object(server_module.issued_api, "list_issued_documents", return_value=listing):
        out = _run(server_module.call_tool(
            "list_invoices", {"year": 2026, "type": "self_supplier_invoice"}))
    document = json.loads(out[0].text)["documents"][0]
    assert document["numeration"] == "Autofattura"
    assert document["payment_status"] is None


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
    bare = _self_doc(ei_raw=None, payments_list=None, entity=None, date="2026-05-01")
    assert _duplicate(server_module, [bare]) is None


def test_latest_numeration(server_module):
    bare = _self_doc(numeration=None, date="2026-05-01")
    assert server_module._latest_numeration([_self_doc(), bare]) == "Autofattura"
    assert server_module._latest_numeration([bare]) is None
    # la più recente è quella con la data più alta, non con l'id più alto
    older = _self_doc(id=99, date="2025-06-01", numeration="Vecchia")
    assert server_module._latest_numeration([older, _self_doc()]) == "Autofattura"
    # la serie predefinita è una serie, non un dato mancante
    assert server_module._latest_numeration([older, _self_doc(numeration="")]) == ""


@pytest.mark.parametrize("doc,found", [
    ({}, True),
    ({"date": "2026-03-05"}, True),                    # stesso giorno della fattura
    ({"date": "2026-03-04"}, False),                   # precede la fattura: non la integra
    ({"entity": {"id": 8, "name": "Altro"}}, False),
])
@pytest.mark.parametrize("ei_raw", [None, _raw(refs=())])
def test_a_self_invoice_without_reference_may_be_the_duplicate(server_module, ei_raw, doc, found):
    assert bool(_duplicate(server_module, [_self_doc(ei_raw=ei_raw, **doc)])) is found


def test_a_certain_duplicate_wins_over_a_possible_one(server_module):
    unreadable = _self_doc(id=1, ei_raw=None)
    assert _duplicate(server_module, [unreadable, _self_doc(id=2)])["id"] == 2


def _resolve(server, supplier_id=None, entity=None, suppliers=(SUPPLIER,), pages=1):
    """Chiama _resolve_supplier su un'anagrafica finta. Restituisce l'esito e il mock dell'elenco."""
    def get_supplier(*, supplier_id, **_):
        found = [s for s in suppliers if s["id"] == supplier_id]
        if not found:
            raise NotFoundException(status=404)
        return _doc_response(found[0])
    listing = MagicMock(data=[_sdk_obj(s) for s in suppliers], last_page=pages)
    with patch.object(server.suppliers_api, "get_supplier", side_effect=get_supplier), \
         patch.object(server.suppliers_api, "list_suppliers", return_value=listing) as listed:
        return server._resolve_supplier(supplier_id, entity or {}), listed


OTHER = {**SUPPLIER, "id": 8, "name": "Altro Fornitore Ltd", "vat_number": "IE1111111X"}


def test_supplier_id_wins(server_module):
    (supplier, error, _), listed = _resolve(
        server_module, 7, {"vat_number": "IE1111111X"}, (SUPPLIER, OTHER))
    assert supplier["id"] == 7 and error is None
    listed.assert_not_called()


@pytest.mark.parametrize("entity", [
    {"id": 7, "name": "Altro Fornitore Ltd"},
    {"vat_number": " ie0000000x ", "name": "Altro Fornitore Ltd"},
    {"vat_number": "", "name": " EXAMPLE cloud ltd"},
])
def test_supplier_by_expense_id_vat_then_name(server_module, entity):
    (supplier, error, _), _ = _resolve(server_module, None, entity, (OTHER, SUPPLIER))
    assert supplier["id"] == 7 and error is None


def test_unknown_supplier_id_is_refused(server_module):
    (supplier, error, _), listed = _resolve(server_module, 99, {"name": "Example Cloud Ltd"})
    assert supplier is None and "99" in error
    listed.assert_not_called()


def test_ambiguous_supplier_lists_candidates(server_module):
    twin = {**OTHER, "vat_number": SUPPLIER["vat_number"]}
    (supplier, error, candidates), _ = _resolve(
        server_module, None, {"vat_number": "IE0000000X", "name": "Example Cloud Ltd"},
        (SUPPLIER, twin))
    assert supplier is None and "supplier_id" in error
    assert [c["id"] for c in candidates] == [7, 8]


def test_missing_supplier_lists_similar_names(server_module):
    many = [{**SUPPLIER, "id": i, "name": f"Example Cloud {i}"} for i in range(20, 35)]
    (supplier, error, candidates), _ = _resolve(
        server_module, None, {"name": "example cloud"}, (OTHER, *many))
    assert supplier is None and "supplier_id" in error
    assert candidates == [{"id": i, "name": f"Example Cloud {i}"} for i in range(20, 30)]
    (_, _, candidates), _ = _resolve(server_module, None, {"name": "Example Cloud Ltd Dublin"})
    assert [c["id"] for c in candidates] == [7]


def test_a_nameless_expense_has_no_candidates(server_module):
    (supplier, error, candidates), _ = _resolve(server_module, None, {})
    assert supplier is None and "supplier_id" in error and candidates == []


def test_truncated_registry_asks_for_the_id(server_module):
    (supplier, error, _), _ = _resolve(
        server_module, None, {"name": "Example Cloud Ltd"}, pages=server_module.MAX_PAGES + 1)
    assert supplier is None and "supplier_id" in error


@pytest.mark.parametrize("supplier_id", [7, None])
def test_incomplete_supplier_names_the_fields(server_module, supplier_id):
    bare = {k: v for k, v in SUPPLIER.items() if k not in ("country", "address_city")}
    (supplier, error, _), _ = _resolve(
        server_module, supplier_id, {"name": "Example Cloud Ltd"}, ({**bare, "address_city": " "},))
    assert supplier is None and "paese" in error and "città" in error
    assert "indirizzo" not in error


def test_entity_of_supplier_copies_only_what_is_there(server_module):
    entity = server_module._entity_of_supplier({**SUPPLIER, "tax_code": "", "notes": "privata"})
    assert entity == {**SUPPLIER, "ei_code": "M5UXCR1"}


def test_self_invoices_since_reads_from_january(server_module):
    listing = MagicMock(data=[_sdk_obj(_self_doc())], last_page=server_module.MAX_PAGES + 1)
    with patch.object(server_module.issued_api, "list_issued_documents",
                      return_value=listing) as listed:
        documents, truncated = server_module._self_invoices_since(2025)
    assert truncated is True and documents[0]["numeration"] == "Autofattura"
    assert listed.call_args.kwargs["type"] == "self_supplier_invoice"
    assert listed.call_args.kwargs["q"] == "date >= '2025-01-01'"
    assert listed.call_args.kwargs["fieldset"] == "detailed"


def _create(server, args=None, expense=None, supplier=SUPPLIER, existing=None, pages=1,
            verify=VERIFIED, xml=None):
    """Chiama create_self_invoice su una spesa. Restituisce la risposta e il mock della creazione."""
    source = ReceivedDocument.from_dict({k: v for k, v in {
        "id": 5, "type": "expense", "invoice_number": "INV-1", "date": "2026-03-05",
        "amount_net": 100.0, "amount_vat": 0, "currency": {"id": "EUR"},
        "entity": {"name": "Example Cloud Ltd"}, **(expense or {})}.items() if v is not None}).to_dict()
    if existing is None:
        existing = [_self_doc(ei_raw=_raw(refs=(("OLD-1", "2026-02-05"),)))]

    def create_document(*, company_id, create_issued_document_request):
        sent = CreateIssuedDocumentRequest.from_dict(create_issued_document_request).data.to_dict()
        return _doc_response({**sent, "id": 42, "number": 4})

    # il cliente 7 è un'altra azienda: il suo codice destinatario non deve finire nel TD17
    client = _doc_response({"id": 7, "name": "Cliente", "ei_code": "ABCDEFG"})
    suppliers = MagicMock(data=[_sdk_obj(supplier)], last_page=1)
    listing = MagicMock(data=[_sdk_obj(d) for d in existing], last_page=pages)
    with patch.object(server.received_api, "get_received_document", return_value=_doc_response(source)), \
         patch.object(server.clients_api, "get_client", return_value=client), \
         patch.object(server.suppliers_api, "get_supplier", return_value=_doc_response(supplier)), \
         patch.object(server.suppliers_api, "list_suppliers", return_value=suppliers), \
         patch.object(server.issued_api, "list_issued_documents", return_value=listing) as listed, \
         patch.object(server.einvoice_api, "verify_e_invoice_xml", **_outcome(verify)), \
         patch.object(server.einvoice_api, "get_e_invoice_xml", **_outcome(xml or _xml())), \
         patch.object(server.einvoice_api, "send_e_invoice") as send, \
         patch.object(server.issued_api, "create_issued_document",
                      side_effect=create_document) as create:
        out = _run(server.call_tool("create_self_invoice", {
            "received_document_id": 5, "date": "2026-03-20", **(args or {})}))
    send.assert_not_called()
    create.listed = listed
    return json.loads(out[0].text), create


def _sent_body(create):
    return create.call_args.kwargs["create_issued_document_request"]["data"]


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
    body = _sent_body(create)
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
    body = _sent_body(create)
    assert body["items_list"][0]["vat"] == {"id": vat_id}
    assert body["payments_list"][0]["amount"] == payload["total"] == sign * total
    assert str(payload["amount_vat"]) != "-0.0"


@pytest.mark.parametrize("doc_type,net,sign", [
    ("expense", 100.0, 1), ("expense", -100.0, -1), ("passive_credit_note", 100.0, -1)])
def test_amount_net_replaces_the_expense_net(server_module, doc_type, net, sign):
    payload, create = _create(server_module, {"amount_net": 150.004},
                              {"type": doc_type, "amount_net": net},
                              xml=_xml(taxable=f"{sign * 150:.2f}"))
    body = _sent_body(create)
    assert body["items_list"][0]["net_price"] == sign * 150.0
    assert "100" in payload["nota_importo"] and "150" in payload["nota_importo"]
    assert "warning" not in payload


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


def _used(vat_id, **over):
    """Un'autofattura di un'altra fattura, con una riga a questa aliquota."""
    return _self_doc(ei_raw=_raw(refs=(("OLD-1", "2026-02-05"),)), items_list=[
        {"name": "Servizio", "qty": 1, "net_price": 100.0, "vat": {"id": vat_id}}], **over)


# nessun 22% predefinito: 50 e 51 sono attivi, 52 è disattivato, 6 è uno 0%
AMBIGUOUS_22 = [(50, 22.0, False), (51, 22.0, False), (52, 22.0, True), (6, 0.0, False)]


@pytest.mark.parametrize("args,existing,vat_id", [
    ({}, [_used(51)], 51),
    ({}, [_used(50, id=1, date="2026-04-01"), _used(51, id=2)], 50),   # la più recente per data
    ({}, [_used(6, id=1, date="2026-04-01"), _used(51, id=2)], 51),    # lo 0% non è il default
    ({}, [_used(52, id=1, date="2026-04-01"), _used(51, id=2)], 51),   # disattivata
    ({"vat_id": 50}, [_used(51)], 50),
    ({}, [_used(6)], None),
    ({"vat_rate": 22}, [_used(51)], None),                             # chiesta così: resta ambigua
])
def test_an_ambiguous_default_rate_follows_the_latest_self_invoice(
        server_module, args, existing, vat_id):
    rates = MagicMock(data=[_sdk_obj({"id": i, "value": value, "description": f"Aliquota {i}",
                                      "is_disabled": disabled, "default": False})
                            for i, value, disabled in AMBIGUOUS_22])
    with patch.object(server_module.info_api, "list_vat_types", return_value=rates):
        payload, create = _create(server_module, args, existing=existing)
    if vat_id is None:
        assert payload["success"] is False and "vat_id" in payload["error"]
        create.assert_not_called()
    else:
        assert _sent_body(create)["items_list"][0]["vat"] == {"id": vat_id}
        assert (payload["vat_id"], payload["amount_vat"]) == (vat_id, 22.0)


def test_the_default_rate_of_the_account_wins_over_the_latest(server_module):
    rates = MagicMock(data=[_sdk_obj({"id": i, "value": 22.0, "description": f"Aliquota {i}",
                                      "is_disabled": False, "default": i == 50}) for i in (50, 51)])
    with patch.object(server_module.info_api, "list_vat_types", return_value=rates):
        payload, _ = _create(server_module, existing=[_used(51)])
    assert payload["vat_id"] == 50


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
    ({"xml": _xml(country="IT")}, True),
    ({"xml": _xml(refs=(("INV-1", "2026-03-06"),))}, True),   # numero giusto, data sbagliata
    ({"xml": ApiException(status=0, reason="Unsupported content type: application/xml")}, True),
])
def test_a_wrong_draft_is_reported_not_hidden(server_module, kwargs, valid):
    payload, _ = _create(server_module, **kwargs)
    assert payload["success"] is True and payload["id"] == 42
    assert payload["xml_valid"] is valid and payload["warning"]


def test_a_credit_with_a_positive_xml_is_flagged(server_module):
    payload, _ = _create(server_module, expense={"type": "passive_credit_note"}, xml=_xml())
    assert "imponibile" in payload["warning"]


def test_a_given_numeration_needs_no_previous_self_invoice(server_module):
    payload, create = _create(server_module, {"numeration": "TD"}, existing=[])
    assert payload["success"] is True and _sent_body(create)["numeration"] == "TD"


def test_duplicates_are_read_from_the_year_before_the_invoice(server_module):
    _, create = _create(server_module)
    assert create.listed.call_args.kwargs["type"] == "self_supplier_invoice"
    assert "2025-01-01" in create.listed.call_args.kwargs["q"]


def test_the_invoice_date_alone_replaces_the_expense_date(server_module):
    payload, _ = _create(server_module, {"original_invoice_date": "2026-03-01"},
                         xml=_xml(refs=(("INV-1", "2026-03-01"),)))
    assert payload["original_invoice"] == {"number": "INV-1", "date": "2026-03-01"}
    assert "warning" not in payload


def test_a_given_number_wins_over_the_expense(server_module):
    payload, create = _create(
        server_module, {"original_invoice_number": " INV-9 ", "original_invoice_date": "2026-03-01"},
        xml=_xml(refs=(("INV-9", "2026-03-01"),)))
    linked = _sent_body(create)["ei_raw"]["FatturaElettronicaBody"]["DatiGenerali"]
    assert linked["DatiFattureCollegate"] == [{"IdDocumento": "INV-9", "Data": "2026-03-01"}]
    assert "warning" not in payload


def test_an_unusable_supplier_is_refused_with_the_candidates(server_module):
    payload, create = _create(server_module, expense={"entity": {"name": "Example Cloud"}})
    assert payload["success"] is False
    assert payload["candidati"] == [{"id": 7, "name": "Example Cloud Ltd"}]
    create.assert_not_called()


def test_a_failed_check_does_not_suggest_a_new_draft(server_module):
    payload, _ = _create(server_module, verify=TimeoutError("lento"))
    assert "non ricrearla" in payload["warning"]
    payload, _ = _create(server_module, verify=INVALID)
    assert "non inviare" in payload["warning"].lower() and "delete_invoice" in payload["warning"]
    assert payload["xml_errors"] == ["CAP mancante"]


@pytest.mark.parametrize("country", [
    {"country": " italia "}, {"country": "Italy", "country_iso": "IT"}])
def test_an_italian_supplier_is_refused(server_module, country):
    payload, create = _create(server_module, supplier={**SUPPLIER, **country})
    assert payload["success"] is False and "italiano" in payload["error"]
    create.assert_not_called()


def test_the_checks_do_not_wait_forever(server_module):
    """Senza un limite l'SDK aspetta all'infinito, e l'id della bozza non arriva mai."""
    with patch.object(server_module.einvoice_api, "verify_e_invoice_xml",
                      return_value=VERIFIED) as verify, \
         patch.object(server_module.einvoice_api, "get_e_invoice_xml", return_value=_xml()) as read:
        server_module._verify_e_invoice(42)
        server_module._read_e_invoice_xml(42)
    assert 0 < verify.call_args.kwargs["_request_timeout"] <= 15
    assert 0 < read.call_args.kwargs["_request_timeout"] <= 15


def test_an_empty_numeration_is_the_default_series(server_module):
    payload, create = _create(server_module, {"numeration": ""})
    assert payload["success"] is True and _sent_body(create)["numeration"] == ""


def test_a_missing_numeration_says_how_to_ask_for_the_default_series(server_module):
    payload, _ = _create(server_module, existing=[])
    assert "vuota" in payload["error"]


def test_a_possible_duplicate_says_why(server_module):
    payload, create = _create(server_module, existing=[_self_doc(id=9, ei_raw=None)])
    assert payload["success"] is False and payload["autofattura_esistente"]["id"] == 9
    assert "riferimento" in payload["error"] and "Esiste già" not in payload["error"]
    create.assert_not_called()


FORBIDDEN = ApiException(status=403, reason="Forbidden",
                         body='{"error": {"message": "permesso mancante"}}')


def test_a_refused_check_carries_the_message_of_fic(server_module):
    payload, _ = _send(server_module, _self_doc(**INVOICE), verify=FORBIDDEN)
    assert "403" in payload["error"] and "permesso mancante" in payload["error"]
    payload, _ = _send(server_module, _self_doc(), xml=FORBIDDEN)
    assert "403" in payload["error"] and "permesso mancante" in payload["error"]
    payload, _ = _create(server_module, xml=FORBIDDEN)
    assert "403" in payload["warning"] and "permesso mancante" in payload["warning"]


@pytest.mark.parametrize("status", ["discarded", "rejected"])
def test_a_sent_document_is_corrected_in_the_panel(server_module, status):
    """update_document la rifiuta: chi legge deve sapere dove correggerla."""
    payload, _ = _status(server_module, status)
    assert "pannello" in payload["ei_status_description"]
    payload, _ = _send(server_module, _self_doc(**{**INVOICE, "ei_status": status}), verify=INVALID)
    assert "pannello" in payload["error"]
