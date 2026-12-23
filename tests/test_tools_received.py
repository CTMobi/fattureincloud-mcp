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
