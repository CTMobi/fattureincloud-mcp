# Pagamenti senza conto e paese del fornitore

Modifica piccola a `create_received_document`, `set_payment` e `update_received_document`.

## Perché

- Un pagamento senza conto non viene registrato, ma `set_payment` su una spesa risponde
  "Pagamento registrato" senza avvisi, e il README dice che il pagamento c'è.
- `create_received_document` non invia il paese, quindi ogni spesa estera risulta italiana.
  `update_received_document` lo segnala, ma non può correggerlo.

## Che cosa fa FattureInCloud

Provato dal vivo il 2026-12-27 con documenti finti, poi cancellati.

| Richiesta | Risultato |
| --- | --- |
| Spesa creata con rata pagata, senza conto | 200, rata salvata da pagare e senza data |
| Rata di una spesa segnata pagata, senza conto | 200, la rata resta da pagare |
| Rata di una fattura emessa segnata pagata, senza conto | 422, "É necessario impostare il conto di saldo nel pagamento." |
| `country` con il nome italiano, in creazione e in modifica | salvato |
| `country` con il nome inglese | 422, documento invariato |
| Solo `country_iso` | accettato, `country` diventa il nome italiano |
| `country` e `country_iso` in disaccordo | vince `country` |

`country_iso` è sempre tornato vuoto. L'elenco dei paesi (`/info/detailed_countries`) ha per
ognuno nome italiano, nome inglese, codice ISO e codice fiscale. I due codici possono
differire: per la Grecia sono `GR` ed `EL`.

## Obiettivi

- Nessuna risposta dice che un pagamento è registrato quando non lo è.
- Il paese del fornitore si può indicare alla creazione e correggere dopo.

## Non obiettivi

- Rifiutare un pagamento senza conto, o scegliere un conto al posto dell'utente.
- Dedurre il paese dalla partita IVA.
- Correggere le spese estere già registrate: si fa una alla volta con `update_received_document`.
- Toccare l'anagrafica fornitori e `create_self_invoice`, che legge il paese da lì.

## Approcci

**Pagamento senza conto**

- **Scrivere e avvisare** (scelto dall'utente): la spesa si registra comunque e l'avviso dice
  come completare il pagamento. Costa una seconda chiamata.
- Rifiutare prima di scrivere: nessuna scrittura a metà, ma la spesa non si registra finché
  non si conosce il conto.

**Forma di `supplier_country`**

- **Nome italiano o codice, controllati sull'elenco ufficiale** (scelto dall'utente): errori
  chiari prima di scrivere. Costa una lettura in più, in cache per 24 ore.
- Solo nome italiano, inviato così com'è: meno codice, ma l'errore di FattureInCloud non dice
  quali valori accetta.
- Nessun argomento: il paese si corregge dal pannello.

## Comportamento

### Pagamento senza conto

- `create_received_document` con `paid_date` e senza `payment_account` crea la spesa. Se la rata
  riletta non è pagata, `warning` dice che è rimasta da pagare perché manca il conto, e che si
  registra con `set_payment` e `payment_account`. Le altre differenze restano segnalate come oggi.
- `set_payment` confronta lo stato salvato di ogni rata scelta con quello richiesto. Se una rata
  non è cambiata, `warning` indica quale; se mancava il conto, dice di ripetere con
  `payment_account`. `message` conta solo le rate cambiate davvero.
- Una rata che ha già un conto salvato non richiede `payment_account`, come oggi.
- Sulle fatture emesse resta l'errore di FattureInCloud, che è già chiaro.
- Le descrizioni di `paid_date` e `payment_account` dicono che senza conto la rata resta da pagare.

### Paese

- `supplier_country`, facoltativo, su `create_received_document` e `update_received_document`.
- Vale il nome italiano, il codice ISO o il codice fiscale, senza distinguere maiuscole e
  minuscole. Si invia sempre `country` con il nome dell'elenco.
- Un valore sconosciuto è rifiutato prima di scrivere. Lo è anche un codice che corrisponde a più
  paesi: l'errore ne elenca i nomi. Se l'elenco non è leggibile si riporta l'errore dell'API.
- In creazione la risposta riporta `supplier_country` come salvato, anche quando non è stato
  passato, con un `warning` se è diverso da quello richiesto.
- In modifica è un campo come gli altri: basta da solo, compare in `changes`, e se è già giusto
  non si scrive nulla. Da solo non fa cambiare fornitore, quindi gli altri dati restano. Il
  `country_iso` salvato non si rimanda, per non contraddire il nome nuovo.
- L'avviso "il paese non era nella richiesta" suggerisce `supplier_country` invece del pannello.

## Decisioni mie, da confermare

- `set_payment` risponde `success: true` con `warning` anche quando nessuna rata è cambiata. Con
  `payment_index: "all"` alcune rate possono avere un conto e altre no: un `false` nasconderebbe
  quelle registrate.
- Il nome inglese non è accettato: l'errore chiede il nome italiano o il codice.
- Si corregge anche il design delle autofatture TD17. Prevede di registrare senza conto una spesa
  saldata con un credito, che invece resterebbe da pagare: serve un conto dedicato, creato nel
  pannello.

## Dove

- `server.py`, con i test in `tests/test_tools_received.py` e `tests/test_tools_payments.py`. Solo
  mock, con il corpo della richiesta verificato.
- `README.md`: frase sbagliata sul conto, `supplier_country`, testo sul paese.
- `manifest.json`, `CHANGELOG.md`, `.claude/rules/fic-api.md`, design TD17.
- Una PR `feat:`, versione minor con `./scripts/bump.sh minor`.

## Non verificato

- Un fornitore collegato all'anagrafica: il paese del documento potrebbe seguire l'anagrafica. La
  rilettura lo segnala come valore non salvato.
- Se l'elenco ha codici ripetuti: per questo un codice ambiguo è rifiutato.
