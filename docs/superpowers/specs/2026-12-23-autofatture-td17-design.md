# Autofatture TD17: dalla spesa alla copia registrata

Issue: <https://github.com/CTMobi/fattureincloud-mcp/issues/20>

Stato: approvato il 2026-12-23 con il merge della PR 21.

I riferimenti `file:riga` sono al commit `4388dd3`.

## Perché

Ogni acquisto di servizi da un fornitore estero richiede un TD17 inviato allo SDI.
Oggi il server registra la spesa (`create_received_document`) ma non crea il TD17, che
va inserito a mano nel pannello FattureInCloud (FIC).

La issue chiede un tool che crei la bozza. La bozza da sola lascia scoperto il resto
del giro:

1. **Prima dell'invio** nessuno controlla l'XML, e un TD17 inviato non si annulla.
2. **Dopo uno scarto SDI** il documento è bloccato. FIC lo segna `discarded`, ma
   `send_to_sdi` (`server.py:1911`) lo rifiuta come "già inviato" e
   `get_invoice_status` (`server.py:1928`) non riporta il motivo.
3. **Dopo l'invio** la copia passiva arriva tra i documenti in attesa e va registrata
   a mano, con categoria e centro di costo.

## Obiettivi

- Portare un acquisto estero dalla spesa alla copia passiva registrata senza aprire
  il pannello, salvo i casi elencati nei limiti. Vale anche per le note di credito dei
  fornitori esteri.
- Ogni passo è una chiamata separata, su un documento solo.
- Nessun TD17 parte con un XML che FIC giudica non valido, con un altro codice o senza
  il riferimento alla fattura originale.

## Non obiettivi

- Decidere quali acquisti richiedono un TD17, il cambio valuta, la data da usare: sono
  scelte contabili, il tool usa ciò che riceve.
- TD16, TD18, TD19 e gli altri codici. Il codice è una costante, `TD17`.
- Creare un TD17 senza una spesa già registrata. È più stretto della issue, che
  ammetteva fornitore e importi passati a mano: la spesa si registra comunque, e leggerla
  evita di ricopiare importi. Vale anche per una fattura saldata per intero con un credito,
  che non genera addebiti: prima si registra la spesa con `create_received_document`,
  `paid_date` e un `payment_account` dedicato ai crediti, creato dal pannello. Così resta
  tracciata e non compare come debito; senza conto FattureInCloud la lascia da pagare.
  L'importo da registrare è una scelta contabile, di solito quello della fattura; se è
  diverso dall'imponibile, si passa `amount_net` a `create_self_invoice`.
- Correggere numero o fornitore di una spesa già registrata: è la issue 22, un tool a sé.
- Tool per l'anagrafica fornitori.
- Operazioni su liste di documenti.

## Da evitare

- Un invio allo SDI come effetto collaterale di un altro tool.
- Una copia passiva creata da noi oltre a quella che arriva dallo SDI.
- Due TD17 per la stessa fattura.

## Approcci considerati

- **Un tool per passo** (scelto): creazione, invio, stato e registrazione restano
  separati. Un errore tocca un solo documento, e invio, stato e registrazione servono
  anche per le fatture normali e le altre spese. Costo: circa 300 chiamate per 100
  acquisti, con una conferma per ogni invio.
- **Tool a blocchi**: liste di documenti in una chiamata. Meno chiamate, ma un solo sì
  invia molti documenti irreversibili e vanno gestiti gli esiti parziali. Se le
  conferme pesano, una lista su `send_to_sdi` si aggiunge dopo.
- **Un tool unico per pratica** che esegue il passo successivo: scartato. Lo stesso
  comando a volte crea una bozza e a volte invia, quindi non si sa cosa si conferma.

La spec del 2026-05-20 sul branch `feat/self-invoice` è superata da questa. Creava la
passiva insieme alla bozza, duplicando quella che arriva dallo SDI, e si aspettava che
fosse FIC a scegliere il codice TD, mentre la documentazione lo mette in `ei_raw`.

## Passo 0: leggere due autofatture vere

La spec OpenAPI conferma che TD17 va su `self_supplier_invoice` (tabella
`documents_type_info`). Il resto non è documentato, quindi si leggono due autofatture
già inviate dal pannello, una normale e una con importo negativo, con uno script usa e
getta che fa solo `GET`, in HTTP diretto perché l'SDK scarta i campi che non conosce. Lo
esegue chi ha il token, nel proprio terminale. Lo script non finisce nel repository.

Letto il 2026-12-23:

| Cosa si legge | Cosa decide | Esito |
| --- | --- | --- |
| `numeration` | il default della serie | `Autofattura` sulla più recente; nel 2025 la serie aveva un altro nome, quindi si legge e non si fissa |
| `ei_data`, `ei_raw`, XML | dove va il riferimento alla fattura originale | **ipotesi caduta**: sta in `ei_raw`, `FatturaElettronicaBody.DatiGenerali.DatiFattureCollegate[]`, con `IdDocumento` e `Data`. `ei_data.invoice_number` e `invoice_date` sono vuoti. Nell'XML è `DatiFattureCollegate` |
| elenco con `fieldset=detailed` | se il controllo dei duplicati può leggere il riferimento | sì: ogni autofattura letta riporta `ei_raw` con numero e data, anche se creata dal pannello |
| XML dell'autofattura negativa | se basta il segno su `net_price` | sì: `PrezzoUnitario`, `PrezzoTotale`, `ImponibileImporto` e `Imposta` sono negativi |
| `entity.ei_code` | il codice destinatario | **ipotesi caduta**: `M5UXCR1`, il codice pubblico di Fatture in Cloud. Chi riceve un TD17 è l'azienda stessa, non il fornitore |
| `ei_data.payment_method` | il metodo di pagamento | `MP05` sulla più recente, `MP08` su quella del 2025: si usa `MP05` |
| `RegimeFiscale` nell'XML e in `ei_raw` | il regime del cedente, che qui è il fornitore estero | `RF01` |
| `entity.id` | in quale anagrafica sta il fornitore | anagrafica fornitori, stesso nome; tra i clienti quell'id non c'è |
| `entity` di una spesa creata dal server | se porta l'id del fornitore | no |
| content type dell'XML | se l'SDK sa scaricarlo | `text/xml`: sì |

FIC conserva `ei_raw` anche sulle bozze create via API: lo ha mostrato la prova dal vivo del
2026-12-23, sia nel dettaglio sia nell'elenco. Da lì dipendono `send_to_sdi` e il controllo
dei duplicati sui TD17 del tool. Nella stessa prova serie, codice, regime, codice
destinatario, metodo, stato della rata, aliquota e id del fornitore coincidono con quelli
delle autofatture del pannello.

## Parte 1 (prima PR): bozza, invio, scarti

### `create_self_invoice` (nuovo)

Crea una bozza TD17 da una spesa o da una nota di credito ricevuta. Non invia mai.
Annotazione `_ann()`, come `create_invoice`.

| Argomento | Obbligatorio | Note |
| --- | --- | --- |
| `received_document_id` | sì | la spesa o la nota di credito da integrare |
| `date` | sì | data del TD17. Nessun default: decide il periodo IVA |
| `original_invoice_number` | no | default: il numero sulla spesa. Se passato, vince |
| `original_invoice_date` | solo con `original_invoice_number` | altrimenti è la data della spesa |
| `amount_net` | no | imponibile in euro, positivo. Default: il netto della spesa (sotto) |
| `vat_rate` / `vat_id` | no | default 22, risolti come nelle altre righe. Se l'anagrafica ha più aliquote al 22% e nessuna predefinita, vale quella del TD17 più recente al 22%; la risposta riporta `vat_id` |
| `description` | no | default: "integrazione/autofattura per acquisto servizi dall'estero" |
| `numeration` | no | default: la serie dell'autofattura più recente. Stringa vuota: la serie predefinita di FIC |
| `supplier_id` | no | serve solo quando il fornitore non si risolve da solo |

**Rifiuti, tutti prima di qualsiasi scrittura:**

- il documento non è `expense` né `passive_credit_note`, ha netto zero, ha IVA diversa da
  zero (non è reverse charge) o non è in euro (il tool non converte);
- `amount_net` passato è zero o negativo: il segno lo dà il documento;
- la spesa non ha un numero fattura e `original_invoice_number` manca. Il numero va
  recuperato dalla fattura del fornitore: il tool non lo inventa e non usa l'id della
  transazione. Insieme al numero serve la data, perché quella della spesa può essere il
  giorno dell'addebito;
- `date` è nel futuro o precede la data della fattura originale;
- il fornitore non si trova, è ambiguo, o è incompleto (sotto);
- il fornitore è italiano: lo SDI scarta il TD17 con l'errore 00473, e dopo lo scarto il
  documento si corregge solo dal pannello;
- nessuna autofattura precedente da cui prendere la serie, e `numeration` manca;
- esiste già un'autofattura per la stessa fattura (sotto).

**Fornitore.** Le spese create dal server portano il nome e a volte la partita IVA, ma lo
SDI vuole indirizzo e paese. I dati si leggono dall'anagrafica fornitori: per
`supplier_id` se passato, poi per l'id sulla spesa, per partita IVA, infine per nome
identico. Un nome identico con un'altra partita IVA è un'altra azienda e non vale. Zero o
più risultati: rifiuto con i candidati (id e nome). Se mancano paese,
indirizzo o città, rifiuto con l'elenco dei campi da completare nel pannello. Si legge
sempre dal vivo, senza cache: l'utente corregge l'anagrafica e riprova subito.

**Duplicati.** Si leggono con `_all_pages` le autofatture emesse
(`self_supplier_invoice`) dal 1° gennaio dell'anno precedente a quello della fattura
originale. Un TD17 non precede la fattura che integra, quindi la lettura è completa e non
cresce negli anni. Il filtro è quello per data che il server usa già.

- Un'autofattura può collegare più fatture: conta come duplicato se una qualsiasi coincide.
- È un duplicato se coincidono numero originale, fornitore e segno dell'imponibile, e le
  due date originali distano meno di 180 giorni. Il segno distingue una fattura da una
  nota di credito che, in una serie separata, porta lo stesso numero. Due fatture con lo
  stesso numero in anni consecutivi, di un fornitore che ricomincia la numerazione a
  gennaio, distano circa un anno. La data della fattura e quella dell'addebito distano
  pochi giorni, anche a cavallo di fine anno: un confronto per anno le tratterebbe come
  due fatture diverse.
- Il fornitore è lo stesso se coincide uno tra id, partita IVA e nome. Numero e nome si
  confrontano senza spazi ai bordi e maiuscole.
- Se l'autofattura trovata non riporta la data originale, conta come duplicato. Nel dubbio
  si rifiuta: un falso allarme si risolve nel pannello, un doppio invio no.
- Per lo stesso motivo conta come duplicato possibile un'autofattura dello stesso fornitore
  senza alcun riferimento leggibile, se la sua data non precede quella della fattura. Il
  rifiuto lo dice, e una corrispondenza certa ha la precedenza.
- Il rifiuto riporta id, numero, data ed `ei_status` di quella trovata. Se è `discarded`,
  dice di correggerla nel pannello e reinviarla con `send_to_sdi`.
- Se l'elenco supera comunque il tetto di pagine, rifiuto: un controllo parziale non basta
  per un documento irreversibile. Il messaggio dice di creare il TD17 dal pannello.
- Due chiamate in parallelo superano entrambe il controllo: la descrizione del tool dice
  di non farne sulla stessa spesa.

La stessa lettura dà la serie di default.

**Imponibile.** È quello della fattura del fornitore, e una spesa registrata dall'estratto
della carta può averne uno diverso: l'addebito è più basso se la fattura è pagata in parte
con un credito, e può comprendere la commissione di cambio se è in valuta estera.
`amount_net` serve a questi casi. Quale importo usare è una scelta contabile: il tool
prende quello che riceve e non converte valute.

Se è diverso dal netto della spesa, la risposta riporta entrambi gli importi e la
differenza in `nota_importo`, lo stesso campo di `set_payment`. Non è un `warning`: qui
`warning` vuol dire "non inviare", mentre questa differenza l'ha chiesta chi chiama. La
spesa resta con l'importo registrato.

**Note di credito e importi negativi.** La nota di credito di un fornitore estero si
integra con un altro TD17 a importi negativi, non con un TD04: lo dice la guida
dell'Agenzia delle Entrate citata nella issue.

- Da un `expense` l'imponibile ha il segno del netto registrato. Da una
  `passive_credit_note` è sempre negativo, `-abs(importo)`. Le note ricevute lette sul conto
  hanno importi positivi; `-abs` dà comunque il segno giusto se una fosse negativa.
- Il segno va su `net_price`, con quantità 1. La rata è negativa e `reversed`, e `type`
  resta `self_supplier_invoice`, mai `credit_note`. È la forma dell'autofattura negativa
  del pannello.
- Il riferimento originale è la nota del fornitore, con il suo numero e la sua data, non la
  fattura che riduce.
- La risposta riporta gli importi con il segno. Se sono negativi aggiunge una `nota`: il
  TD17 riduce un acquisto, non ne registra uno.

Una nota estera si registra come `passive_credit_note`, con importo positivo. Il tool
accetta anche un `expense` negativo già presente su FIC, per esempio una fattura con totale
negativo registrata dal pannello. Che FIC accetti di crearne uno con
`create_received_document` non è verificato.

**Corpo.** `type: self_supplier_invoice`, `e_invoice: true`, il fornitore come `entity`,
una riga con quantità 1 e l'imponibile con il segno descritto sopra, `ei_raw` con
`TipoDocumento: "TD17"`, il `RegimeFiscale` letto al passo 0 e il riferimento alla fattura
originale in `DatiFattureCollegate`, come sulle autofatture del pannello. Una rata unica con stato
`reversed`, come sulle autofatture del pannello, scadenza pari a `date`, e
`options.fix_payments`. `number` non si invia: lo assegna FIC.

**Dopo la creazione** il tool controlla ciò che FIC ha salvato:

1. verifica l'XML con `verify_e_invoice_xml`;
2. scarica l'XML e legge `TipoDocumento`, il riferimento alla fattura originale e
   l'imponibile con il segno. La verifica di FIC guarda il formato: un TD01 al posto di un
   TD17, o una riduzione con importo positivo, la passerebbe.

Entrambe le chiamate hanno un limite di 15 secondi per tentativo (l'SDK ne fa quattro e di
suo non ne ha): senza, una rete ferma non farebbe mai arrivare l'id della bozza.

La risposta riporta id, numero, serie, data, fornitore, netto, IVA, totale,
`ei_status`, riferimento originale, esito della verifica con gli errori, codice TD
letto dall'XML. Se l'XML non è valido, o codice, riferimento, imponibile o IVA (oltre un
centesimo di arrotondamento) non sono quelli attesi, `warning` dice di non inviare e di eliminare la bozza con `delete_invoice`. È
l'unico punto in cui il riferimento si confronta con quello richiesto: il valore atteso non
si salva da nessuna parte.

Una volta creata la bozza la risposta è sempre `success: true` con l'id, anche se un
controllo successivo fallisce per rete: dire "errore" porterebbe a crearne un'altra.
In quel caso l'esito della verifica è `null` e `warning` lo spiega.

### `send_to_sdi` (modificato)

- Stati da cui si può inviare: nessuno, `not_sent`, `rejected` (come oggi), più
  `discarded` ed `error`, che la spec OpenAPI descrive come da reinviare. Gli altri
  restano rifiutati.
- Prima di inviare chiama `verify_e_invoice_xml`. XML non valido: rifiuto con gli
  errori. Verifica non riuscita per altri motivi: rifiuto con invito a riprovare. In
  entrambi i casi non parte nulla.
- Vale per tutti i documenti, non solo per i TD17. È un cambio di comportamento: se la
  verifica non risponde, nessuna fattura parte. Va nel CHANGELOG come `CHANGE:` e nella
  descrizione del tool, che distingue un XML da correggere da una verifica da riprovare.
- Per `self_supplier_invoice` rilegge anche codice e riferimento dall'XML e li confronta
  con quelli salvati sul documento, che stanno entrambi in `ei_raw`: `TipoDocumento` e
  `DatiFattureCollegate`. Se il documento li riporta e l'XML non coincide,
  rifiuto. Prende le differenze tra XML e documento, non un riferimento già sbagliato sul
  documento (nei limiti).
- Rifiuta comunque un codice che non è di autofattura, anche se è quello salvato: FIC
  ammette su questo tipo pure TD01, TD04 o TD24. Un TD01 qui è un TD17 a cui manca
  `ei_raw`, e una nota di credito estera è un TD17 negativo, non un TD04. Passano TD16,
  TD17, TD18, TD19, TD20, TD22, TD23, TD28 e TD29; gli altri si inviano dal pannello. Il
  TD21 è fuori perché lì il cedente siamo noi: con un fornitore è lo scarto SDI 00472.
- Rifiuta un TD17 senza riferimento alla fattura originale.
- Rifiuta un TD17, TD18, TD19 o TD28 con un cedente italiano nell'XML (`IdPaese` `IT`,
  errore SDI 00473), anche se creato dal pannello.
- Un'autofattura del pannello con un altro di questi codici e senza `ei_raw` passa: non c'è un valore
  atteso da confrontare. Sulle bozze del tool il controllo regge, perché FIC conserva
  `ei_raw` (passo 0).

### `get_invoice_status` (modificato)

- La mappa degli stati copre i 14 valori della spec OpenAPI (oggi mancano tra gli altri
  `discarded`, `error` e `processing`). `sent` diventa "Inviata allo SDI": le
  autofatture restano in questo stato, "in attesa di risposta" è fuorviante.
- Con `discarded`, `rejected` ed `error` aggiunge `rejection_reason` (codice, motivo,
  soluzione, data) da `get_e_invoice_rejection_reason`. Se FIC non ha un motivo (404) il
  campo è `null`, senza `warning`: un documento in `error` può non essere mai arrivato allo
  SDI. Se la lettura fallisce per altro, lo stato si riporta comunque, con un `warning`.

### Modifiche collegate

- `get_invoice` riporta `numeration`, `ei_data` ed `ei_raw` quando ci sono.
- `list_invoices` documenta `self_supplier_invoice` tra i tipi e riporta `numeration`.
- `self_supplier_invoice` e `self_invoice` entrano in `_NOT_RECEIVABLE_TYPES`
  (`server.py:245`): oggi le autofatture risultano da incassare o da pagare.
- `update_document` e `set_payment` rifiutano `self_supplier_invoice`: riscrivono il
  documento senza `ei_raw`, e non è verificato che FIC lo conservi (issue 8). Una bozza
  sbagliata si elimina con `delete_invoice` e si ricrea. Un'autofattura non si incassa.
- `set_payment` rifiuta anche i ricevuti `self_invoice`. Oggi sui ricevuti non guarda il
  tipo, quindi può portare una rata `reversed` a `paid` e registrare un pagamento mai
  avvenuto. `_NOT_RECEIVABLE_TYPES` corregge i riepiloghi, non questa scrittura.
- La descrizione di `create_received_document` dice che `self_invoice` non genera un
  TD17 e rimanda al nuovo tool.
- Il README elenca i permessi del token: `issued_documents.self_invoices:a` per creare
  le autofatture ed `entity.suppliers:r` per leggere i fornitori, che oggi il server non
  usa.

## Parte 2 (seconda PR): registrare la copia passiva

Si pianifica dopo la parte 1. Serve la copia in attesa di un TD17 vero, che arriva solo
dopo il primo invio. Su quella copia si leggono i campi reali (tipo, quale delle due date
è quella del documento, numero) e si prova una registrazione con uno script usa e getta,
confermata dall'utente. L'esito dice se con `pending_id` FIC compila da sé i campi non
inviati e se il documento sparisce dall'elenco. Se li compila, il tool invia solo ciò che
l'utente passa più la rata descritta sotto.

### `list_pending_documents` (nuovo, sola lettura)

Elenca i documenti arrivati dallo SDI e non ancora registrati (`type=agyo`), una pagina
alla volta con la forma degli altri elenchi (`count`, `page`, `pages`, `truncated`,
`documents`). Per ogni documento: id, data, fornitore, tipo, netto, IVA, totale, oggetto,
nome file, eventuale errore di importazione. Comprende le fatture passive normali.

### `create_received_document` (modificato)

- Nuovo argomento `pending_id`. Il tool legge il documento in attesa e ne prende tipo,
  fornitore, data e importi. Per tipo, fornitore e data gli argomenti passati vincono.
- Gli importi vengono solo dal documento dello SDI: `amount_net` o `amount_vat` insieme a
  `pending_id` sono rifiutati, anche se il valore è lo stesso, perché con importi diversi
  le scadenze copiate non tornerebbero più. Se il documento in attesa non riporta gli
  importi, rifiuto: si registra dal pannello. La copia di un TD17 negativo è negativa anche
  lei, e il segno si conserva.
- `supplier_name` e `amount_net` restano obbligatori solo senza `pending_id`. Il vincolo
  passa dallo schema al codice, che già li valida.
- Il tipo si legge dal JSON e non dal modello SDK, che senza valore mette `expense`: una
  copia di TD17 registrata come spesa conterebbe il costo due volte. Se manca, il tool
  chiede `type`.
- Per `self_invoice` la rata nasce `reversed`, come sulle copie registrate dal pannello,
  e `paid_date` è rifiutato: non c'è nulla da pagare.
- Per le altre fatture si copiano le scadenze del documento in attesa. `due_date` e
  `paid_date` cambiano solo date e stato di una rata unica e ne conservano l'importo:
  ricalcolarlo come netto più IVA (`server.py:2528`) perderebbe una ritenuta. Con più rate
  sono rifiutati: si registra il documento e si salda la rata con `set_payment`. Senza
  scadenze vale la rata unica di oggi.
- La risposta rilegge ciò che FIC ha salvato, come oggi.

## Limiti dichiarati

- Un TD17 `discarded` con dati sbagliati si gestisce solo dal pannello: `update_document`
  lo rifiuta, `delete_invoice` accetta solo documenti mai inviati (`server.py:1890`) e il
  controllo sui duplicati impedisce di ricrearlo. Qui si legge il motivo e, dopo la
  correzione, si reinvia.
- Se FIC altera il riferimento originale quando salva la bozza, lo segnala solo il
  `warning` di `create_self_invoice`. `send_to_sdi` non lo vede, perché l'XML nasce dallo
  stesso documento: una bozza con quel `warning` va eliminata, non inviata.
- I fornitori nuovi vanno completati una volta nell'anagrafica del pannello.
- Il numero fattura mancante si passa a `create_self_invoice`; sulla spesa resta vuoto
  finché non c'è `update_received_document` (issue 22). Lo stesso vale per una spesa
  registrata con il nome sbagliato: `supplier_id` corregge il TD17, non la spesa. Le due
  issue non dipendono l'una dall'altra.

## Verifica

- Test con mock, come gli altri: ogni rifiuto non scrive nulla; il corpo inviato; la
  verifica fallita dopo la creazione; l'invio bloccato con XML non valido, TD01 o senza
  riferimento; il reinvio di un `discarded`; il motivo dello scarto; la registrazione da
  `pending_id`.
- Regressione su `send_to_sdi`: una fattura normale valida parte ancora; con la verifica in
  5xx o in timeout non parte nulla.
- Duplicati, a parità di numero e fornitore: segno opposto ammesso; date vicine rifiutate,
  anche a cavallo di fine anno; date a un anno di distanza ammesse; 179 giorni rifiutato,
  180 ammesso; elenco troncato rifiutato.
- `send_to_sdi` su un'autofattura: XML con codice o riferimento diversi da quelli salvati,
  rifiutato; autofattura del pannello con un altro codice e senza `ei_raw`, inviata.
- `set_payment` su un ricevuto `self_invoice`: rifiutato, nessuna scrittura.
- Importi negativi: da `passive_credit_note` e da `expense` negativo, con segno su riga e
  rata e `type` mai `credit_note`; netto zero rifiutato; imponibile positivo nell'XML di una
  riduzione segnalato con `warning`.
- `amount_net` in `create_self_invoice`: assente, vale il netto della spesa; diverso,
  `nota_importo` con i due importi e nessun `warning`; su una nota di credito il TD17 resta
  negativo; zero o negativo rifiutato.
- `pending_id`: `amount_net` o `amount_vat` passati insieme, rifiutati; `paid_date` su una
  rata unica con ritenuta ne conserva l'importo; su più rate è rifiutato.
- Prova dal vivo prima di usarlo sulle altre: una bozza sola, su una spesa di importo
  piccolo, confrontata campo per campo con un'autofattura del pannello. Poi un invio, e
  si attende l'esito SDI. Alla prima nota di credito estera si ripete il confronto con
  l'autofattura negativa. Ogni scrittura la conferma l'utente.
- La prova della bozza si fa prima del merge, perché può cambiare `send_to_sdi`. Gira dal
  checkout, nel terminale di chi ha il token: il connettore FattureInCloud di una sessione
  esegue la release installata, non la modifica.
- Prova dal vivo fatta il 2026-12-27 con una spesa finta, come quella saldata con un
  credito: con `paid_date` e senza conto FIC la accetta, ma la lascia da pagare. Serve
  quindi un conto dedicato, creato dal pannello.

## Lasciato a chi implementa

Nomi degli helper, testo dei messaggi, struttura dei test, come leggere l'XML con la
libreria standard, forma esatta dell'errore 422 della verifica (la spec e la guida la
descrivono in modo diverso: va accettata in entrambe). Ogni PR segue la checklist di
`.claude/rules/tools.md` e porta il bump `minor`.
