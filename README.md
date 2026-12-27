# fattureincloud-mcp

[![PyPI](https://img.shields.io/pypi/v/ctmobi-fattureincloud-mcp)](https://pypi.org/project/ctmobi-fattureincloud-mcp/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![MCPB](https://img.shields.io/badge/MCPB-compatible-blue)](https://github.com/modelcontextprotocol/mcpb)

<!-- mcp-name: io.github.ctmobi/fattureincloud-mcp -->

by **[CTMobi s.r.l.](https://www.ctmobi.it)** — Catania, Italy · fork of an MIT project, see [Credits](#credits)

MCP server that connects Claude (Desktop, Code, or any MCP client) to **FattureInCloud**, the leading Italian SaaS for electronic invoicing. Manage invoices, credit notes, proformas, clients, suppliers, cost/revenue centers, and supplier expenses through natural language. Italy mandates B2B/B2C e-invoicing through the Sistema di Interscambio (SDI) — this server brings AI-assisted billing to that compliance-driven workflow.

> ⚠️ **Unofficial integration.** Not affiliated with, endorsed by, or sponsored by TeamSystem S.p.A., owner of the FattureInCloud trademark. The trademark is used here for descriptive purposes only.

## Features (27 tools)

| Tool | Description |
|------|-------------|
| `list_invoices` | List issued invoices / credit notes / proformas / self-invoices by year / month (one page of 100, see `truncated` and `page`) |
| `get_invoice` | Full document detail by ID, with `numeration`, `ei_data` and `ei_raw` when present |
| `get_pdf_url` | PDF URL and web link for a document |
| `list_clients` | List clients with optional filter |
| `get_company_info` | Connected company info |
| `create_client` | Create a new client |
| `update_client` | Update an existing client |
| `create_invoice` | Create a draft invoice (optional `revenue_center`) |
| `create_credit_note` | Create a draft credit note (optional `revenue_center`) |
| `create_proforma` | Create a draft proforma (optional `revenue_center`) |
| `create_self_invoice` | Create a draft TD17 self-invoice (reverse charge on services bought abroad) from a registered expense or supplier credit note; refuses duplicates and checks the XML |
| `convert_proforma_to_invoice` | Convert a proforma into a draft electronic invoice (optional `revenue_center`) |
| `update_document` | Partial update of a draft document (optional `revenue_center`); refuses self-invoices |
| `duplicate_invoice` | Duplicate an invoice with a new date (optional `revenue_center`) |
| `delete_invoice` | Delete a draft document |
| `send_to_sdi` | Send an invoice, credit note or self-invoice to the Italian e-invoice system (SDI), only after its XML passes the check. Also resends a discarded one |
| `get_invoice_status` | E-invoice status for a document, with the reason when it was discarded, rejected or failed |
| `send_email` | Send a courtesy copy by email |
| `list_received_documents` | List supplier documents (one page of 100, see `truncated` and `page`; exposes `cost_center` when present) |
| `get_received_document` | Full detail of a received document by ID |
| `create_received_document` | Create a passive document / expense (optional `invoice_number`, the supplier's own number; optional `supplier_country`; optional `cost_center`; `paid_date` with `payment_account` to register the payment in the same call; optional `attachment_path`, the supplier's original file) |
| `update_received_document` | Correct the invoice number, supplier name, supplier VAT number or supplier country of a received document, or attach the supplier's original file (`attachment_path`, `replace_attachment`); refuses those received through SDI and locked ones |
| `list_cost_centers` | List configured cost / revenue centers |
| `list_payment_accounts` | List configured payment accounts (banks, cash, cards) |
| `set_payment` | Register / clear a payment on an issued or received document; refuses self-invoices |
| `get_situation` | Yearly dashboard: net revenue, collected, outstanding, costs, margin (10 pages per list, see `parziale`) |
| `check_numeration` | Verify invoice numbering continuity (10 pages, see `parziale` and `continuous: null`) |


## Installation

### Option 1 — Claude Desktop (MCPB bundle, recommended)

1. Download the latest `fattureincloud-X.Y.Z.mcpb` from the [GitHub Releases page](https://github.com/CTMobi/fattureincloud-mcp/releases/latest).
2. Drag the `.mcpb` file onto Claude Desktop, or use **Settings → Extensions → Install from file**.
3. When prompted, fill in your FattureInCloud API token, company ID, and (optional) sender email.

That's it — no Python setup, no virtualenv: Claude Desktop installs the dependencies from the bundled `uv.lock` on first start. It needs Claude Desktop 19 or later.

**Updates.** An installed bundle does not update itself. When a newer release exists, the server says so: `get_company_info` returns an `aggiornamento` field with the new version and its link, and Claude is told at startup. To update, download the new `.mcpb` and install it over the old one; your settings are kept. Turn the check off with the "New version notice" setting (or `FIC_UPDATE_CHECK=0`).

### Option 2 — Manual install via PyPI

For Claude Code users or any MCP client that reads `claude_desktop_config.json`-style configuration:

```bash
pip install ctmobi-fattureincloud-mcp
```

Then add to your MCP client configuration (for Claude Desktop, `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS or `%APPDATA%\Claude\claude_desktop_config.json` on Windows):

```json
{
  "mcpServers": {
    "fattureincloud": {
      "command": "fattureincloud-mcp",
      "env": {
        "FIC_ACCESS_TOKEN": "a/xxxxx.yyyyy.zzzzz",
        "FIC_COMPANY_ID": "123456",
        "FIC_SENDER_EMAIL": "billing@yourcompany.com"
      }
    }
  }
}
```

Restart your MCP client after editing the config.

## Configuration

| Env var | Required | Description |
|---|---|---|
| `FIC_ACCESS_TOKEN` | yes | Personal API access token (starts with `a/`) |
| `FIC_COMPANY_ID` | yes | Numeric company ID, visible in the URL when logged into FattureInCloud |
| `FIC_SENDER_EMAIL` | required for `send_email` | Sender mailbox for courtesy copies |
| `FIC_ATTACHMENTS_DIR` | no | The only folder, subfolders included, from which files can be attached to received documents ("Attachments folder" in Claude Desktop). Unset turns attachments off |
| `FIC_CACHE_DIR` | no | Override cache directory (default `~/.fattureincloud-mcp/cache`) |
| `FIC_CACHE_DISABLED` | no | Set to `1` to disable the local cache |

**How to get the FattureInCloud credentials:** log into [FattureInCloud](https://secure.fattureincloud.it/), go to *Settings → API and Integrations*, create a **Manual Token** with the permissions you need. `create_self_invoice` needs `issued_documents.self_invoices:a` to write the draft and `entity.suppliers:r` to read the supplier registry. The `COMPANY_ID` is in the URL after `/c/` once you select a company.

## Usage examples

### Example 1 — Create an invoice for a known client

> "Find client 'Acme Srl' and create a draft invoice for €1,500 + VAT for consulting services in November 2026, payable in 30 days, on revenue center 'Project Alpha'."

Claude will:
1. Call `list_clients` (cached) and pick the matching client
2. Call `list_cost_centers` (cached) to validate `Project Alpha` exists
3. Call `create_invoice` with `client_id`, items, dates, payment terms, and `revenue_center="Project Alpha"`
4. Return the draft number and ask whether to send it to SDI

### Example 2 — Cost-center analysis

> "How much did I bill on the 'Project Alpha' revenue center in 2025? Break down by month."

Claude will:
1. Call `list_cost_centers` to confirm the label
2. Call `list_invoices` for year 2025 (the result includes `revenue_center` per invoice when set)
3. Filter by `revenue_center == "Project Alpha"` and aggregate by month

### Example 3 — Recurring invoices replay

> "Duplicate every invoice issued to 'Recurring Customer Co' in October 2025, set the new dates in November, keep 30-day payment terms."

Claude will:
1. Call `list_invoices` with `query="Recurring Customer Co"` and `month=10`, `year=2025`
2. For each result, call `duplicate_invoice` with `new_date` set in November
3. Return the list of new draft invoices and ask before sending

## Listings

`list_invoices` and `list_received_documents` return `{count, page, pages, truncated, documents}`. FattureInCloud caps a listing at 100 documents per request, and unrolling a whole year into a conversation is rarely what you want, so the tools read one page: `truncated: true` means there are more, and `page` asks for the next one. The `query` filter is applied to the page that was read, not to the whole year.

Each document also carries its payment state, read from its installments: `payment_status` (`paid`, `not_paid` or `partially_paid`), `due_date` (the first open installment) and `outstanding` (what is still to be collected or paid). A reversed installment counts as open. `outstanding` is always positive and is computed on the installments, which on supplier documents are net of the withholding tax, while `total` keeps the document's sign and is the gross there: do not subtract one from the other. Proformas, quotes, orders, delivery notes and self-invoices (issued `self_supplier_invoice` and received `self_invoice`), which are not receivables or payables, and documents without installments report `null`.

`get_situation` and `check_numeration` aggregate the whole year instead, and stop at 10 pages per list: past that ceiling the response carries `parziale: true` with a note saying so, and `check_numeration` also returns `continuous: null` — a truncated read verified nothing about the invoices it never fetched, and the numbers missing from it are not gaps in the numbering.

## Caching

To minimize redundant calls to the FattureInCloud API, this server caches client lookups, the cost-centers list, the payment accounts, the country list and the VAT registry locally as JSON files (default location `~/.fattureincloud-mcp/cache/`, scoped per `company_id`, 24-hour TTL). The cache is transparent: tool signatures don't change.

```bash
# Force refresh:
rm -rf ~/.fattureincloud-mcp/cache

# Disable temporarily:
export FIC_CACHE_DISABLED=1
```

## Payments (incassi and pagamenti)

`set_payment` registers an incasso on an issued document or a pagamento on a received one. Unlike `update_document`, it also works on documents already sent to SDI — collecting an invoice after it cleared the SDI is the normal case.

```
set_payment(document_id, document_type="issued"|"received", status="paid"|"not_paid",
            paid_date?, payment_account?, payment_index?)
```

- `paid_date` defaults to today — or, on an installment that is already `paid`, to the date it carries, so replaying the call does not move a payment; a `reversed` installment is collected again as of today. With `status="not_paid"` the paid date and the account are cleared.
- `vat_rate` on a line is resolved against the VAT registry, since FattureInCloud ignores the percentage in the request body and reads the rate from the VAT type id. When several types share a percentage but differ in *natura* (the 0% ones — esente, non imponibile, fuori campo), the call is refused with the candidates and you pick one with `vat_id`.
- `payment_account` accepts either the numeric id or the account name (case-insensitive, unique substrings work). Run `list_payment_accounts` to see what is configured. It is needed unless the installment already has an account: without one FattureInCloud refuses the payment on an issued document, and on a received one it accepts the request and leaves the installment unpaid. `set_payment` compares what was stored with what was asked: `message` counts only the installments that changed as requested, and a `warning` names the others, to be repeated one by one: `payment_index="all"` with an account would also move the installments already paid. An account registry that cannot be read is reported as the API error it is, by both tools, not as an empty list or a missing account — except after the write, when it is read only to name the accounts: the answer then keeps the ids, omits the names and says so in a `warning`.
- **Installments:** documents with a single installment need no `payment_index`. With more than one, the call is refused and returns the installment list (index, amount, due date) so you can pick — or pass `payment_index="all"` to settle every installment at once.
- **Received documents with no schedule** — `create_received_document` creates every document with one installment for net + VAT (FattureInCloud refuses a received document whose installments do not add up to its total), due on the document date or on `due_date`; with `paid_date` and `payment_account` the installment is born paid, so a card expense takes one call. With `paid_date` alone the expense is recorded but stays unpaid, and a `warning` says to complete it with `set_payment`, repeating the date: the unpaid installment does not keep it. On a self-invoice, which `set_payment` refuses, the `warning` says to register the payment on the original expense. A received document created elsewhere may still have no `payments_list`: marking one paid synthesizes an installment due on the document date for what the supplier is actually paid (gross less any ritenuta d'acconto), and the response carries a `nota_importo` saying so, since an installment this server invented otherwise reads like one FattureInCloud stored. `status="not_paid"` on such a document is refused: there is nothing registered to clear.

**How the write works.** The document is read first, the whole installment list is sent back with the selected entries changed, and the document's own `type` (and `show_totals`) are echoed so the request models' defaults cannot re-type a credit note. The full list matters: an array in the request body replaces the stored one, so sending only the installment being paid would drop the others.

FattureInCloud documents neither behaviour — the API reference and the OpenAPI spec say only *"Modifies the specified document."* and mark no field required. The one place the semantics are stated is the request body of `modifyClient` / `modifySupplier` (*"First level parameters are managed in delta mode"*), and it was never extended to documents. FIC staff describe the modify calls as a merge on the company's own forum ([discussion 295](https://github.com/fattureincloud/api/discussions/295)) and prescribe exactly this payments-only shape for marking an invoice paid ([discussion 239](https://github.com/fattureincloud/api/discussions/239)), with the array caveat above stated in [discussion 427](https://github.com/fattureincloud/api/discussions/427). None of that is a versioned guarantee, so `set_payment` checks the document the API returns instead of reporting a clean success over one that lost its content. A response whose `payments_list` comes back **explicitly empty** is refused — the installments were written and the document does not carry them, which is the one case where the tool answers `success: false` after a write, and what you need to know before retrying. A response that does not report the schedule at all, or that comes back without the counterparty it had — the client on an issued document, the supplier on a received one — or without its line items, carries a `warning` for each — the one on the schedule says the installments and totals shown come from what was sent, not from what was read back, and `message` says the request was sent, not that the payment is registered. The same goes for a response with a different number of installments, which cannot be matched to the ones sent.

`update_document` refuses any edit that would rewrite the payment schedule. A registered payment on a single installment whose total would change has to be cleared with `set_payment` first — rewriting it would report cash that was never collected. An installment plan cannot be rebuilt through the API at all (flattening a 30/60/90 plan into one due date is a loss that cannot be undone), so it has to be changed in FattureInCloud. Edits that leave the schedule alone — subject, line descriptions, a new due date on a single installment, or re-sending values that did not actually change — keep working. A recomputed due date follows the document's payment terms: under `end_of_month` (fine mese) the days are counted from the document date and the result moved to the last day of the month reached. FattureInCloud does not document the rule; this is the reading its own fix note for "30 giorni fine mese" implies, and it sits in one function should a live check show the other convention.

## Correcting a received document

`update_received_document` corrects an expense recorded before its invoice arrived, typically from a card statement: the supplier's invoice number, name, VAT number and country. Amounts, date, line items and installments are not touched, and the supplier registry is not updated.

```
update_received_document(document_id, invoice_number?, supplier_name?, supplier_vat_number?, supplier_country?, attachment_path?, replace_attachment?)
```

At least one field is required. An empty value, or one with line breaks or invisible characters, is refused. So are documents received through SDI (their data comes from the e-invoice) and locked ones.

**Same supplier or another one.** The rest of the supplier data (registry id, address, tax code) is kept when the supplier is the same company and dropped when it is another one. Names and VAT numbers are compared on letters and digits only, so `S.r.l.` and `SRL` match; a country prefix is ignored when only one side has it.

| On the document | In the call | Result |
| --- | --- | --- |
| VAT number | same VAT number, or same name | other data kept |
| VAT number | both name and VAT number differ | other data dropped |
| VAT number | only one of the two, and it differs | refused: pass the other one too |
| name, no VAT number | same name, or only a VAT number | other data kept |
| name, no VAT number | different name | other data dropped |
| no supplier | anything without a name | refused: pass `supplier_name` |

FattureInCloud keeps the link to the registry entry when a request leaves `entity.id` out, so for another supplier the tool sends `id: 0`, which removes it. It also sets the country to `Italia` when none is sent: a `warning` gives the country found on the document, to be corrected with `supplier_country` for a foreign supplier.

**Country.** `supplier_country`, here and in `create_received_document`, takes the Italian name (`Germania`) or a code (`DE`). It is looked up in FattureInCloud's own list by name, then ISO code, then fiscal ISO code, so both `GR` and `EL` give `Grecia`; case does not matter. English names, unknown values and ambiguous codes are refused before anything is written. The country alone does not make it another supplier: the other data is kept. `create_received_document` always reports the country stored on the new expense.

The document is read back after the write. In the response:

- `changes` has the `old` and `new` value of each corrected field, `new` being what FattureInCloud stored. If the read back fails it carries `requested` instead of `new`.
- `removed_supplier_fields` lists the data of the previous supplier that was dropped.
- `warning` reports what to check: a value not saved as requested, data of the previous supplier still there, any other field that changed, a lost attachment, a country nobody sent, a registry id or tax code kept although the VAT number changed (same name), or another received document of the same type with the same number and supplier.

FattureInCloud does not document what a partial write leaves alone. On 2026-12-23 this was checked on a live account, with throwaway documents: a request without `items_list` left the line item as it was, and installments (one of them paid from an account), attachment and registry entry did not change either.

## Attaching the original invoice

A foreign supplier's invoice does not go through SDI, so its PDF is the only original. `create_received_document` can register the expense and attach the file in one call, and `update_received_document` can add it to an expense already recorded:

> Register this expense from the foreign supplier, 100 euro, paid yesterday by card, and attach `december-invoice.pdf`.

The attachment is always optional. Without `attachment_path` both tools work as before.

**Setup.** Choose the "Attachments folder" in the extension settings, or set `FIC_ATTACHMENTS_DIR`. Files are read only from that folder and its subfolders, and the feature is off until it is set. A file dragged into the chat never reaches the server: save it in the folder first.

- `attachment_path` is the file name, a path relative to the folder, or an absolute path inside it. Anything outside the folder is refused, symbolic links included.
- FattureInCloud accepts `.png`, `.jpg`, `.gif`, `.pdf`, `.zip`, `.xls`, `.xlsx`, `.doc` and `.docx`. Empty files, files over 20 MB and `.pdf` files that are not PDFs are refused. The 20 MB limit is this server's own: FattureInCloud does not document one.
- A document that already has an attachment is refused unless `replace_attachment` is `true`. This server cannot recover the file it replaces.
- An update is refused when the document changed while the file was being uploaded, for example because someone registered a payment: read it again and retry.
- Documents received through SDI are always refused: their attachment is the XML of the e-invoice.

The document is read back after the write. `attachment` is `true` when the file is there, `false` when it is not and `null` when the check failed; `attachment_name` is the name of the file sent. A `warning` explains the last two cases: the expense is registered, so do not register it again.

## Cost / Revenue Centers

FattureInCloud uses one shared registry for cost centers (on supplier documents) and revenue centers (on issued documents). With this server you can:

- `list_cost_centers` — read the registry
- `revenue_center="<label>"` — assign on `create_invoice`, `create_credit_note`, `create_proforma`, `convert_proforma_to_invoice`, `update_document`, `duplicate_invoice`
- `cost_center="<label>"` — assign on `create_received_document`

The label must already exist; centers are managed from FattureInCloud's web UI (Settings → Cost Centers). Passing an unknown label returns the list of valid labels in the error message.

## Privacy & Data Handling

- API calls go **directly** from your machine to FattureInCloud's servers (`api-v2.fattureincloud.it`). No data is routed through CTMobi or any third-party server. The only other call is a check of the latest GitHub release of this project, made at most once a day while the cache is enabled, with no account data (opt-out: `FIC_UPDATE_CHECK=0`).
- Files are read only from the attachments folder you choose, only when a tool call asks to attach one, and are sent only to FattureInCloud.
- The local cache is plaintext JSON in your home directory. You control it.
- Credentials live only in your `.env` (gitignored), shell, or MCP client `user_config`. They are never logged or transmitted to anyone other than FattureInCloud.
- Full Privacy Policy: [`docs/PRIVACY.md`](https://github.com/CTMobi/fattureincloud-mcp/blob/main-ctmobi/docs/PRIVACY.md).

## Known issues

- **Invoice duplication may fail for some clients.** A specific client configuration triggers a failure path that hasn't been reproduced yet. Workaround: duplicate manually from the FattureInCloud web panel. Tracked in [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) — please report a reproducible case via [GitHub issues](https://github.com/CTMobi/fattureincloud-mcp/issues).

## Contributing

Issues and pull requests welcome at <https://github.com/CTMobi/fattureincloud-mcp>.

For any code change:

1. Fork and branch from `main-ctmobi` (`feat/...`, `fix/...`, `docs/...`).
2. Run `pytest tests/` — all tests must stay green.
3. New code targeting cost-center / cache / new tools should ship with tests (target ≥80% coverage on new modules).
4. Conventional commits style (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).
5. Open a PR. The maintainer reviews changes against the FattureInCloud API contract.

## Security

For vulnerability disclosure see [`SECURITY.md`](SECURITY.md). Preferred channel: [GitHub Security Advisories](https://github.com/CTMobi/fattureincloud-mcp/security/advisories/new).

## License

MIT — see [`LICENSE`](LICENSE).

## Credits

This project is a fork of [aringad/fattureincloud-mcp](https://github.com/aringad/fattureincloud-mcp) by Mediaform s.c.r.l., released under the MIT license. The original copyright notice is kept in [`LICENSE`](LICENSE). CTMobi maintains this fork and merges upstream changes.

## Trademark

"FattureInCloud" is a trademark of TeamSystem S.p.A. This is an independent, community-built integration. It is not affiliated with, endorsed by, or sponsored by TeamSystem S.p.A. The trademark is used solely for descriptive purposes (to indicate the third-party service this software interoperates with).

## Author / Support

- Maintainer: **[CTMobi s.r.l.](https://www.ctmobi.it)** — Catania, Italy
- Issues: https://github.com/CTMobi/fattureincloud-mcp/issues
- Email: <info@ctmobi.it>
