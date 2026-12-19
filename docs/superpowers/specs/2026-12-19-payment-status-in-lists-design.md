# Stato di pagamento negli elenchi e conti di saldo freschi

Design breve (piccola modifica). Approvato il 2026-12-19.

## Perché

La PR #6 del progetto originale ripristina la gestione dei pagamenti. Il fork ha
già tutto il nucleo, in forma più robusta (`set_payment`, `list_payment_accounts`,
`options.fix_payments`, `_payment_status`). Restano due idee utili:

1. `list_invoices` non dice cosa è da incassare: ogni riga ha solo `total`, e per
   sapere lo stato bisogna aprire un documento alla volta o passare da
   `get_situation`.
2. I conti di saldo stanno in cache 24h: un conto creato da poco non si risolve in
   `set_payment` fino alla scadenza della cache.

## Obiettivi

- Ogni riga di `list_invoices` e `list_received_documents` riporta lo stato di
  pagamento.
- `resolve_payment_account` trova un conto creato dopo l'ultima lettura della cache.

## Non obiettivi

- Nessun tool nuovo; nessun `mark_payment_paid` / `mark_payment_unpaid`.
- Nessun fallback sul "primo conto disponibile" quando il conto non è indicato
  (la PR originale lo fa: registra l'incasso sul conto sbagliato senza dirlo).
- Nessuna rimozione della cache dei conti per `list_payment_accounts`.

## Approcci considerati

- **Backport della PR**: scartato. Duplica `set_payment` con due tool più deboli,
  introduce il fallback sul primo conto, normalizza lo stato a mano.
- **Versione nostra, minima** (scelta): solo le due idee utili, costruite sugli
  helper esistenti.
- **Togliere la cache dei conti** (come fa la PR): scartato. Un refetch solo sul
  mancato match dà lo stesso risultato senza una chiamata API a ogni risoluzione.

## Design

### Campi per riga (`list_invoices`, `list_received_documents`)

Calcolati da `payments_list`, già presente col `fieldset="detailed"` (nessuna
chiamata in più), con `_payment_status` per normalizzare:

- `payment_status`: `paid` se tutte le rate sono `paid`; `not_paid` se nessuna lo
  è; `partially_paid` altrimenti. `reversed` conta come non pagata, coerente con
  `get_situation`.
- `due_date`: la prima scadenza tra le rate non pagate; `null` se tutto è pagato.
- `outstanding`: somma dei valori assoluti delle rate non pagate, arrotondata al
  centesimo (le note di credito possono avere importi negativi).
- Documento senza `payments_list` (es. documento passivo creato fuori dal server):
  `payment_status`, `due_date` e `outstanding` sono `null`. Non si inventa una
  rata in lettura.
- Proforma: i tre campi sono `null`. Una proforma non si incassa (diventa fattura
  con `convert_proforma_to_invoice`), e un `outstanding` > 0 verrebbe letto come
  credito aperto.
  Stessa regola, decisa in implementazione, per preventivi, ordini, DDT,
  rapportini, ordini fornitore e DDT passivi (`_NOT_RECEIVABLE_TYPES`).
- `outstanding` non è confrontabile con `total` della stessa riga: `total` ha il
  segno del documento e, sui passivi, è il lordo, mentre le rate sono al netto
  della ritenuta d'acconto. Le `description` dei tool lo dicono esplicitamente.

La logica sta in un helper unico usato da entrambi i tool. Le descrizioni dei due
tool menzionano i nuovi campi (il modello legge quelle, non il README); il
paragrafo "Listings" del README li cita per l'utente.

### Conto di saldo non trovato

In `resolve_payment_account`, se l'id o il nome non corrisponde a nessun conto in
cache: `cache.invalidate("payment_accounts", COMPANY_ID)`, rilettura, nuovo
tentativo. Una sola volta. Se fallisce ancora, il messaggio d'errore resta quello
attuale. Nessun refetch se il nome è ambiguo (il conto esiste) o se l'anagrafica è
vuota (un risultato vuoto non va in cache, quindi la lettura era già fresca). Il refetch invalida la cache anche per `list_payment_accounts`, che vede
così il conto nuovo.

### Test e changelog

- Test mock in `tests/test_tools_payments.py`: i tre stati, `reversed`, nota di
  credito con importi negativi (anche via tool), proforma, documento senza rate,
  entrambi i tool; refetch su
  mancato match (trovato al secondo giro / non trovato dopo il refetch / nessun
  refetch quando il primo giro trova il conto, né su nome ambiguo o anagrafica vuota).
- Voci `CHANGELOG.md` (`- CHANGE:` per i campi, `- FIX:` per il refetch) sotto la
  `## v` in cima. In `manifest.json` cambiano solo le `description` dei due tool
  di elenco; nel README il paragrafo "Listings", non la tabella (i tool restano
  gli stessi).

## Lasciato a chi implementa

- Nome dell'helper e punto esatto in `server.py`.
- Se il refetch va in `resolve_payment_account` o in un wrapper attorno a
  `fetch_payment_accounts`, purché avvenga una volta sola per chiamata.
