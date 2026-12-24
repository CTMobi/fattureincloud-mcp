# Allegare la fattura originale ai documenti ricevuti

Design breve per la issue 28. Approvato il 2026-12-23. Basato su `main-ctmobi` a `6b8b492`; la parte su
`update_received_document` segue il design della issue 22.

## Perché

Quando si registra un acquisto estero, il PDF del fornitore è l'unico originale: non passa
dallo SDI e FattureInCloud non ne ha copia. Oggi si allega a mano dal pannello, dopo aver
registrato la spesa. L'utente vuole che registrazione e PDF siano un'operazione sola.

Come si usa:

> Registra questa spesa del fornitore estero, 100 euro, pagata ieri con carta, e allega
> `fattura-dicembre.pdf`.

## Obiettivi

- Registrare la spesa con il suo PDF in una sola chiamata.
- Aggiungere il PDF a una spesa già registrata.
- Dire se l'allegato c'è davvero, rileggendo il documento.

## Non obiettivi

- Togliere o scaricare un allegato, elencare i file della cartella, leggere il contenuto del PDF.
- Allegati sui documenti emessi e sugli F24, più file per documento, caricamenti in blocco.
- Usare un file trascinato nella chat. Il server riceve solo testo e legge dal disco del computer
  su cui gira: il PDF deve essere in una cartella.

## Da evitare anche se tutto il resto funziona

- Caricare su FIC un file che non c'entra con le fatture.
- Registrare due volte la stessa spesa perché l'allegato non è riuscito.
- Perdere un originale già allegato, o l'XML di una fattura elettronica.

## Approcci considerati

Il percorso del file arriva da una chiamata del modello. Un'istruzione malevola letta in una mail o
in una pagina potrebbe quindi indicare un file qualunque del disco.

- **Una cartella scelta nelle impostazioni, sottocartelle comprese** (proposta). La funzione è
  spenta finché la cartella non è impostata. Con una cartella sola basta il nome del file.
- **Un elenco di cartelle**, come propone la issue: scartato. Claude Desktop non inserisce un
  elenco in una variabile d'ambiente: lascia il testo `${user_config...}` (verificato nel codice
  della versione installata). Servirebbero gli argomenti di avvio, quindi due modi di configurare,
  e un nome di file senza percorso diventerebbe ambiguo.
- **Nessuna cartella, solo controllo del tipo di file e conferma in chat**: scartato. Ogni PDF del
  disco resterebbe raggiungibile.

L'utente ha descritto il risultato e non ha scelto tra le strade: la cartella unica è una proposta
di chi scrive, da confermare con questo documento.

## Configurazione

Nuova voce `user_config` di tipo `directory`, facoltativa, passata come `FIC_ATTACHMENTS_DIR`. Chi non
usa Claude Desktop imposta la variabile d'ambiente. `~` si espande, come per `FIC_CACHE_DIR`.

La funzione è spenta se il valore è vuoto o, dopo aver espanso `~`, non è un percorso assoluto. Il
secondo caso copre anche il testo `${user_config...}`, che Claude Desktop può lasciare quando il campo
non è compilato.

## Argomenti

| Tool | Argomento | Note |
| --- | --- | --- |
| `create_received_document` | `attachment_path` | nome del file nella cartella, percorso relativo a essa o percorso assoluto |
| `update_received_document` | `attachment_path` | da solo, o insieme a numero e fornitore |
| `update_received_document` | `replace_attachment` | `true` per sostituire l'allegato presente; senza `attachment_path` è un errore |

Senza `attachment_path` la richiesta a FIC resta identica a oggi. Le descrizioni dei tool dicono di
riportare all'utente il nome del file quando si chiede la conferma.

## Controlli sul file

Tutti prima di qualsiasi chiamata a FIC, in quest'ordine:

1. la cartella è impostata ed esiste;
2. il percorso resta dentro la cartella: si risolvono entrambi con `Path.resolve()` e si confrontano
   con `is_relative_to`, non come stringhe, altrimenti `Fatture-old` passerebbe per `Fatture`. `..` e i
   collegamenti simbolici non portano fuori. Un `~` iniziale si espande prima del confronto. Prima ancora
   si guarda il solo testo del percorso, e se è fuori non si tocca il disco: su Windows risolvere
   `\\host\cartella` apre già una connessione a quell'host con le credenziali dell'utente;
3. l'estensione del file risolto è tra quelle dell'API: `.png .jpg .gif .pdf .zip .xls .xlsx .doc
   .docx`, maiuscole comprese;
4. è un file normale, non vuoto e non oltre 20 MB. Il limite di FIC non è documentato: questo evita
   solo di leggere in memoria un file enorme per errore;
5. un `.pdf` contiene `%PDF` nei primi 1024 byte, perché alcuni programmi scrivono qualcosa prima.

Il file risolto si apre una volta sola, dopo aver visto che è un file normale: aprire una pipe
bloccherebbe il server. Si leggono al massimo 20 MB più un byte. Dimensione e contenuto si controllano
su quei byte, che sono anche quelli inviati, quindi il limite vale anche se il file cresce. Chi potesse
scambiare un collegamento tra controllo e apertura ha già accesso al disco: quel caso non si copre. Lo
stesso vale, su Windows, per un collegamento già nella cartella che porta a un altro computer: il file si
rifiuta, ma per scoprirlo il sistema si collega a quel computer.

Un percorso fuori dalla cartella riceve sempre lo stesso rifiuto, che il file esista o no. Nessun
messaggio riporta il percorso della cartella o il testo di un errore di lettura: il dettaglio va su
stderr, come per gli altri errori locali.

## Flusso

**Creazione:** controlli sul file, validazione degli argomenti di oggi, caricamento, creazione con
`attachment_token`, rilettura. I controlli sul file vengono per primi perché la validazione può già
chiamare FIC, quando la cache dei centri di costo o dei conti è vuota.

**Correzione:** controlli sul file, lettura del documento, rifiuti della issue 22, controllo
dell'allegato presente, caricamento, seconda lettura, PUT della issue 22 con in più `attachment_token`,
rilettura.

- Il file si legge nel nostro codice e si passa all'SDK come `(nome, contenuto)`. Il nome è quello del file
  risolto, lo stesso di cui si è controllata l'estensione. Con il solo contenuto
  l'SDK manda un nome senza estensione, e FIC può rispondere 422 "Extension not valid"
  ([discussione 120](https://github.com/fattureincloud/api/discussions/120), sugli emessi).
- Il caricamento può durare fino a un minuto e gira in un thread a parte. Se il client annulla la chiamata, il
  server si ferma lì e non scrive nulla: altrimenti la spesa nascerebbe comunque, e un nuovo tentativo la
  registrerebbe due volte.
- In correzione il PUT rimanda le rate lette prima. Se dopo il caricamento il documento non è più quello di
  prima, si rifiuta senza scrivere. Un file sostituito da altri si riconosce da `updated_at`: l'indirizzo
  dell'allegato è temporaneo e può cambiare da solo. Resta scoperto l'istante tra la seconda lettura e il PUT, come per ogni
  altra correzione: l'API non offre una scrittura condizionata.
- Caricamento fallito, o risposta senza token: errore che dice che nulla è stato creato o modificato.
- Caricamento riuscito ma scrittura fallita: errore, senza un secondo tentativo del server. Il file resta
  su FIC senza un documento, e l'API non offre un modo per toglierlo.
  - In creazione, un errore 4xx vuol dire che la spesa non è stata creata. Con ogni altro errore (5xx,
    rete) non si sa: il messaggio dice di cercarla con `list_received_documents` prima di riprovare.
  - In correzione riprovare non fa danni: se l'allegato era arrivato, il tool lo trova e rifiuta.
- Ogni scrittura carica il file di nuovo, quindi durata e riuso del token non contano.
- `attachment_path` conta come modifica: la correzione parte anche se numero e fornitore non cambiano.

### Allegato già presente

Rifiuto, salvo `replace_attachment: true`. La sostituzione serve anche a rimediare a un file
sbagliato. Il vecchio file non si recupera da questo server, e la descrizione lo dice.

Con `replace_attachment: true` su un documento senza allegato, il file si allega e basta: il risultato è
quello richiesto e non c'è nulla da perdere.

### Documenti arrivati dallo SDI

Rifiuto sempre, anche con `replace_attachment`, con la regola della issue 22 su `e_invoice`. Su quei
documenti l'allegato è l'XML della fattura elettronica
([discussione 231](https://github.com/fattureincloud/api/discussions/231)): un PDF potrebbe
prenderne il posto.

## Risposta

Solo quando c'è `attachment_path`:

- `attachment`: `true` o `false` dalla rilettura, `null` se la rilettura è fallita;
- `attachment_name`: il nome del file inviato, cioè di quello risolto.

`attachment_url` si legge dal modello dell'SDK, perché `to_dict()` lo scarta (verificato sulla 2.1.5). È
temporaneo e non si riporta mai.

Dopo la scrittura nulla diventa un fallimento: la risposta resta `success: true` con un `warning`, che si
aggiunge a quelli già previsti, se:

- l'allegato manca. Il testo dice di non registrare di nuovo la spesa e di riprovare con
  `update_received_document`;
- la rilettura è fallita;
- il documento aveva già un allegato e dopo la sostituzione l'indirizzo è identico: può essere rimasto il
  vecchio file.

## Prova vera, prima del merge

La esegue l'utente nel suo terminale, dal checkout del ramo, su una sola spesa inserita a mano, con righe
e rata pagata e senza allegato. Una scrittura alla volta, ognuna confermata:

1. allegare un PDF. Si guarda se righe, rata, data e importi restano uguali (issue 8) e se il PDF si apre
   dal pannello;
2. sostituirlo con un altro PDF. Si guarda se nel pannello resta solo il secondo, e se l'indirizzo cambia
   tra due letture senza modifiche e dopo la sostituzione.

Se l'indirizzo non permette di riconoscere una sostituzione, l'ultimo `warning` si toglie. Se il nuovo file
non sostituisce il vecchio, `replace_attachment` si rivede prima del merge. La dimensione massima di FIC
non si prova: oltre il suo limite la risposta riporta l'errore dell'API. L'esito va nelle issue 8 e 28,
senza dati del documento.

## Test (solo mock)

- Creazione e correzione con un file valido: un solo caricamento, con nome e contenuto; token nel corpo.
- Nome semplice, percorso relativo e assoluto dentro la cartella: stesso file.
- Funzione spenta (valore vuoto, `${user_config...}`, percorso relativo) e cartella inesistente: rifiuto.
- Rifiuti senza alcuna chiamata a FIC: file mancante, cartella al posto del file, file vuoto, troppo
  grande, estensione non accettata, finto PDF, `..`, percorso assoluto esterno, cartella vicina con lo
  stesso inizio (`Fatture-old`), collegamento verso l'esterno, collegamento `.pdf` a un `.txt` interno.
- File non valido insieme a `cost_center` e `payment_account`, con la cache vuota: rifiuto senza leggere le
  anagrafiche.
- Cartella configurata che è un collegamento simbolico o che comincia con `~`, e `attachment_path` che
  comincia con `~`: file accettato.
- Collegamento `fattura.pdf` a un altro PDF interno: a FIC e in `attachment_name` va il nome di quest'ultimo.
- Fuori dalla cartella: stesso messaggio per un file che esiste e per uno che non esiste. Nessun messaggio
  contiene il percorso della cartella.
- Caricamento fallito o senza token: nessuna creazione, nessuna modifica.
- Caricamento riuscito e scrittura fallita: errore, una sola scrittura tentata. In creazione il messaggio
  distingue un 4xx da un 5xx o da un errore di rete.
- Chiamata annullata durante il caricamento: nessuna creazione, nessuna modifica.
- Rate o allegato cambiati da altri durante il caricamento: rifiuto, nessuna modifica.
- Allegato presente: rifiuto senza `replace_attachment`, sostituzione con. `replace_attachment` senza
  `attachment_path`: rifiuto. `replace_attachment` senza un allegato presente: allega, nessun `warning`.
- `e_invoice` vero o assente: rifiuto anche con `replace_attachment`, senza caricamento.
- Solo l'allegato, con numero e fornitore invariati: il PUT parte con tipo, fornitore e rate salvati.
- Allegato assente dopo la scrittura, rilettura fallita, indirizzo identico dopo la sostituzione:
  `success: true` con `warning`.
- Senza `attachment_path`: corpo identico a oggi, nessun caricamento, nessuna rilettura in più.

## File toccati

`server.py`, `manifest.json` (nuova impostazione e descrizioni), `server.json`, `.env.example`, `README.md`,
`docs/PRIVACY.md` (il server legge file da quella cartella e li invia a FIC), `CHANGELOG.md`, un nuovo
`tests/test_tools_attachments.py`, più i file di versione scritti da `./scripts/bump.sh minor`.

Il codice parte dopo il merge della PR della issue 22, che tocca gli stessi file.
