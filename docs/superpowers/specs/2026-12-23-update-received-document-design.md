# `update_received_document`: correggere numero e fornitore di un ricevuto

Design breve per la issue 22. Approvato il 2026-12-23. Basato su `main-ctmobi` a `63b40aa`.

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
dell'utente prima di eseguire, e dice di passare anche la partita IVA quando si cambia il nome.

## Flusso

1. **Validazione.** Nessun campo, oppure un valore vuoto, non stringa o con caratteri di
   controllo (`\n`, `\t`), di solito un errore di copia e incolla: rifiuto.
2. **Lettura** del documento (`fieldset="detailed"`).
3. **Rifiuti**, prima di scrivere:
   - `e_invoice` vero: numero e fornitore vengono dall'XML dello SDI. Rifiuto anche se l'API
     non riporta il campo, perché nel dubbio non si scrive;
   - `locked` vero. Se manca non blocca, a differenza di `e_invoice`: la specifica descrive un
     documento `locked` come non modificabile, quindi ci si aspetta che lo rifiuti l'API;
   - fornitore ambiguo, secondo la tabella qui sotto.
4. **Nessuna differenza** con i valori salvati: nessuna scrittura, `success: true` e
   `changes` vuoto. Qui il confronto è esatto, altrimenti `SRL` non diventerebbe mai `S.r.l.`.
5. **PUT** con `type`, `entity`, le rate attraverso `_payment_entry` (se ce ne sono) e
   `invoice_number` se cambia. Le righe non si inviano.
6. **Rilettura** e confronto con il documento di prima.

### Fornitore: quando si conserva il resto

È un'altra azienda solo se cambiano sia il nome sia la partita IVA, oppure se cambia il nome e
il documento non ha una partita IVA. Nel dubbio il tool rifiuta e dice che cosa passare: i
dati del vecchio fornitore si perdono solo quando la chiamata indica chiaramente un'altra
azienda. Se cambia solo il numero, `entity` si rimanda com'è salvata.

| Sul documento | Nella chiamata | Esito |
| --- | --- | --- |
| partita IVA | stessa partita IVA | `entity` salvata, con i valori passati |
| partita IVA | partita IVA diversa, stesso nome | `entity` salvata, con i valori passati: si corregge una partita IVA sbagliata |
| partita IVA | partita IVA diversa, nome diverso | solo nome e partita IVA |
| partita IVA | partita IVA diversa, senza nome | rifiuto: serve il nome, uguale o nuovo |
| partita IVA | stesso nome scritto in altro modo, senza partita IVA | `entity` salvata, con il nome passato |
| partita IVA | nome diverso, senza partita IVA | rifiuto: serve la partita IVA, uguale o nuova |
| nome, senza partita IVA | stesso nome, o solo la partita IVA | `entity` salvata, con i valori passati |
| nome, senza partita IVA | nome diverso | solo il nome e, se passata, la partita IVA |
| nessun fornitore | nome | solo il nome e, se passata, la partita IVA |
| nessun fornitore | senza nome, anche se cambia solo il numero | rifiuto: serve il nome, perché il PUT richiede `entity` |

- **Confronto:** nomi e partite IVA si confrontano solo su lettere e cifre, senza distinguere le
  maiuscole. `S.r.l.` e `SRL` coincidono, `CHE-123.456.789` e `CHE123456789` anche.
- **Prefisso del paese:** nelle partite IVA le due lettere iniziali si ignorano solo se mancano
  da una delle due. `DE123` e `123` coincidono, `DE123` e `FR123` no.
- **Limite:** due aziende diverse con lo stesso nome risultano una sola, e i dati della prima
  restano. `changes` mostra la partita IVA vecchia e la nuova, e un `warning` dice se sono rimasti
  `id` o codice fiscale.
- **Partita IVA salvata ma nessun nome:** un nome passato conta come diverso. Da solo è
  rifiutato, con una partita IVA diversa indica un'altra azienda: la partita IVA è l'unico dato
  da confrontare, e un rifiuto non avrebbe altro da chiedere.
- **Documento senza fornitore:** `set_payment` in quel caso omette `entity` e lascia decidere
  all'API. Qui si rifiuta prima, perché il nome si può chiedere.

Il caso tipico, dall'estratto conto alla fattura, è un nome diverso su un documento senza
partita IVA. Quando il fornitore è un altro, `id`, indirizzo, codice fiscale e il resto non
passano al nuovo, e la risposta elenca i campi rimossi. Se sul documento c'era un `id`, si manda
`id: 0`: senza, FIC conserva il collegamento al vecchio fornitore (vedi l'esito della prova vera).

### Tipo `self_invoice`

`set_payment` li rifiuterà (design TD17) perché non c'è nulla da pagare. Qui il motivo non
vale: numero e fornitore si possono correggere anche su una copia registrata a mano, e la
rata resta com'è, anche se `reversed`. Le copie arrivate dallo SDI le ferma `e_invoice`.

## Risposta

`success`, `id`, `type`, `changes` (per ogni campo `old` e `new`, dove `new` è il valore
riletto), `removed_supplier_fields` se ce ne sono, `message` ed eventuale `warning`.

Il `warning` raccoglie:

- campi richiesti che il documento riletto non riporta come inviati. Numero e nome si
  confrontano esatti. La partita IVA si confronta su lettere e cifre, senza distinguere le
  maiuscole, perché FIC potrebbe salvarla in un'altra forma. Il prefisso del paese qui conta:
  `FR123` riletto come `123` si segnala. Si segnala anche una partita IVA che doveva cambiare
  ed è rimasta identica a prima;
- dati del vecchio fornitore rimasti sul documento;
- ogni altro campo diverso da prima: tipo, importi, data, descrizione, categoria, centro di
  costo, righe, rate (senza contare gli `id` delle rate e `updated_at`);
- allegato presente prima e assente dopo;
- il paese, se la richiesta non lo portava: FIC mette "Italia", sbagliato per un fornitore estero;
- un altro ricevuto dello stesso tipo con stesso numero e stesso fornitore, con id e data:
  può essere una doppia registrazione. La ricerca parte dopo ogni scrittura, anche se cambia
  solo il fornitore, purché il documento abbia un numero. Numero e fornitore sono quelli
  riletti, o quelli inviati se la rilettura fallisce. Si cerca con
  `q=invoice_number = '…'`, il fornitore si confronta qui con le regole di sopra. Il documento
  appena corretto si esclude per `id`, perché la ricerca trova anche lui;
- ricerca dei doppioni non riuscita, o saltata perché il numero contiene un apostrofo, `\` o,
  se era già sul documento, caratteri di controllo. La sintassi di `q` non dice come scriverli,
  e un numero non deve poter cambiare il filtro.

Dopo il PUT un errore di rilettura o di ricerca non diventa mai un fallimento: la scrittura
c'è stata, la risposta resta `success: true` e lo dice nel `warning`. Se fallisce la rilettura
non esiste un valore riletto: ogni voce di `changes` porta `old` e `requested`, il valore
inviato, senza `new`.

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
  Un'`entity` con `id` e una partita IVA in più non ha modificato la scheda in anagrafica
  (prova vera).
- **`entity` sostituita o fusa.** Non è documentato. Nella prova vera è stata sostituita, tranne
  `id`, che resta se non si invia. L'SDK toglie i valori nulli, ma `id: 0` passa e lo azzera.

## Lettura preliminare, prima del codice

In sola lettura, con le credenziali nell'ambiente dell'utente, su due documenti scelti da lui:

- uno arrivato dallo SDI: `e_invoice` deve essere vero;
- uno inserito a mano: `e_invoice` deve essere `false` esplicito. L'SDK toglie i campi assenti o
  nulli: se qui manca, il tool rifiuterebbe proprio i documenti per cui nasce, e la regola sui
  rifiuti si rivede.

Su entrambi si guarda anche se arriva `locked`. Si legge con l'SDK, perché
`get_received_document` non riporta quei due campi.

**Esito (2026-12-23).** Letto un campione di spese recenti, invece di due documenti scelti a
mano: elenco `detailed`, poi il dettaglio di una spesa per tipo.

- `e_invoice` è sempre esplicito, vero o falso, mai assente: la regola sui rifiuti resta.
- `locked` arriva sempre, `false` su tutto il campione. Come si presenta un documento bloccato
  non si è visto.
- `ei_reception_date` manca ovunque, anche dove `e_invoice` è vero: non serve a riconoscere un
  documento dello SDI. Che `e_invoice` vero voglia dire "arrivato dallo SDI" si basa sulla
  specifica ("Received document is an e-invoice"), non su un confronto con il pannello.

## Prova vera, prima del merge

Si esegue dal checkout del branch, con le credenziali FIC nell'ambiente dell'utente. Il
connettore della sessione non serve: usa la release installata, che non ha il nuovo tool, e
`CLAUDE.md` vieta di provarci le modifiche.

Una scrittura alla volta, ognuna confermata dall'utente, su documenti che sceglie lui:

1. solo il numero, su una spesa con righe, rata pagata e possibilmente un allegato;
2. un fornitore diverso, su una spesa il cui fornitore ha un `id`;
3. la partita IVA mancante su un fornitore con `id`, guardando poi la sua scheda in anagrafica.

L'esito va nella issue 8 e nel README, senza dati dei documenti. Se le righe si perdono o i
fornitori si fondono, il design si rivede prima del merge.

**Esito (2026-12-23).** Fatta su spese e fornitori finti, creati e cancellati ogni volta, invece
che su documenti veri: le spese adatte avevano già il fornitore giusto.

1. Solo il numero: riga e rata identiche, nessun `warning`.
2. Un altro fornitore: nome e partita IVA nuovi, indirizzo sparito. Riga, rata pagata con conto e
   allegato identici. Due sorprese: `id` è rimasto quello vecchio, e il paese è diventato "Italia".
   L'`id` conta: la bozza TD17 cerca il fornitore da lì. Provati `id: 0` e `id: null`: lo tolgono
   entrambi. Si usa `0`, perché `null` non passa dall'SDK.
3. La partita IVA mancante: `id` e indirizzo conservati, scheda in anagrafica invariata.

Non provati: codice fiscale del vecchio fornitore, più righe, più rate. Il tool corretto non è
stato rilanciato: la prova di `id: 0` ha inviato lo stesso `entity`.

## Test (solo mock)

Ogni test di scrittura controlla anche il corpo inviato, non solo la risposta.

- Solo numero: fornitore, rate e tipo inviati come salvati, righe non inviate.
- Ogni riga della tabella del fornitore, il documento con partita IVA e senza nome, i campi
  rimossi in risposta.
- Confronto delle partite IVA con spazi, minuscole, punteggiatura e prefisso (`DE123` con `123` e
  con `FR123`); confronto dei nomi con maiuscole e punteggiatura.
- `passive_credit_note` conserva il tipo; rata pagata conserva stato, data e conto; una rata
  `reversed` resta tale.
- Rifiuti senza scrittura: nessun campo, valore vuoto o con caratteri di controllo in ognuno dei
  tre campi, `e_invoice` vero o assente, `locked`.
- `e_invoice: false` esplicito, con `locked` assente: la scrittura parte.
- Valori uguali: nessuna scrittura. `SRL` corretto in `S.r.l.`: la scrittura parte.
- PUT che fallisce (`ApiException`): errore, nessuna rilettura.
- Doppioni: segnalato anche se cambia solo il fornitore; il documento stesso non viene
  segnalato; con apostrofo, `\` o caratteri di controllo nel numero la ricerca non parte.
- `warning`: righe sparite, importo cambiato, vecchio fornitore rimasto, allegato perso,
  doppione, ricerca fallita.
- Partita IVA riletta in un'altra forma (maiuscole, spazi), o ripassata uguale a quella salvata:
  nessun `warning`. Prefisso del paese perso (`FR123` riletto `123`): `warning`. Doveva cambiare,
  anche solo nella forma, ed è rimasta identica: `warning`.
- Rilettura fallita: `success: true`, `warning`, `requested` al posto di `new`.

## File toccati

`server.py`, `manifest.json`, `README.md` (tabella, conteggio dei tool, sezione sui
ricevuti), `CHANGELOG.md`, `tests/test_tools_received.py` (nuovo), più i file di versione
scritti da `./scripts/bump.sh minor`. Sono in buona parte quelli della issue 20: il codice
parte solo quando l'utente conferma che quella non è in corso.
