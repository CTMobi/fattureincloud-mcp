# `update_received_document`: correggere numero e fornitore di un ricevuto

Design breve per la issue 22. In attesa di approvazione. Basato su `main-ctmobi` a `276c33e`.

## Perché

Le spese si registrano spesso dall'estratto conto della carta, prima di avere la fattura.
Il numero manca, e come fornitore c'è il nome commerciale o chi ha incassato. Oggi si
corregge a mano dal pannello, un documento alla volta. Numero e fornitore giusti servono
anche al TD17 (issue 20).

## Obiettivi

- Correggere `invoice_number`, `supplier_name` e `supplier_vat_number` di un documento
  ricevuto, senza toccare altro.
- Dire che cosa è cambiato davvero, rileggendo il documento.

## Non obiettivi

- Importi, data, descrizione, categoria, centro di costo, aggiornamenti in blocco.
- Svuotare un campo: una stringa vuota è rifiutata.
- Collegare il documento a un fornitore in anagrafica, o modificare l'anagrafica.

## Approcci considerati

- **PUT con i soli campi che cambiano, più `type`, `entity` e rate** (proposta). È la forma
  che `set_payment` usa già sui ricevuti.
- **PUT con tutto il documento, righe comprese**: scartato. Servirebbe solo se il PUT
  sostituisse il documento, e le prove dicono il contrario. L'SDK toglie i campi nulli e
  quelli di sola lettura, quindi la copia rimandata non sarebbe fedele.
- **Estendere `update_document` ai ricevuti**: scartato. Quel ramo ricalcola totali e
  scadenze e guarda lo stato SDI di un documento emesso: qui non serve nulla di tutto ciò.

## Argomenti

| Argomento | Obbligatorio | Note |
| --- | --- | --- |
| `document_id` | sì | il documento ricevuto |
| `invoice_number` | no | salvato com'è, senza spazi ai bordi |
| `supplier_name` | no | ragione sociale sulla fattura |
| `supplier_vat_number` | no | partita IVA o identificativo estero |

Serve almeno un campo da cambiare. Annotazioni: `destructive=True, idempotent=True`, perché
i dati del vecchio fornitore non si possono ricostruire. La descrizione chiede la conferma
dell'utente prima di eseguire.

## Flusso

1. **Validazione.** Nessun campo, oppure un valore vuoto o non stringa: rifiuto.
2. **Lettura** del documento (`fieldset="detailed"`).
3. **Rifiuti**, prima di scrivere:
   - `e_invoice` vero: numero e fornitore vengono dall'XML dello SDI. Rifiuto anche se l'API
     non riporta il campo, perché nel dubbio non si scrive;
   - `locked` vero.
4. **Nessuna differenza** con i valori salvati: nessuna scrittura, `success: true` e
   `changes` vuoto.
5. **PUT** con `type`, `entity`, le rate attraverso `_payment_entry` (se ce ne sono) e
   `invoice_number` se cambia. Le righe non si inviano.
6. **Rilettura** e confronto con il documento di prima.

### Fornitore: quando si conserva il resto

La partita IVA decide se è la stessa azienda. Se il documento ne ha una e la chiamata ne
passa una, conta il confronto tra le due (senza spazi, maiuscole e prefisso `IT`).
Altrimenti conta il nome.

| Caso | `entity` inviata |
| --- | --- |
| stessa partita IVA, nome diverso | quella salvata, con il nome nuovo |
| stesso nome, partita IVA che mancava | quella salvata, con la partita IVA |
| partita IVA diversa | solo nome e partita IVA |
| nome diverso, senza due partite IVA da confrontare | solo il nome e, se passata, la partita IVA |

L'ultimo è il caso tipico: dall'estratto conto alla fattura. Negli ultimi due `id`,
indirizzo, codice fiscale e il resto non passano al nuovo fornitore. La risposta elenca i
campi rimossi. Chi corregge solo la ragione sociale della stessa azienda ripassa la partita
IVA e conserva tutto.

### Tipo `self_invoice`

`set_payment` li rifiuterà (design TD17) perché non c'è nulla da pagare. Qui il motivo non
vale: numero e fornitore si possono correggere anche su una copia registrata a mano, e la
rata resta com'è, anche se `reversed`. Le copie arrivate dallo SDI le ferma `e_invoice`.

## Risposta

`success`, `id`, `type`, `changes` (per ogni campo `old` e `new`, dove `new` è il valore
riletto), `removed_supplier_fields` se ce ne sono, `message` ed eventuale `warning`.

Il `warning` raccoglie:

- campi richiesti che il documento riletto non riporta come inviati;
- dati del vecchio fornitore rimasti sul documento;
- ogni altro campo diverso da prima: tipo, importi, data, descrizione, categoria, centro di
  costo, righe, rate (senza contare gli `id` delle rate e `updated_at`);
- allegato presente prima e assente dopo;
- un altro ricevuto dello stesso tipo con stesso numero e stesso fornitore, con id e data:
  può essere una doppia registrazione. Si cerca con `q=invoice_number = '…'`, il fornitore si
  confronta qui;
- controllo non riuscito, o numero con un apostrofo, che la sintassi di `q` non dice come
  scrivere.

Dopo il PUT un errore di rilettura o di ricerca non diventa mai un fallimento: la scrittura
c'è stata, la risposta resta `success: true` e lo dice nel `warning`.

## Che cosa si sa dell'API

- **PUT parziale.** Lo staff FIC scrive che solo i campi inviati vengono sovrascritti
  ([discussione 295](https://github.com/fattureincloud/api/discussions/295), sugli emessi).
  Sui ricevuti la [discussione 302](https://github.com/fattureincloud/api/discussions/302)
  mostra PUT con due o tre campi che lasciavano intatti gli altri, tranne l'allegato: era un
  bug, corretto nel 2023. Da qui il controllo sull'allegato. Le righe non sono citate:
  restano da verificare (issue 8).
- **Anagrafica.** Un'`entity` senza `id` resta sul documento e non entra in anagrafica
  ([discussione 64](https://github.com/fattureincloud/api/discussions/64)); l'`id` serve solo
  a collegare i due ([discussione 178](https://github.com/fattureincloud/api/discussions/178)).
  Che un'`entity` con `id` e dati diversi non modifichi l'anagrafica è un'ipotesi.
- **`entity` sostituita o fusa.** Non è documentato. L'SDK toglie i valori nulli, quindi non
  si può chiedere di azzerare `id`. Se FIC fondesse i due fornitori, la rilettura lo mostra.

## Prova vera, prima del merge

Si esegue dal checkout del branch, con le credenziali FIC nell'ambiente dell'utente. Il
connettore della sessione non serve: usa la release installata, che non ha il nuovo tool, e
`CLAUDE.md` vieta di provarci le modifiche.

Una scrittura alla volta, ognuna confermata dall'utente, su documenti che sceglie lui:

1. solo il numero, su una spesa con righe, rata pagata e possibilmente un allegato;
2. un fornitore diverso, su una spesa il cui fornitore ha un `id`;
3. la partita IVA mancante su un fornitore con `id`, guardando poi la sua scheda in anagrafica.

Prima, in sola lettura: `e_invoice` e `locked` arrivano davvero su un documento dello SDI. Si
legge con l'SDK, perché `get_received_document` non riporta quei due campi.
L'esito va nella issue 8 e nel README, senza dati dei documenti. Se le righe si perdono o i
fornitori si fondono, il design si rivede prima del merge.

## Test (solo mock)

Ogni test di scrittura controlla anche il corpo inviato, non solo la risposta.

- Solo numero: fornitore, rate e tipo inviati come salvati, righe non inviate.
- Le quattro righe della tabella del fornitore, più i campi rimossi in risposta.
- `passive_credit_note` conserva il tipo; rata pagata conserva stato, data e conto; una rata
  `reversed` resta tale.
- Rifiuti senza scrittura: nessun campo, valore vuoto, `e_invoice` vero o assente, `locked`.
- Valori uguali: nessuna scrittura.
- `warning`: righe sparite, importo cambiato, vecchio fornitore rimasto, allegato perso,
  doppione, rilettura fallita, ricerca fallita.

## File toccati

`server.py`, `manifest.json`, `README.md` (tabella, conteggio dei tool, sezione sui
ricevuti), `CHANGELOG.md`, `tests/test_tools_received.py` (nuovo), più i file di versione
scritti da `./scripts/bump.sh minor`. Sono in buona parte quelli della issue 20: il codice
parte solo quando l'utente conferma che quella non è in corso.
