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
ognuno il nome italiano (`name`), quello inglese (`settings_name`) e due codici (`iso` e
`fiscal_iso`), che possono differire: per la Grecia sono `GR` ed `EL`.

## Obiettivi

- Nessuna risposta dice che un pagamento è registrato quando non lo è.
- Il paese del fornitore si può indicare alla creazione e correggere dopo.

## Non obiettivi

- Rifiutare un pagamento senza conto, o scegliere un conto al posto dell'utente.
- Dedurre il paese dalla partita IVA.
- Correggere le spese estere già registrate: si fa una alla volta con `update_received_document`.
- Toccare l'anagrafica fornitori e `create_self_invoice`, che legge il paese da lì.

## Approcci

### Quando manca il conto

- **Scrivere e avvisare** (scelto dall'utente): la spesa si registra comunque e l'avviso dice
  come completare il pagamento. Costa una seconda chiamata.
- Rifiutare prima di scrivere: nessuna scrittura a metà, ma la spesa non si registra finché
  non si conosce il conto.

### Forma di `supplier_country`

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
- `set_payment` confronta, per ogni rata scelta, lo `status` riletto con quello richiesto, non con
  quello di prima: ripetere la chiamata su una rata già pagata non dà avvisi. Se i due sono
  diversi, `warning` indica la rata; se mancava il conto, dice di ripetere con `payment_account`.
- `message` conta solo le rate salvate come richiesto, per esempio "Pagamento registrato su 1 di 2
  rate". Con `not_paid` la frase è la stessa con "annullato", come oggi. Se sono zero dice "Nessuna
  rata aggiornata", senza la parola "registrato".
- Il confronto è per posizione, come la lista `payments` della risposta. Se FattureInCloud rimanda
  un numero di rate diverso non si abbinano: `warning` dice di verificare dal pannello.
- Se la risposta non riporta le rate, lo stato non è verificabile. Come oggi, `payments` e i totali
  mostrano le rate inviate e `warning` lo dichiara: l'avviso ora nomina anche i totali.
- In questi due casi `message` dice che la richiesta è stata inviata, non che il pagamento è
  registrato.
- Una rata che ha già un conto salvato non richiede `payment_account`, come oggi.
- Sulle fatture emesse resta l'errore di FattureInCloud, che è già chiaro.
- Le descrizioni dicono che cosa succede senza conto. In `create_received_document`: la rata resta
  da pagare. In `set_payment`, se la rata non ha già un conto salvato: su una spesa resta da pagare,
  su una fattura emessa FattureInCloud rifiuta.

### Paese

- `supplier_country`, facoltativo, su `create_received_document` e `update_received_document`.
- Il valore si cerca nell'elenco in quest'ordine: `name`, `iso`, `fiscal_iso`, senza distinguere
  maiuscole e minuscole. Vale il primo campo che corrisponde, quindi un codice che è `iso` di un
  paese e `fiscal_iso` di un altro indica il primo. Si invia sempre `country` con il `name`.
- Un valore sconosciuto è rifiutato prima di scrivere. Lo è anche un codice ripetuto nello stesso
  campo: l'errore elenca i nomi dei paesi. Se l'elenco non è leggibile si riporta l'errore dell'API.
- In creazione la risposta riporta `supplier_country` come salvato, anche quando non è stato
  passato, con un `warning` se è diverso da quello richiesto.
- In modifica è un campo come gli altri: basta da solo, compare in `changes`, e se è già giusto
  non si scrive nulla. Da solo non fa cambiare fornitore, quindi gli altri dati restano. Il
  `country_iso` salvato non si rimanda, per non contraddire il nome nuovo.
- L'avviso "il paese non era nella richiesta" suggerisce `supplier_country` invece del pannello.

## Decisioni mie, da confermare

- `set_payment` risponde `success: true` con `warning` anche quando nessuna rata è cambiata. Con
  `payment_index: "all"` alcune rate possono avere un conto e altre no: un `false` nasconderebbe
  quelle registrate. Non serve un campo in più: `payments` riporta già `index` e `status` di ogni
  rata, riletti salvo il caso dichiarato dall'avviso.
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

## Test indispensabili

- `set_payment` ripetuto su una rata già pagata: nessun avviso.
- `set_payment` su una rata che resta da pagare: `warning` che chiede il conto, e `message` senza la
  parola "registrato".
- `payment_index: "all"` con una rata salvata pagata e una no: `warning` solo sulla seconda, conteggio
  giusto in `message`.
- Risposta del PUT senza `payments_list`, e con un numero di rate diverso: `warning`, e `message`
  senza la parola "registrato".
- `create_received_document` con `paid_date` e senza conto: spesa creata, `warning` che indica
  `set_payment`.
- `create_received_document` senza `supplier_country`: la risposta riporta il paese salvato.
- `supplier_country` con nome in minuscolo, `iso`, `fiscal_iso` diverso dall'`iso` (`EL`): nel corpo
  della richiesta c'è `country` con il nome dell'elenco.
- `supplier_country` con nome inglese, codice ripetuto nello stesso campo, elenco non leggibile:
  errore e nessuna scrittura.
- `update_received_document` con il solo `supplier_country`: l'`entity` inviata mantiene gli altri
  campi, non contiene `country_iso`, e `changes` riporta il paese.

## Non verificato

- Un fornitore collegato all'anagrafica: il paese del documento potrebbe seguire l'anagrafica. La
  rilettura lo segnala come valore non salvato.
- Se l'elenco ha codici ripetuti nello stesso campo: per questo un codice ambiguo è rifiutato.
