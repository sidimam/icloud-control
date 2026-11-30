# Changelog

> Cronologia del progetto separato `sidimam/wallet-shipment-bridge` fino all'unione in iCloud Control (30/11/2026).
> I percorsi citati sono quelli di allora (`bridge/`, `poc/`, `scripts/`); oggi `gui/bridge/` e `tools/wallet-poc/`. Le voci
> nuove stanno nel `changelog.md` di iCloud Control.

## 2026-11-30

### 0.6.0 — Amazon: pacchi da ritirare con codice e codice a barre
- **Perché:** Simone: «poi avevo detto che amazon non va monitorato ma invece ci sono delle spedizioni che hanno bisogno di un
  QR code o pin per essere ritirate e wallet non lo presenta». In Wallet, l'ordine Amazon «Trovato in Mail» (JETech, pronto
  per il ritiro) non aveva né codice né codice a barre.
- **Cosa:**
  - `bridge/parsers.py`: `parse_amazon_pickup`, solo per il mittente `pickup-point@amazon.*`.
    - «Pacco pronto per il ritiro» → in giacenza, con codice di ritiro, punto e orari (senza i giorni chiusi), «Ritiro entro
      il …» (anno dopo se il mese è passato) e il Code 128 letto dall'indirizzo dell'immagine.
    - «Ritirato/Ritirati» → consegnata.
    - Il pacco è identificato da ordine + `shipmentId` del link «Traccia il pacco».
    - Le altre email Amazon restano escluse.
  - `bridge/code128.py` (nuovo): lettura del font Code 128 con controllo, e disegno SVG senza librerie.
  - `bridge/carriers.py`: corriere `amzlit` (codice Parcel di Amazon Italy) senza domini né nomi, così non viene mai
    riconosciuto in altro modo. Ha `BARCODE_FORMAT` (code128) e il numero d'ordine come tracking mostrato.
  - `wallet_orders/model.py`: il codice a barre del ritiro prende il formato dal corriere (Amazon `code128`, gli altri `qr`).
  - Testo della pagina `/poc/proposals`.
- **Provato:**
  - `tests/test_parsers.py` (11), `test_wallet_orders.py` (18) e `test_sync.py` (5) ok, con dati inventati.
  - Scansione vera (`poc/remote_scan.py`, 30 giorni, 310 candidati): 8 pacchi Amazon. Uno è da ritirare (JETech, codice e
    Code 128 uguali, entro il 14/12, PuntoPoste con orari); 7 sono ritirati e quindi non vengono importati.
  - I Code 128 disegnati da `code128.widths` (K2PBY2, 7BZRVV, 3ZAI5O, testo con punteggiatura) letti da libzbar nel container
    come CODE128 con lo stesso testo.
- **Documenti:** README, `docs/decisions.md` (D10), `docs/ingestion.md`, `docs/spedizioni-tab.md`.


### docs — aggiornamento alla consegna riuscito
- **Cosa:** in `docs/apple-wallet-poc.md` §5.5 una riga nuova: dopo il push delle 12:05:40 Wallet ha scaricato i due GLS alle
  12:08 (`GET registrations` 200, poi `GET orders` 200). Simone conferma «Consegnato».
- **Lezione:** Wallet risponde al push con 2–3 minuti di ritardo; per verificarlo aspettare almeno 5 minuti.

### docs — risultati dei push del 30/11
- **Cosa:** in `docs/apple-wallet-poc.md` §5.5, tre righe nuove:
  - il giro push → lista → ordine riuscito alle 09:59;
  - i push dopo la consegna GLS, accettati da APNs ma senza richieste dell'iPhone;
  - i `POST /v1/log`, che erano la nostra verifica periodica.
- **Commit:** documento nel commit `21d5142`, questa voce nel successivo.

### 0.5.3 — cornice «chunked» tolta, verifica periodica senza righe di log
- **Cosa:**
  - `webservice._dechunk`: un corpo con esattamente la forma «dimensione esadecimale, CRLF, dati, CRLF… 0» perde la
    cornice dei blocchi. Qualunque altro corpo resta com'è.
  - `{"logs": []}` non scrive più niente.
- **Perché:** con la 0.5.2 si è visto che attraverso il tunnel Cloudflare il corpo arriva con la cornice ancora attaccata.
  Dalle statistiche Cloudflare, i `POST /v1/log` dopo i push non sono di Wallet ma della verifica periodica di iCloud
  Control (User-Agent `iCloudControl-verifica`), che con la 0.5.2 avrebbe scritto una riga a ogni giro.
- **Prove:** `test_chunked_body` esteso (corpo con cornice, lista vuota senza righe nuove); le tre suite passano.

### 0.5.2 — /v1/log tiene anche quello che non riconosce
- **Cosa:** se il corpo non è `{"logs": [...]}` si salva troncato a 800 caratteri, con il prefisso «[corpo non
  riconosciuto]». Se è vuoto si salva una riga «[corpo vuoto]» con Content-Length, Transfer-Encoding e User-Agent.
- **Perché:** la 0.5.1 in produzione non bastava. In locale un corpo chunked si salva, da Internet attraverso il tunnel no,
  e non sappiamo in che forma arrivano le richieste di Wallet.
- **Prove:** `test_log_endpoint` esteso; le tre suite passano.

### 0.5.1 — i corpi «chunked» di Wallet non vanno più persi
- **Cosa:** `webservice._body` legge anche i corpi senza Content-Length (`wsgi.input_terminated`, come fa werkzeug con
  `Transfer-Encoding: chunked`), con lo stesso limite di 64 KB.
- **Perché:** dopo ogni push APNs Wallet manda un `POST /v1/log` (alle 11:43:59 e alle 11:58:00 del 30/11), ma la tabella
  `wallet_logs` restava vuota. Prova da Internet: un corpo normale viene salvato, uno chunked no. Attraverso il tunnel
  Cloudflare i messaggi di Wallet arrivano a blocchi, quindi non sapevamo perché Wallet non scarica l'ordine aggiornato.
  Lo stesso difetto avrebbe fatto rifiutare (400) una registrazione con il pushToken mandato a blocchi.
- **Prove:** `test_chunked_body` in `tests/test_wallet_orders.py`; le tre suite passano.

### 0.5.0 — le spedizioni consegnate restano in vista una settimana
- **Cosa:**
  - `model.build_order`: una spedizione consegnata tiene l'ordine Wallet «aperto», con la spedizione «Consegnato», per
    `KEEP_DAYS` = 7 giorni. Poi `sync.close_delivered` la segna `wallet_closed` e l'ordine diventa «completato» (Wallet lo
    sposta nello storico).
  - `model.recently_delivered()` per la scheda.
- **Perché:** Simone, 30/11/2026: «le spedizioni consegnate… secondo me dovrebbero restare almeno 1 settimana».
- **Prove:** prova nuova in `test_sync.py` (aperta con «delivered» subito dopo la consegna, nessuna chiusura dopo 3 giorni,
  una sola chiusura dopo la settimana, poi «completed») e prova del modello aggiornata.

### 0.4.3 — /v1/log non fa più crescere il database
- **Cosa:** `Store.log` tiene solo gli ultimi `LOG_KEEP` = 1.000 messaggi di `wallet_logs` (cancella i più vecchi a ogni
  scrittura). File: `wallet_orders/store.py`, `tests/test_wallet_orders.py` (nuova prova `test_log_is_capped`).
- **Perché:** domanda di Simone sulla sicurezza dell'eccezione WAF per `/v1`. `POST /v1/log` è l'unico endpoint che scrive
  senza token (come vuole Apple): fino a 50 messaggi da 1.000 caratteri per richiesta, mai cancellati, quindi chiunque poteva
  far crescere il database senza limite. Nessun dato esposto, solo spazio su disco.
- **Prove:** `python3 tests/test_wallet_orders.py` 17 ok (con la nuova: 5 richieste da 60 messaggi con limite 120 → 120
  righe, l'ultimo messaggio resta), `test_parsers.py` 10 ok, `test_sync.py` 5 ok.

### 0.4.2 — QR di ritiro letti con libzbar (Poste, InPost)
- **Cosa:** `bridge/qrdecode.py` riscritto: chiama `libzbar.so.0` via ctypes con i pixel in scala di grigi, ricavati da BMP
  e PNG decodificati con la sola libreria standard. Lo `zbarimg` di Alpine apre le immagini con ImageMagick, che lì non ha i
  moduli per BMP né per PNG (provato: «NoDecodeDelegateForThisImageFormat»).
- **Perché:** Simone ha dato l'ok a zbar («si a zbar», girato dalla sessione principale).
- **Prove:**
  - in un container usa e getta dell'immagine di iCloud Control con `zbar`: il QR BMP vero di Poste di Sofia viene letto
    (36 caratteri, lo stesso codice letto prima con macOS), lo stesso QR riscritto come PNG RGBA pure;
  - nuova prova automatica per BMP e PNG in scala di grigi (sul Mac, senza libzbar, `decode` ritorna "").

### 0.4.1 — fuso orario dal container
- **Cosa:** `bridge/parsers.py` e `bridge/adapters.py` usano il fuso della variabile `TZ` (predefinito Europe/Rome) invece di
  un valore fisso: serve all'installazione da zero (osservazione della sessione «installazione da zero»).
- **Prove:** prove automatiche ok.

### 0.4.0 — codici e QR di ritiro
- **Cosa:**
  - `mailparse`: immagini allegate e `<img src>` dell'HTML (mai aperte).
  - `parsers`: PIN / codice di ritiro (Poste «codice PIN», InPost «Pin Monouso», BRT «Codice di ritiro»/«BRTpin»).
    Testo del QR di BRT dal parametro `d` dell'immagine generata da `pickup-services.com` (letto, non aperto).
    Riferimento al QR allegato come immagine (Poste `qrcode.bmp`, InPost `qrcode.png`).
  - `qrdecode.py`: lettura del QR dall'immagine con `zbarimg`, solo se è installato.
  - `sync.decode_qr`: QR delle immagini, solo per file sotto la cartella della posta.
  - `model`: il ritiro in Wallet ha `barcode` QR con il contenuto vero e il PIN come `altText`, più il PIN nelle note.
  - `validate`: controllo del barcode.
- **Perché:** Simone, 30/11/2026: «a volte le spedizioni mandano anche un QR code o un Codice per il ritiro, integralo in
  wallet e icloud-control».
- **Analisi** (sul Mac con il riconoscimento QR di macOS, immagini cancellate subito):
  - il QR di Poste contiene un codice univoco che non sta nel testo;
  - quello di InPost contiene `P|<cellulare>|<PIN>`;
  - quello di BRT è il parametro `d`.

  Per Poste e InPost serve quindi leggere l'immagine (zbar, da approvare).
- **Prove:** nuova prova dei PIN e dei QR (BRT testo, Poste PIN, InPost immagine allegata ed estrazione). Prove del barcode
  nell'ordine e della validazione. Scansione vera: Sofia Poste PIN e QR immagine, BRT PIN e testo del QR.

### Esercizio — email rimandata a Sofia (nessun codice)
- **Cosa:** rimandata a Sofia (richiesta di Simone: «rimanda la mail a sofia») l'email con l'ordine Poste in giacenza
  (Vinted Go, ritiro entro il 09/12), dal suo iCloud. Tolto il segno «email inviata» solo sulla sua spedizione e chiamato
  `send_emails` dentro `icloud-control`.
- **Prove:** log `spedizioni: email a Sofia con 1 ordine/i`; le email di Simone non sono state rispedite.
- **Stato a fine giornata:** iCloud Control 3.32.1 in produzione, web service `/v1` pubblico (Bypass Access ed
  eccezione WAF), i due ordini GLS di Simone registrati dal suo iPhone. Da osservare: l'aggiornamento via push alla
  consegna GLS.

### 0.3.1 — freschezza con gli eventi del corriere; in produzione in iCloud Control
- **Cosa:**
  - `model.proposable` conta come «ultima notizia» la più recente fra email e pagina del corriere. Prima una GLS
    aggiornata stamattina dal corriere risultava «nessuna notizia da 2 giorni».
  - Copiato in iCloud Control 3.32.0 (`cfa3f87`), in produzione.
- **Prove:** prove automatiche ok; scheda vista nel container di test.

### 0.3.0 — eventi GLS dalla pagina pubblica, ciclo di sincronizzazione, copia in iCloud Control
- **Cosa:**
  - `bridge/adapters.py`: GLS Italy dalla pagina pubblica ufficiale (`esitoSpedizioneRS`: data e ora, luogo, stato,
    note; sedi e destinatario). Numero validato, solo `www.gls-italy.com`, nessun redirect verso altri host, al massimo
    1 MB, User-Agent onesto.
  - `bridge/sync.py`: `import_scan` (solo spedizioni da consegnare; uno stato messo a mano o più recente del corriere non
    viene sovrascritto dalle email) e `refresh_carriers` (cadenza 30 minuti se in consegna, 3 ore se in giacenza,
    altrimenti 1 ora; errori annotati senza cambiare stato).
  - `store`: tabella `tracking_events`, nessun aggiornamento di `updatedAt` quando non cambia niente (altrimenti push
    inutili ogni 15 minuti), più `set_data` e `delete_shipment`.
  - `scripts/sync_to_icloud_control.sh` copia `bridge/` e `wallet_orders/` in iCloud Control.
- **Perché:** Simone, 30/11/2026: scheda Spedizioni con la logica di Parcel e la mappa dei passaggi, servizio dentro
  iCloud Control.
- **Prove:** `tests/test_sync.py` nuovo (5 prove: validazione del numero, parse, redirect rifiutato, importazione senza
  aggiornamenti a vuoto, stato dal corriere con cadenza, errore di rete, consegna finale). 16 prove del PoC e 9 dei
  parser ok. Parse della pagina GLS vera di WW 18297727: 4 eventi giusti.

### Documentazione — decisioni del pomeriggio (nessun codice)
- **Cosa:**
  - Il servizio va dentro iCloud Control (D4), con web service Wallet su `icloud.manieridimambro.it/v1` e Bypass Access
    solo su quel percorso (D6, B5).
  - Tunnel temporaneo del Mac fermato e mai più usato.
  - Ordini mandati per email nella casella iCloud di ciascuno.
  - Scheda «Spedizioni» con la logica di Parcel: `docs/spedizioni-tab.md`, analisi funzionale dallo screenshot.
  - Eventi dei corrieri dalle pagine pubbliche ufficiali: GLS verificato.
  - Risultati delle prove sull'iPhone in `docs/apple-wallet-poc.md` §5.5.
  - Branch `fase1-poc` unito in `main` (avanzamento rapido); D1 aggiornata in un commit successivo.
  - Specifica «Apple Kits» di Simone copiata in `~/Claude/icloud-control/specifica-apple-kits.md`, da valutare.
- **Perché:** Simone, 30/11/2026: «il tunnel deve vivere in icloud-control», «icloud-control deve fare da tunnel mai il mio
  mac», «la logica del tab deve essere uguale a quella di parcel», «aggiorna git, documentazione e repo».
- **File:** `docs/decisions.md`, `docs/architecture.md`, `docs/apple-wallet-poc.md`, `docs/parcel-analysis.md`,
  `docs/spedizioni-tab.md` (nuovo), `README.md`.
- **Prove:**
  - Pagina GLS pubblica letta per WW 18297727: 4 eventi con data, luogo e stato.
  - Ordini GLS aggiunti dall'email e rimasti nella sezione Ordini dell'iPhone (screenshot di Simone).
  - Nessuna registrazione del dispositivo osservata.

### 0.2.2 — link pubblici dei corrieri, prova B avviata, ordini inviati per email
- **Cosa:**
  - «Monitora» (`trackingURL`), pagina dell'ordine (`orderManagementURL`) e sito del negozio puntano solo a pagine
    pubbliche dei corrieri: GLS `tracktraceuser/<sede>/<numero>`, Poste `poste.it/cerca/…`, UPS `ups.com/track`, il link
    myBRT dell'email, oppure il sito del corriere. Prima puntavano a `icloud.manieridimambro.it` (dietro Access) e per
    GLS al link «conferma il GLS Point suggerito», che cambia la consegna.
  - I link delle email che modificano la consegna (flexdelivery, bestshop, personalizza, conferma) sono esclusi.
  - Tolto `orderProvider`.
  - Prova B: web service del PoC sul Mac dietro un tunnel temporaneo `trycloudflare.com` (NAS e account Cloudflare
    invariati).
  - Su richiesta di Simone, i `.order` firmati (con il web service) sono stati inviati per email a Simone (2 GLS) e a
    Sofia (1 Poste): dal suo iCloud via SMTP, spediti dentro `iclouddr-sdimambro` (la password non esce dal container).
- **Perché:** Simone, 30/11/2026: l'ordine aggiunto con AirDrop «appare in wallet ma non rimane»; «voglio che questo processo
  sia automatico»; «il file order rimandalo nella casella di posta di ciascun utente»; «quando clicco su monitora mi
  rimanda ad unraid che è protetto da cloudflare».
- **File:** `bridge/carriers.py`, `bridge/parsers.py`, `wallet_orders/model.py`, `poc/config.example.json`.
- **Prove:**
  - APNs con il certificato Order Type ID dal Mac: Apple risponde `BadDeviceToken` a un token finto, quindi
    l'autenticazione funziona.
  - Dal tunnel: `/healthz` 200, `/v1/log` 200, ordine senza token 401, download 200 `application/vnd.apple.finance.order`.
  - Pagine pubbliche GLS e Poste: 200.
  - 3 ordini rigenerati con i link nuovi, schema ok. Prove automatiche ok.
- **Non provato:** registrazione dell'iPhone e motivo della sparizione dell'ordine AirDrop (Wallet lo scrive solo in `/v1/log`).

### 0.2.1 — certificato Apple vero, pacchetti firmati, solo spedizioni da consegnare
- **Cosa:**
  - Merchant ID `merchant.com.sdimambro.spedizioni` creato via API App Store Connect.
  - Order Type ID `order.com.sdimambro.spedizioni` e «Order Type ID Certificate» creati nel portale (Simone ha fatto
    l'accesso e caricato la CSR); certificato emesso da Apple WWDR G4, scade il 30/12/2027.
  - Chiave, CSR, certificato e intermedio sono nel kit `RestoreMac/wallet-orders/` (copia sul NAS in
    `programs/RestoreMac`), non qui.
  - `import-scan` tiene solo le spedizioni ancora da consegnare. Una spedizione già nel database si aggiorna anche
    quando risulta consegnata, così Wallet riceve l'ultimo stato.
  - `docs/apple-wallet-poc.md` §2 aggiornato.
- **Perché:** Simone, 30/11/2026: «vai con la chiave apple (parcel no)»; «tutto deve funzionare solo con gli ordini ancora
  da consegnare, per quelli già consegnati non serve».
- **File:** `poc/poc.py`, `wallet_orders/store.py`, `tests/test_wallet_orders.py`, `docs/apple-wallet-poc.md`, `docs/decisions.md`.
- **Prove:**
  - `openssl verify` del certificato con l'intermedio G4 e le radici Apple di macOS: OK. La chiave coincide con il
    certificato. `poc.py diag`: OK, 394 giorni.
  - Firmati i pacchetti `.order` delle 3 spedizioni da consegnare (7,4 KB ciascuno) e firma verificata con la catena
    Apple vera.
  - Prove automatiche: 17 del PoC e 9 dei parser ok.
  - Nuova importazione: 3 spedizioni importate, 16 ignorate.
- **Non provato:** aggiunta in Wallet sul vero iPhone (prova A, AirDrop) e web service/push (prova B).

### 0.2.0 — fase 2: posta vera, parser dei corrieri, catalogo Parcel, proposte in Wallet
- **Cosa:** pacchetto `bridge/`. Lettura delle Maildir di iclouddr in sola lettura, con candidati presi dall'indice di
  iCloud Control. Parser deterministici GLS, BRT, Poste, InPost, UPS e DHL (anche inoltri Vinted e negozi via
  Sendcloud/OVS); regole base per FedEx, TNT, DPD e Vinted Go; parser generico per gli altri corrieri del catalogo
  Parcel (310, letto da `supported_carriers.json` e in cache in `data/`). Riconosce le spedizioni in uscita (resi,
  vendite) ed esclude Amazon, anche quando consegna Poste («da Amazon»). Legge data prevista e finestra oraria solo se
  scritte, i termini di ritiro e il link ufficiale del corriere. Client dell'API ufficiale Parcel con i limiti
  20/giorno e 20/ora e la mappa degli stati 0–8 della pagina ufficiale. `poc/remote_scan.py` esegue lo scanner dentro
  `icloud-control` senza scrivere niente. Nuovi comandi `import-scan` e `proposals`, pagina
  `/poc/proposals/<link firmato>`. Le giacenze diventano `PickupFulfillment` `readyForPickup`. Regola unica per
  «proponibile»: ferma da 2/10/21 giorni secondo lo stato, oppure termine di ritiro scaduto → «da verificare».
- **Perché:** richieste di Simone: «deve prendere gli attuali messaggi di posta e vedere il tracking delle cose non ancora
  consegnate e proporli in wallet», «quelli amazon già funzionano da soli con wallet il problema sono tutti gli altri
  corrieri», «integra tutti i corrieri da parcel».
- **File:** `bridge/*.py`, `poc/remote_scan.py`, `poc/show_scan.py`, `poc/poc.py`, `wallet_orders/{model,store,webservice}.py`,
  `tests/test_parsers.py`, `tests/test_wallet_orders.py`, `docs/ingestion.md`, `docs/decisions.md`, `README.md`.
- **Prove:** 9 prove dei parser e 16 del PoC, tutte ok, con email sintetiche nei formati reali e dati inventati. Scansione
  vera degli ultimi 30 giorni: 288 candidati, 254 messaggi unici, 19 spedizioni (Amazon escluso), 14 secondi. Oggi 3 da
  proporre: 2 GLS di Simone in arrivo il 30/11 fra le 09:25 e le 13:25, 1 giacenza Poste di Sofia fino al 09/12. Tutti e
  tre gli ordini passano il controllo dello schema Apple. Pagina aperta nel browser integrato su 127.0.0.1, link firmati
  oscurati nei log. Corretti durante le prove:
  - il filtro per nome file Maildir (data di download, non di arrivo): la prima scansione durava oltre 15 minuti;
  - le Poste «da Amazon»;
  - le parti text/plain di solo CSS;
  - una vendita InPost di Sofia scambiata per un pacco in arrivo.
- **Non provato:** firma vera e aggiunta in Wallet (manca il certificato), API Parcel (manca la chiave Premium).

### Repository su GitHub
- **Cosa:** creato il repository privato `sidimam/wallet-shipment-bridge`, caricati `main` (solo `.gitignore`) e
  `fase1-poc` (codice nel commit `02fcd41`); `docs/decisions.md` (D1) aggiornato.
- **Perché:** regola «commit e push di ogni modifica»; il lavoro resta su un branch dedicato fino al go.
- **Prove:** `gh repo view` → PRIVATE; `git branch -vv` allineati a origin.

### 0.1.0 — fase 1: discovery, fattibilità Apple Wallet Orders e Parcel, PoC
- **Cosa:** repository nuovo (solo locale, branch `fase1-poc`). Report di discovery (iclouddr, iCloud Control, Unraid,
  Cloudflare, Apple Developer letto via API App Store Connect), fattibilità Wallet Orders con prerequisiti mancanti
  (Order Type ID, Merchant ID, certificato), analisi Parcel (API ufficiali: 20 aggiunte/giorno, 20 letture/ora,
  Premium), architettura proposta, blocchi e decisioni, bozza di deploy. PoC: libreria `wallet_orders` (order.json,
  controllo dello schema, firma PKCS #7 con openssl, web service ufficiale /v1, link temporaneo HMAC, APNs con
  certificato o JWT, SQLite WAL) e comando `poc/poc.py`.
- **Perché:** specifica «Wallet Shipment Bridge», ordine di lavoro §10 punti 1–2: prima il gate Apple, senza toccare
  la produzione.
- **File:** `README.md`, `docs/*.md`, `wallet_orders/*.py`, `poc/poc.py`, `poc/config.example.json`,
  `tests/test_wallet_orders.py`, `.gitignore`.
- **Prove:** `python3 tests/test_wallet_orders.py` → 14 prove ok (Mac, Python 3.9.6, LibreSSL 3.3.6); prova dal
  comando con server HTTP reale su 127.0.0.1 (firma da .p12, registrazione 401/201/200, ordine 200/304/200, log 200,
  cancellazione 200/204). La prova HTTP ha trovato un difetto (aggiornamento nello stesso secondo servito con il
  pacchetto vecchio), corretto e coperto da una prova. Non provato: Wallet sul vero iPhone e push verso Apple
  (mancano i certificati).
- **Segreti:** chiave e certificato Order Type ID previsti in `~/Claude/RestoreMac/wallet-orders/` (escluso dal mirror), non nel repository.
- **Produzione:** nessuna modifica.
