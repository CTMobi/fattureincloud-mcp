# Regole di versioning e release automatiche — design

Data: 2026-12-19. Stato: approvato.

## Perché

Il server lo installano due gruppi:

- i colleghi CTMobi, sul piano Claude aziendale;
- utenti esterni, che lo prendono dal repo pubblico.

L'artefatto distribuito è il bundle `.mcpb` per Claude Desktop.

Oggi le release non hanno regole:

- la versione si cambia a mano in 4 punti più il titolo del changelog;
- su `origin` non c'è nessun tag e nessuna GitHub Release;
- `v2.1.0` ha accumulato tre PR e non è mai uscita;
- il bundle si builda a mano su un Mac, con il Python di quella macchina.

Un `.mcpb` installato da file non si aggiorna da solo. La specifica MCPB non prevede un URL di aggiornamento. Chi lo usa non sa che esiste una versione nuova.

## Obiettivi

1. Regole di versione scritte e verificate da una macchina, non lasciate alla memoria.
2. Ogni merge su `main-ctmobi` che cambia il server produce una release pubblica: tag `vX.Y.Z`, poi GitHub Release con il `.mcpb` allegato e le note del changelog.
3. Un solo `.mcpb` che funziona su macOS (Intel e ARM), Windows e Linux.
4. Chi usa una versione vecchia se ne accorge dal server stesso.

## Non-obiettivi

- Pubblicare su PyPI o sul registry MCP. `server.json` resta com'è e va solo tenuto allineato di versione.
- Automatizzare il caricamento sull'allowlist dell'organizzazione Claude. Non c'è un modo documentato per farlo: l'admin carica a mano il `.mcpb` della Release con "Upload new version".
- Rientrare nella directory ufficiale di Claude, che non accetta più MCPB: la strada sarebbe un plugin. Se servirà, sarà un lavoro separato.
- Generare il changelog dai commit. Le voci restano scritte a mano.

## Anti-obiettivi (fallimento anche se "funziona")

- Un bot che scrive su `main-ctmobi` aggirando il ruleset `CTMobiforce` (PR + 1 approvazione).
- Una Release il cui `.mcpb` non si avvia su Mac o Windows.
- Una Release la cui versione non coincide in tutti i file, compreso il `manifest.json` dentro il bundle.
- L'avviso di aggiornamento che rallenta o blocca l'avvio quando GitHub non risponde, o che manda a GitHub dati diversi dalla semplice richiesta.

## Vincoli trovati

- **Ruleset `CTMobiforce`** (organizzazione, attivo sul branch di default): PR obbligatoria con 1 approvazione e review dei code owner; vieta i force push e le cancellazioni. Lo aggira solo l'app Lovable. Quindi il `GITHUB_TOKEN` di un workflow non può pushare su `main-ctmobi`. Il ruleset riguarda solo i branch, per cui creare tag e Release con il `GITHUB_TOKEN` funziona.
- **Dipendenze native:** oggi `build.sh` installa in `lib/` le wheel della macchina di build (`pydantic_core`). Il bundle funziona quindi solo su quel sistema operativo, con quella versione minore di Python, anche se il manifest dichiara `darwin`, `linux` e `win32`.
- **Dove sta la versione:** `pyproject.toml` (`project.version`), `manifest.json` (`version`), `server.json` (`version` e `packages[0].version`), più il primo titolo `## vX.Y.Z` di `CHANGELOG.md`.
- **Tag esistenti:** `v1.8.0`, `v1.9.0` e `v2.0.0` esistono solo nei clone locali, ereditati da upstream. Su `origin` non c'è nessun tag.
- **Commit:** il repo usa già Conventional Commits. Sono permessi merge commit, squash e rebase.
- **Divieto di branding:** `tests/test_branding.py` fallisce se un file tracciato nomina il progetto upstream. Questo vale anche per i file nuovi, workflow e script compresi.
- **Privacy:** `docs/PRIVACY.md` e la `long_description` di `manifest.json` ("no data is routed through third-party servers") oggi dicono che il server parla solo con l'API di FattureInCloud. L'avviso di aggiornamento aggiunge una chiamata a GitHub. Con `uv`, inoltre, Claude Desktop scarica le dipendenze da PyPI al momento dell'installazione.
- **CI esistente:** in `.github/workflows/` ci sono solo i workflow di Claude. Test, build e validate oggi non girano su nessuna PR.

## Approcci considerati

1. **La PR alza la versione, il merge rilascia. Scelto.** Ogni PR contiene il bump, fatto con uno script. Un check sulla PR ne verifica la coerenza. Al merge un workflow crea tag, bundle e Release. Nessun bot scrive sul branch protetto e il changelog scritto a mano resta. Costo: due PR aperte insieme chiedono la stessa versione, e la seconda deve fare rebase e rifare il bump.
2. **Il bot calcola la versione e committa dopo il merge.** Non dà conflitti tra PR, ma serve una GitHub App che aggiri `CTMobiforce` sul branch di default. È una modifica da admin dell'organizzazione e lascia un bot che scrive senza review. Scartato.
3. **release-please.** Accumula le modifiche in una PR di release, mentre l'utente vuole una release a ogni merge. Scartato.
4. **Versione solo nel tag, iniettata al build.** I file nel repo mostrerebbero una versione vecchia e il `CHANGELOG.md` obbligatorio non avrebbe più un posto. Scartato.

Per il packaging si è scelto il tipo server **`uv`** (manifest `0.4`) invece del build su un runner macOS. Un solo bundle vale per tutte le piattaforme, le dipendenze le installa Claude Desktop con uv e all'utente non serve Python. Il build su runner macOS lascerebbe fuori Windows e legherebbe il bundle a una versione di Python.

## Design

### Regole di versione (SemVer)

Il livello del bump si legge solo dal **titolo della PR**. Il titolo è l'unica cosa che il check può leggere e che non dipende dal metodo di merge. Un `BREAKING CHANGE:` nel corpo della PR o dei commit non conta: un cambio incompatibile si segnala con il `!`.

| Titolo PR | Bump | Release |
| --- | --- | --- |
| `tipo!: …` | major | sì |
| `feat: …` | minor | sì |
| `fix: …`, `perf: …` | patch | sì |
| `docs:`, `test:`, `ci:`, `chore:`, `refactor:`, `style:`, `build:` | nessuno | no |

Cosa conta come major per questo server:

- un tool rimosso o rinominato;
- un argomento rimosso, rinominato, o diventato obbligatorio;
- un campo della risposta rimosso o rinominato;
- un cambio di significato che rompe chi legge la risposta.

Un nuovo tool, un nuovo argomento opzionale o un nuovo campo nella risposta sono minor.

Una PR può avere un tipo senza release che però tocca codice distribuito. Esempio: un `refactor:` su `server.py`, che cambia il comportamento senza cambiare l'interfaccia. In quel caso l'autore deve sceglierle un tipo con release. Il check non prova a indovinarlo: si fida del titolo.

*Decisione mia:* l'utente ha detto "ogni merge produce una release". Escludo i tipi che non toccano il server (docs, test, ci, chore…), perché ogni release costa all'admin un caricamento manuale sull'allowlist.

### Versione attesa

Una regola sola, usata sia da `bump.sh` sia dal check, **senza eccezioni**:

- **base** è la versione in `pyproject.toml` sulla punta attuale di `main-ctmobi`;
- per una PR con release, la versione attesa è il bump della base.

Per confrontare non si usa l'ultimo tag. Se la release del merge precedente è ancora in corso, il suo tag non esiste ancora, ma la sua versione è già sulla base: un confronto con l'ultimo tag accetterebbe di nuovo la stessa versione per la PR successiva.

**Prima release.** *Decisione mia:* non c'è nessun caso speciale per la prima release. La PR che costruisce questo sistema è un `feat:` e porta la versione a `2.2.0`. Il suo merge cambia la versione rispetto a `before`, quindi `release.yml` pubblica `v2.2.0` con le stesse regole di ogni altra release. `v2.1.0` resta nel changelog come sezione mai rilasciata. Il corpo della sezione `v2.2.0` lo dice in una riga, con un link alla sezione `v2.1.0` di `CHANGELOG.md` fissato al tag (`https://github.com/CTMobi/fattureincloud-mcp/blob/v2.2.0/CHANGELOG.md#v210`), non al branch, così una pulizia futura del changelog non rompe le note già pubblicate. Così le note della prima Release portano a quelle voci senza bisogno di un caso speciale nel workflow, che pubblica sempre solo la sezione della propria versione.

Prima avevo previsto un "bootstrap" per pubblicare `v2.1.0` senza bump. La review ha mostrato che apre perdite silenziose: un secondo merge entrato mentre la prima release è in corso finisce in una versione già pubblicata. Ha anche bisogno di eccezioni sulle draft. Il bump normale non ha nessuno dei due problemi.

### `scripts/bump.sh patch|minor|major`

- Calcola la versione attesa con la regola qui sopra.
- Scrive la versione nei 4 punti.
- In `CHANGELOG.md`, rinomina in `## vX.Y.Z` il titolo `## Unreleased`, se esiste. Se il titolo `## vX.Y.Z` manca, lo inserisce in cima.
- Non fa commit.
- Esce con errore se i 4 punti non sono già allineati prima del bump.

Convenzione per il changelog: chi apre una PR scrive le sue voci sotto il titolo `## vX.Y.Z`, nello stile attuale (`- NEW:`, `- FIX:`, `- CHANGE:`).

### Check sulla PR (workflow `release-check.yml` e `ci.yml`, su `pull_request` verso `main-ctmobi`)

Due job, entrambi required nel ruleset, in **due file workflow separati**, ognuno con i suoi trigger. Non si usa un unico file con un `if:` sul job `ci`: su un evento `edited` il job verrebbe creato come *skipped* sullo stesso SHA, e GitHub conta un required check *skipped* come superato. Basterebbe cambiare il titolo per rendere verde un `ci` fallito.

**Job `version`** (file `release-check.yml`), su `opened`, `synchronize`, `reopened` ed `edited`, così rigira anche quando cambia il titolo. Fallisce se una di queste condizioni non vale:

1. I 4 punti versione e il primo titolo `## v` del changelog coincidono.
2. Se il titolo della PR richiede una release:
   - la versione è quella attesa (sezione "Versione attesa");
   - non esiste ancora un tag con quella versione;
   - la sezione del changelog per quella versione non è vuota.
3. Se il titolo della PR non richiede una release, la versione non cambia rispetto alla base.
4. Il titolo della PR rispetta Conventional Commits.

**Job `ci`** (file `ci.yml`), su `opened`, `synchronize` e `reopened`, non su `edited`. Su un `edited` non nasce nessun check run `ci`, e resta valido il risultato precedente: cambiare il titolo non cambia il codice. Esegue test (`pytest`), build (`scripts/build.sh`) e validazione (`scripts/validate.sh`). Così il bundle `uv` viene validato prima del merge, e su `main-ctmobi` non può arrivare una versione bumpata che poi non si builda.

Vincoli di sicurezza del workflow (il repo è pubblico e accetta PR da fork):

- trigger `pull_request`, **mai** `pull_request_target`;
- `permissions: contents: read`;
- titolo e corpo della PR si passano solo tramite `env:` (`PR_TITLE: ${{ github.event.pull_request.title }}`) e si leggono come `"$PR_TITLE"`, mai interpolati dentro `run:`;
- il checkout scarica i tag (`fetch-depth: 0` o `git fetch --tags`), altrimenti il controllo "non esiste ancora un tag con quella versione" non vedrebbe nessun tag.

**Check obbligatori (deciso dall'utente).** `version` e `ci` diventano required status check tramite un **ruleset del solo repo** `fattureincloud-mcp`, applicato a `main-ctmobi`. `CTMobiforce` non va toccato: vale per tutta l'organizzazione e bloccherebbe gli altri repo.

- Il ruleset lo crea a mano un admin del repo, dopo il primo run dei check: GitHub propone come check solo quelli che hanno già girato. È un passo manuale del piano.
- Il ruleset deve attivare anche **"Require branches to be up to date before merging"**. Insieme alla regola della base, questo garantisce che ogni merge con release porti una versione nuova: dopo un merge, la PR successiva va aggiornata, e il suo check rigira contro la nuova base.
- Finché il ruleset non c'è, resta la difesa del workflow di release: se versione e tag non sono coerenti, fallisce senza pubblicare. Si recupera con una nuova PR che corregge la versione.

### Workflow di release (`release.yml`, su `push` a `main-ctmobi`)

1. **C'è una release?** Sì se la versione in `pyproject.toml` è cambiata rispetto al commit `github.event.before`, cioè la punta di `main-ctmobi` prima del push. Non si usa `HEAD^1`: con un merge rebase di più commit, il bump potrebbe stare in un commit intermedio. Altrimenti il workflow finisce con successo senza fare nulla.
2. Verifica che i 4 punti e il changelog coincidano, con lo stesso controllo del check sulla PR.
3. Legge lo stato di `vX.Y.Z`, **draft comprese**: `gh release create` con allegati crea prima una draft, carica i file e solo alla fine la pubblica, e una draft non crea il tag.
   - Release pubblicata con il bundle allegato: pubblicazione già finita. Si salta al passo 6, che rigira comunque: un run precedente poteva fallire proprio lì.
   - Tag, o draft, che punta a un commit diverso dal merge corrente: **errore**. La versione è già stata usata da un'altra modifica.
   - Altrimenti si procede dal passo 4. Questo vale anche per le riprese: tag sul commit giusto ma senza Release, oppure draft o Release senza bundle.
4. **Sempre**, anche in una ripresa: test, build e validazione. Il build produce `fattureincloud-X.Y.Z.mcpb` dal commit del merge ed è deterministico, quindi una ripresa su un runner nuovo ricostruisce lo stesso bundle. In CI l'assenza di `mcpb`, `jq` o `unzip` deve far fallire la validazione, non solo produrre un avviso.
5. Pubblica:
   - nessuna Release né draft: `gh release create vX.Y.Z --target <sha del merge> --latest=false`, con la sezione del changelog come corpo e il bundle come allegato. Crea il tag insieme alla Release;
   - draft o Release già presente: `gh release upload vX.Y.Z <bundle> --clobber`, poi `gh release edit vX.Y.Z --draft=false --latest=false`. Senza `--latest=false`, l'API marca "latest" ogni draft che pubblica (`make_latest` vale `true` di default) e scavalcherebbe il passo 6.
6. **Job separato `latest`**, serializzato: marca come "latest" la Release pubblicata con la versione semver più alta. Rigira anche quando la pubblicazione era già completa.
   - Il job ha un gruppo di `concurrency` suo, senza cancellazione, e legge l'elenco delle Release solo dopo essere entrato nel gruppo. Così due run non possono leggere l'elenco, scegliere e scrivere in modo intrecciato: senza serializzazione, un run potrebbe rimettere "latest" su una versione più vecchia appena superata da un altro.
   - In questo job va bene che un run in attesa venga sostituito da uno più nuovo. L'operazione è idempotente, e quello più nuovo parte dopo e vede tutte le Release pubblicate fino a quel momento.

Permessi: `contents: write` e basta.

**Concorrenza.** I passi 1–5 **non** usano `concurrency`. Con un gruppo di concorrenza GitHub tiene un solo run in attesa: un run nuovo sostituisce quello in coda, che quindi non pubblicherebbe mai la sua versione. Ogni run lavora solo sulla propria versione e sul proprio commit, quindi più run in parallelo non si toccano. L'unico punto condiviso, "latest", è il job del passo 6, l'unico serializzato.

### Packaging `uv` (manifest `0.4`)

- `manifest.json`: `manifest_version: "0.4"`, `server.type: "uv"`, `entry_point: "server.py"`. Va mantenuto il passaggio delle env `FIC_*` da `user_config`.
- Il bundle contiene `pyproject.toml` e non contiene `lib/`. Va quindi tolta l'esclusione di `pyproject.toml` da `.mcpbignore`.
- `build.sh` non installa più dipendenze, quindi la logica di `BUILD_PYTHON` sparisce. Restano il controllo di `mcpb` e `mcpb pack`.
- `validate.sh` oggi importa il `server.py` impacchettato con `lib/`. Deve importarlo dopo un `uv sync`/`uv run` sul contenuto estratto, per verificare le stesse cose.
- `compatibility.claude_desktop`: `>=19.0.0`. La prima versione che supporta il manifest `0.4`/`uv` non è documentata; il supporto è verificato nel codice della 19.39161.7 per Linux. `runtimes.python` non serve: l'app lo legge solo per i bundle di tipo `python`.
- `requirements.txt` resta per i comandi di test documentati in `CLAUDE.md`. Le versioni pinnate devono coincidere con quelle di `pyproject.toml`, e il check della PR lo verifica.

*Decisione mia:* `uv.lock` va committato e incluso nel bundle. `uv run` lo rispetta, quindi ogni utente installa le stesse versioni testate in CI. Il check della PR esegue `uv lock --check`. `bump.sh` rigenera il lock, perché la versione del progetto vi compare.

**Verifica manuale obbligatoria, come primo passo del piano:**

1. Costruire il bundle `uv` prima di tutto il resto.
2. Installarlo su un Mac e su Windows, sopra la versione `0.3` già installata.
3. Controllare quattro cose:
   - parte senza Python né uv preinstallati;
   - `user_config` (token, company id) è conservato;
   - `get_company_info` risponde;
   - l'allowlist dell'organizzazione accetta il bundle con "Upload new version".

Il workflow non può fare questa verifica. *Decisione mia:* se fallisce, ci si ferma e si torna a decidere. L'alternativa nota è il bundle `python` buildato su runner macOS. Non si prepara un fallback in anticipo.

### Avviso "nuova versione disponibile"

- *Decisione mia:* l'avvio non aspetta mai GitHub.
  - In `run()` le `instructions` si costruiscono solo con il risultato in cache, se c'è.
  - In parallelo, in background, il server legge l'ultima Release da `https://api.github.com/repos/CTMobi/fattureincloud-mcp/releases/latest`, con timeout di 5 s.
  - Il risultato va in cache per 24 h nella cache dir esistente, come voce globale e non per azienda.
  - Un errore di rete o di parsing non va in cache e non ferma nulla.
  - Conseguenza accettata: al primo avvio dopo una Release l'avviso non compare nelle `instructions`, ma compare negli altri due punti qui sotto.
- Se l'ultima Release è più nuova della versione in esecuzione, l'avviso esce in tre punti:
  - nelle `instructions` del server MCP, inviate all'initialize, solo se il dato era in cache;
  - in un campo `aggiornamento` della risposta di `get_company_info`, con versione disponibile e URL della Release, usando il dato più recente;
  - su stderr.
- Dalla risposta di GitHub si usa solo `tag_name`, ed è valido solo se corrisponde a `^v\d+\.\d+\.\d+$`. L'URL si costruisce in locale (`https://github.com/CTMobi/fattureincloud-mcp/releases/tag/vX.Y.Z`). `html_url`, `body` e ogni altro campo non si copiano mai: finirebbero nelle `instructions` lette dal modello.
- Il valore letto dalla cache si valida con la stessa regola, perché anche il file su disco è un input.
- Le versioni si confrontano come tuple di interi, mai come stringhe (`"2.10.0" < "2.9.0"` come stringa).
- Il controllo in background non scrive mai su stdout, che è il canale del trasporto stdio. Scrive solo su stderr.
- **Opt-out:** con `FIC_UPDATE_CHECK=0` non parte nessuna chiamata. *Decisione mia:* il controllo è attivo di default, perché senza di esso gli esterni non hanno modo di saperlo. Va esposto anche come `user_config` opzionale nel manifest.
- La richiesta non contiene token, company id né altri dati. Contiene solo lo User-Agent generico `fattureincloud-mcp/X.Y.Z`.
- La versione in esecuzione si legge da una sola fonte. *Decisione del builder:* `importlib.metadata` oppure una costante aggiornata da `bump.sh`, purché il check della PR la tenga allineata.
- Privacy da aggiornare:
  - `docs/PRIVACY.md`, sezione Third parties: la chiamata a GitHub, cosa contiene e come disattivarla; il download delle dipendenze da PyPI che Claude Desktop fa all'installazione del bundle `uv`;
  - la `long_description` di `manifest.json`, che oggi dice "no data is routed through third-party servers" e contraddirebbe `PRIVACY.md`.

### Documentazione

- `CLAUDE.md`: la sezione "When releasing" diventa "ogni PR con release esegue `scripts/bump.sh <livello>`". Va aggiunta la tabella dei tipi qui sopra e va tolta la regola su `BUILD_PYTHON`.
- `README`: l'installazione punta a `https://github.com/CTMobi/fattureincloud-mcp/releases/latest`. Va spiegato come accorgersi di un aggiornamento e che si aggiorna installando il nuovo `.mcpb` sopra quello vecchio.
- Il passo manuale per l'admin dell'allowlist va in `CLAUDE.md` o nel README: "dopo ogni Release, Upload new version con il `.mcpb` allegato".

## Lasciato al builder

- La lingua e la struttura degli script: bash con `jq`/`sed`, oppure Python stdlib.
- Come estrarre la sezione del changelog.
- Le action GitHub da usare. Preferire `gh` CLI, già presente sui runner, ad action di terzi.
- I nomi dei job e dei file, con due vincoli: nessuno deve nominare l'upstream, e `version` e `ci` devono stare in due file workflow separati (vedi "Check sulla PR").
- I test, nella suite `pytest` esistente o come self-check. Almeno uno per ciascuno di questi casi:
  - `bump.sh`;
  - estrazione della sezione del changelog;
  - calcolo della versione attesa nel check: bump della base anche senza nessun tag, ed errore se il tag della versione attesa esiste già;
  - confronto di versioni dell'avviso;
  - cache dell'avviso: non salva errori e valida il formato.
