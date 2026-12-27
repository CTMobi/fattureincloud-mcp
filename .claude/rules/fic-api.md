---
paths:
  - "server.py"
  - "tests/test_tools_*.py"
  - "tests/test_e2e_*.py"
---

# FattureInCloud API pitfalls

All of these were hit in practice. When behaviour is unclear, check the official OpenAPI spec (`fattureincloud/openapi-fattureincloud`); CHANGELOG entries cite its line numbers.

## Writing documents

- A PUT replaces arrays wholesale. Send the **whole** `payments_list` / `items_list` with only the intended entries changed, or the others are lost.
- On received documents a PUT without `items_list` leaves the lines as they are (seen live on 2026-12-23).
- In the same PUT `entity` is replaced, except for two fields: a missing `entity.id` keeps the old registry link (send `0` to remove it, the SDK drops `None`), and a missing `entity.country` becomes `Italia`.
- `entity.country` takes the Italian name (`resolve_country`): an English one is a 422. When `country` and `country_iso` disagree, `country` wins (seen live on 2026-12-27).
- An installment sent as `paid` without `payment_account` is a 422 on issued documents. On received ones FIC answers 200 and stores it unpaid (seen live on 2026-12-27): compare what comes back with what was asked.
- SDK request models default `type` and `show_totals`. Echo the document's own values in every modify body, or a credit note becomes an invoice.
- Rebuild paths must echo lines, `payment_terms.type`, `payment_method` and `ei_data` as stored. Rebuilding from a few fields silently drops data.
  - `update_document` modifies the stored document: when the lines are untouched it echoes them with their `id`, and it leaves the stored amount modifiers out of the PUT.
  - `duplicate_invoice` and `convert_proforma_to_invoice` create a new document: they strip line `id`s and copy the amount modifiers (`_amount_modifiers_of`).
- `options.fix_payments` makes FIC size the installment. The local total ignores ritenuta, cassa, rivalsa, bollo and split payment.
  - Issued-document creation paths always send it.
  - `update_document` sends it only when it rebuilds the installment.
  - `create_received_document` sends no `options`: it builds one explicit installment from net + VAT.
- Received document types are `expense | passive_credit_note | passive_delivery_note | self_invoice` (`credit_note` is only an accepted alias).

## Amounts and VAT

- VAT is chosen by `vat.id`; `vat.value` is read-only. Resolve rates with `resolve_vat_type` / `resolve_vat_id`, and refuse ambiguous 0% rates rather than guessing.
- `amount_gross` is read-only and the SDK's `to_dict()` drops it. Recompose it with `_gross_of` (net + VAT).
- The installments (`_stored_totals`) are the payable amount, which `_amount_due_of` gives as gross less withholding: never use them as the gross.
- `to_dict()` returns enum members, not strings. Normalize with `_enum_value` / `_payment_status`.
