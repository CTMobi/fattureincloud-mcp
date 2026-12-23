"""Sample documents, XML and SDK responses shared by the e-invoice tests."""

import asyncio

from unittest.mock import MagicMock
from fattureincloud_python_sdk.exceptions import ApiException, UnprocessableEntityException
from fattureincloud_python_sdk.models.issued_document import IssuedDocument
from fattureincloud_python_sdk.models.verify_e_invoice_xml_error_response import (
    VerifyEInvoiceXmlErrorResponse)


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


def _xml(td="TD17", refs=(("INV-1", "2026-03-05"),), taxable="100.00", country="IE", tax=None):
    """XML di FIC; senza `tax` l'imposta è il 22% dell'imponibile."""
    tax = f"{float(taxable) * 0.22:.2f}" if tax is None else tax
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
            f"</ImponibileImporto><Imposta>{tax}</Imposta></DatiRiepilogo></DatiBeniServizi></FatturaElettronicaBody>"
            "</p:FatturaElettronica>")


VERIFIED = MagicMock(data=MagicMock(success=True))
INVALID = UnprocessableEntityException(status=422, data=VerifyEInvoiceXmlErrorResponse.from_dict(
    {"error": {"validation_result": {"xml_errors": ["CAP mancante"]}}}))
FORBIDDEN = ApiException(status=403, reason="Forbidden",
                         body='{"error": {"message": "permesso mancante"}}')


def _outcome(value):
    """Argomenti di un mock che restituisce `value`, o lo solleva se è un'eccezione."""
    return {"side_effect": value} if isinstance(value, Exception) else {"return_value": value}
