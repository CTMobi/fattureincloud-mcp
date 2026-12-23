# Allegare la fattura originale ai documenti ricevuti

Design breve per la issue 28. Da approvare. Basato su `main-ctmobi` a `6b8b492`; la parte su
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

La funzione è spenta se il valore è vuoto o non è un percorso assoluto. Il secondo caso copre anche il
testo `${user_config...}`, che Claude Desktop può lasciare quando il campo non è compilato.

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
2. il percorso risolto con `Path.resolve()` resta dentro la cartella risolta: `..` e i collegamenti
   simbolici non portano fuori;
3. l'estensione del file risolto è tra quelle dell'API: `.png .jpg .gif .pdf .zip .xls .xlsx .doc
   .docx`, maiuscole comprese;
4. è un file normale, non vuoto e non oltre 20 MB. Il limite di FIC non è documentato: questo evita
   solo di leggere in memoria un file enorme per errore;
5. un `.pdf` contiene `%PDF` nei primi 1024 byte, perché alcuni programmi scrivono qualcosa prima.

Un percorso fuori dalla cartella riceve sempre lo stesso rifiuto, che il file esista o no. Nessun
messaggio riporta il percorso della cartella o il testo di un errore di lettura: il dettaglio va su
stderr, come per gli altri errori locali.

## Flusso

**Creazione:** validazione degli argomenti di oggi, controlli sul file, caricamento, creazione con
`attachment_token`, rilettura.

**Correzione:** controlli sul file, lettura del documento, rifiuti della issue 22, controllo
dell'allegato presente, caricamento, PUT della issue 22 con in più `attachment_token`, rilettura.

- Il file si legge nel nostro codice e si passa all'SDK come `(nome, contenuto)`. Con il solo contenuto
  l'SDK manda un nome senza estensione, e FIC può rispondere 422 "Extension not valid"
  ([discussione 120](https://github.com/fattureincloud/api/discussions/120), sugli emessi).
- Caricamento fallito, o risposta senza token: errore che dice che nulla è stato creato o modificato.
- Ogni scrittura carica il file di nuovo, quindi durata e riuso del token non contano.
- `attachment_path` conta come modifica: la correzione parte anche se numero e fornitore non cambiano.

### Allegato già presente

Rifiuto, salvo `replace_attachment: true`. La sostituzione serve anche a rimediare a un file
sbagliato. Il vecchio file non si recupera da questo server, e la descrizione lo dice.

### Documenti arrivati dallo SDI

Rifiuto sempre, anche con `replace_attachment`, con la regola della issue 22 su `e_invoice`. Su quei
documenti l'allegato è l'XML della fattura elettronica
([discussione 231](https://github.com/fattureincloud/api/discussions/231)): un PDF potrebbe
prenderne il posto.

## Risposta

Solo quando c'è `attachment_path`:

- `attachment`: `true` o `false` dalla rilettura, `null` se la rilettura è fallita;
- `attachment_name`: il nome del file inviato.

`attachment_url` si legge dal modello dell'SDK, perché `to_dict()` lo scarta. È temporaneo e non si
riporta mai.

Dopo la scrittura nulla diventa un fallimento: la risposta resta `success: true` con un `warning`, che si
aggiunge a quelli già previsti, se:

- l'allegato manca. Il testo dice di non registrare di nuovo la spesa e di riprovare con
  `update_received_document`;
- la rilettura è fallita;
- dopo una sostituzione l'indirizzo dell'allegato è identico a prima: può essere rimasto il vecchio file.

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
  grande, estensione non accettata, finto PDF, `..`, percorso assoluto esterno, collegamento verso
  l'esterno.
- Fuori dalla cartella: stesso messaggio per un file che esiste e per uno che non esiste. Nessun messaggio
  contiene il percorso della cartella.
- Caricamento fallito o senza token: nessuna creazione, nessuna modifica.
- Allegato presente: rifiuto senza `replace_attachment`, sostituzione con. `replace_attachment` senza
  `attachment_path`: rifiuto.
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
