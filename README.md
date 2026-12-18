# iCloud Control

<img src="assets/icloud-control.png" width="72" alt="">

Rinnovo della sessione 2FA Apple dei container iCloud di Unraid **con un solo bot Telegram**, condiviso fra più container e con il
resto della casa. Gestisce due famiglie di container:

- **📷 foto** — [boredazfcuk/icloudpd](https://github.com/boredazfcuk/docker-icloudpd) (uno per Apple ID, libreria personale o condivisa);
- **📁 iCloud Drive** — [mandarons/icloud-drive](https://github.com/mandarons/icloud-docker) (uno per Apple ID, solo download).

**Per installarlo da zero** con il tuo Apple ID, le tue cartelle e, se vuoi, il tuo bot e il tuo tunnel: vedi
[Installazione da zero](#installazione-da-zero-dalla-333). Al primo avvio una procedura guidata fa tutto dal browser.

> Nomi precedenti: *iCloudpd-dispatcher* (fino al 22/10/2026, solo foto), *icloud-dispatcher* (fino al 5/11/2026) e
> *iCloud Dashboard* (fino al 12/11/2026). GitHub reindirizza i vecchi nomi. Dalla 3.22 il repository è `sidimam/icloud-control`,
> l'immagine `ghcr.io/sidimam/icloud-control`, il container `icloud-control`, l'appdata `/mnt/user/appdata/icloud-control`.
> Il progetto per posta, calendario, contatti, note e ricerca globale è in RepoCasa (`docs/progetti/icloud-completo.html`).
> Valutazione dei framework Apple (HealthKit, HomeKit, PhotoKit…) e dell'app iPhone di collegamento: [`docs/apple-kits-valutazione.md`](docs/apple-kits-valutazione.md) (fase 1, 30/11/2026).

## Il problema

Il cookie di autenticazione Apple dura circa 30 giorni. L'immagine icloudpd sa già riautenticarsi da Telegram
(`telegram_polling=true`: legge `<user> auth` e `<user> 123456` dalla chat), ma il polling di Telegram (`getUpdates` con offset)
è esclusivo: due container sullo stesso bot si rubano i messaggi. Servirebbe un bot per container.

## La soluzione

Un piccolo container, `icloud-control`, è l'unico a leggere il bot. Riconosce il prefisso `#nome` e consegna il comando
al container giusto tramite il socket Docker:

| Messaggio in chat        | Effetto                                                                                  |
|--------------------------|------------------------------------------------------------------------------------------|
| `#luca auth`             | cancella cookie+sessione di `iCloudpd-luca` e avvia `/opt/authenticate.exp` (password dal portachiavi del container); Apple invia il codice ai dispositivi dell'account |
| `#luca 123456`           | scrive il codice in `/tmp/icloudpd/expect_input.txt` del container (expect lo attende 10 minuti) e conferma l'esito |
| `#luca-drive auth`       | per un container iCloud Drive: lancia `icloud --username … --session-directory=/config/session_data` nel container (password dal keyring, salvato al primo login manuale); Apple invia il codice. Se la sessione è ancora fidata `icloud` entra in ~8 s senza chiedere nulla e Apple **non** manda codici: dalla 3.35.3 bot, pagina web e app iPhone lo riconoscono e rispondono «accesso Apple ancora valido fino al …». Per rinnovare comunque prima della scadenza (Apple rifiuta il rinnovo della fiducia senza codice: `trust_session` → 403): `#luca-drive auth forza`, oppure di nuovo «Riautentica»/«Rinnova accesso Apple» entro 2 minuti (3.35.4). Con 14 giorni o meno il primo rinnovo chiede subito il codice, e lo script del giorno prima usa lo stesso accesso forzato (3.35.6). L'accesso avviene in `/config/session_new` e prende il posto di `session_data` (copia in `session_data.bak`) solo dopo il codice accettato. Se la persona ha cambiato la password dell'Apple ID: campo «Password dell'Apple ID cambiata» nella sezione Sessione Apple della pagina web e nell'app iPhone (`POST /api/bridge/v1/persons/<nome>/password`, 3.35.5); la password va nel portachiavi del container via stdin, Apple la controlla subito con un accesso forzato e, se la rifiuta, torna quella di prima. Dalla 3.57: se il comando chiede «Enter iCloud password» (nel container manca la password) bot, pagina e app lo dicono e chiedono di inserirla con «Aggiorna password», senza annunciare un codice (l'app riceve `state: "password"`); se Apple rifiuta il servizio (503 all'avvio dell'accesso, messaggio di iclouddr ≥ 0.4.7 o «Failed to initiate srp») rispondono «Apple al momento rifiuta l'accesso, riprova più tardi» (`state: "unavailable"`) e la password salvata resta; in tutti e due i casi il comando viene chiuso. Non parte un secondo accesso mentre ne gira uno (`/tmp/2fa.lock` nel container, 1 minuto), e la scheda della persona mostra «Apple rifiuta l'accesso dal …» finché c'è `/config/accesso-apple.json` |
| `#luca-drive 123456`     | scrive il codice nella FIFO `/tmp/2fa.fifo` da cui `icloud` legge; se il login riesce (`EXIT=0` in `/tmp/2fa.log`) il container viene riavviato e riprende a scaricare |
| `#stato`                 | giorni rimanenti della sessione Apple di ogni container (foto: `DAYS_REMAINING`; Drive: scadenza reale del cookie di fiducia `X-APPLE-WEBAUTH-HSA-TRUST`, ~90 giorni, che l'app rinnova da sola finché la sessione resta viva) |
| `#luca log`              | ultime 8 righe utili del log del container (senza gli errori innocui ripetuti a ogni giro) |
| `#luca riavvia` / `ferma` / `avvia` | azioni rapide sul container (`docker restart/stop/start`); il riavvio fa partire subito un giro di sincronizzazione |
| `#aiuto`                 | elenco comandi                                                                           |

I container iCloudpd restano con `telegram_polling=false` e usano il bot solo per **inviare**: le loro notifiche operative (avvio, download,
«MFA re-confirmed») vanno nella chat privata dell'amministratore (`telegram_chat_id`), con titolo leggibile `notification_title=iCloud Foto di <nome>`
e `user=<nome>` così i messaggi dicono di chi si tratta. I messaggi del flusso 2FA (promemoria a 3 e 2 giorni, avvio a 1 giorno, conferme del
dispatcher) vanno invece nel **gruppo** di famiglia, dove tutti rispondono con `#nome 123456`.

Lo script `unraid/icloud_2fa_autostart.sh` (User Scripts, ogni giorno; riconosce i container dall'immagine e i nomi da `config.json`) completa il flusso: a **1 giorno** dalla scadenza avvisa
nella chat e avvia da solo la riautenticazione, così all'utente resta solo da rispondere `#nome 123456`.

## Icona di iCloud Control

`assets/icloud-control.png` (anche `gui/static/icon.png`): [Dashboard](https://www.flaticon.com/free-icon/dashboard_6821002) di
[Andrean Prabowo](https://www.flaticon.com/authors/andrean-prabowo) su [Flaticon](https://www.flaticon.com/) (licenza Flaticon, con
attribuzione), messa su sfondo bianco 512×512.

## Icona dei container iCloud Drive

I container creati dalla GUI usano `assets/icloud-drive.png` (logo iCloud, 256×256 quadrato, ricavato da Wikimedia Commons), ospitata in questo repository: un'icona non quadrata viene deformata dal tab Docker di Unraid.

## Cartelle nel tab Docker di Unraid (facoltativo)

Con il plugin [FolderView3](https://github.com/chodeus/folder.view3) i container iCloud si raggruppano nel tab Docker: una cartella «iCloud Foto» con regola per nome `^iCloudpd-` e una «iCloud Drive» con `^iclouddr-`. I container creati dalla GUI del dispatcher rispettano questi prefissi (`iCloudpd-<nome>`, `iclouddr-<nome>`), quindi entrano da soli nella cartella giusta.

## Interfaccia web (porta 8787)

In casa: `http://192.168.0.100:8787`. Da fuori (dal 9/11/2026): **https://icloud.manieridimambro.it**, tunnel Cloudflare «Home Tunnels» → porta 8787, dietro Cloudflare Access (app «Cloudflare protection 2», policy Famiglia: le quattro e-mail di casa, sessione 24 h) e poi il login della dashboard con 2FA. Il limite dei tentativi di accesso usa l'IP vero del client (`CF-Connecting-IP`).

**Durata della sessione (dalla 3.34.0).** Senza «Ricordami per 30 giorni» (ora spento di base) si esce dopo **1 ora senza usare
la pagina**; con «Ricordami» la sessione dura **30 giorni dall'accesso**, anche usandola ogni giorno. Il controllo è nel server
(`session_expiry` in `gui/app.py`, costanti `SESSION_IDLE` e `SESSION_REMEMBER`): prima il cookie firmato si rinnovava a ogni
pagina e non scadeva mai. Dalla 3.36.2 il cookie si chiama `icloudcontrol_session` (tema e lingua
`icloudcontrol_theme`/`icloudcontrol_lang`): i cookie non distinguono la porta, e con il nome predefinito di Flask («session»)
un'altra app sullo stesso indirizzo, per esempio il Raccoglitore su :8592, sovrascriveva la sessione e si usciva da soli.

La GUI (Flask, nello stesso container) mostra due sezioni con intestazione — 📷 Foto iCloud (icloudpd) sopra, 📁 iCloud Drive sotto — e un riquadro per container: stato del container, giorni al rinnovo del cookie, Apple ID,
cosa scarica (libreria PrimarySync o SharedSync-…, album), cartella, chat Telegram, ultimo evento. Azioni: **Rinnova accesso Apple** (fino alla 3.47.2 «Riautentica»),
**Invia codice** (alternativa a Telegram), azioni rapide **↻ Riavvia** (fa partire subito un giro), **■ Ferma**, **▶ Avvia** e **📜 Log**, **Impostazioni** (libreria, album, struttura cartelle, chat,
giorni di promemoria: aggiorna `/config/icloudpd.conf`, il template Unraid e riavvia), **Rimuovi dalla GUI**. **Nuovo utente** (dalla 2.4 solo container
📁 **iclouddr**, mandarons/icloud-drive: i container icloudpd esistenti restano gestibili ma non se ne creano più) crea cartelle, template Unraid e
container scrivendo `config.yaml`: iCloud Drive sotto `/mnt/user/documents/<Persona>/iCloud Drive` (cartelle da saltare, default `Home`),
e a scelta le foto personali (libreria `PrimarySync`, `%Y/%m`, nomi `simple`) sotto `/mnt/user/media/photos/<Persona>/iCloud/Personale`
montate su `/icloud/photos/all`; controllo ogni 30 minuti (foto ogni ora), nessuna porta pubblicata: lo stato si legge qui e la variabile
`ENV_CONFIG_FILE_PATH=/config/config.yaml` senza la quale l'immagine legge un config vuoto; poi il primo login manuale
`docker exec -it iclouddr-<nome> /bin/sh -c "su-exec abc icloud --username=<apple id> --session-directory=/config/session_data"` (password, codice, `y` al keyring).
Utenti e alias stanno in `/app/config.json`, condiviso con il bot; ogni utente ha `type` (`icloudpd` o `iclouddrive`), `container`, `label`, `chat_id` e, per iCloud Drive, `apple_id` e `person`. La GUI non ha autenticazione: tenerla in LAN o dietro un proxy.

### Spedizioni e Apple Wallet (dalla 3.32)

Scheda **Spedizioni**: le spedizioni **ancora da consegnare** trovate nella posta che iclouddr già copia (ultimi 30 giorni,
candidati dall'indice di ricerca), più quelle aggiunte a mano. Amazon è escluso, anche quando consegna un altro corriere,
perché Wallet lo segue già da solo. L'eccezione sono i pacchi da ritirare a un punto (3.35.2): Wallet di suo non mostra il codice, qui
arrivano con codice di ritiro e codice a barre Code 128, come nell'email. Le spedizioni consegnate, i resi e le vendite non entrano.

**Ordini dell'Apple Store (3.35.7).** Entrano dalla conferma («Stiamo elaborando il tuo ordine W…», mittente
`…@orders.apple.com`), prima ancora della spedizione: in Wallet sono «In preparazione», con l'articolo e la consegna
prevista scritti nell'email, senza corriere né tracking inventati. L'email di spedizione aggiunge corriere e tracking allo
**stesso** ordine Wallet (la chiave è il numero d'ordine W…, mai un secondo ordine per il corriere); da lì lo stato arriva
anche dalla pagina del corriere, quando c'è un adattatore. «Gestisci l'ordine» apre la pagina dell'ordine sull'Apple Store.

**Raccoglitore di famiglia (3.37.0, facoltativo).** Con la stessa chiave in `/app/state/raccoglitore.key` (600, almeno 32
caratteri) e nel connettore «Spedizioni (iCloud Control)» del Raccoglitore, la voce «iCloud Control» del Raccoglitore entra qui
con lo stesso profilo (`/sso`, gettone monouso firmato, 60 secondi) e la sua Home mostra il meteo chiesto a
`/api/ext/v1/weather` (richiesta firmata). Senza chiave le due pagine non esistono.
Dalla 3.39.0 anche le coordinate dei luoghi dei viaggi (`/api/ext/v1/geocode?q=&kind=`, Maps Server API di Apple con la
chiave MapKit delle Spedizioni, risultati anche vuoti tenuti in `state/applemaps.db`) e l'immagine della mappa di un viaggio
(`/api/ext/v1/map?pts=lat,lon,colore,glifo|…&path=lat,lon|…&size=&scheme=`, Maps Web Snapshots con l'URL firmato: al più 10
segnaposti con glifo di un carattere, limite di Apple; la linea dell'itinerario in `path`, fino a 100 punti; al più 640 px).
Dalla 3.40.0 anche più linee in `lines` (`RRGGBB[,spessore][,d]:lat,lon|…;…`, `,d` = tratteggiata; al più 10 linee e 80
punti in tutto, limiti di Apple): i voli ad arco, i treni e gli spostamenti via terra di colori diversi.
Stesse richieste firmate del meteo; senza chiave del Raccoglitore o senza chiave MapKit rispondono 404.

**Spedizioni di Parcel (3.36.0, facoltativo; una chiave per persona dalla 3.59.0).** Chi ha Parcel Premium genera la chiave
API su web.parcelapp.net e la incolla in **Profilo e amministrazione › persona › Spedizioni di Parcel** (la propria; l'ammini-
stratore le vede e le cambia tutte anche in **Configura Wallet › Spedizioni di Parcel**, una riga per persona). L'app iPhone
usa `POST /api/bridge/v1/persons/<nome>/parcel` con `{"key": "…"}` o `{"remove": true}`. Per ogni chiave, a ogni giro (al
massimo una lettura ogni 10 minuti; Parcel ne concede 20 all'ora per chiave) iCloud Control legge
`deliveries?filter_mode=recent`:
- una consegna che conosce già dalla posta **non diventa un doppione**: il numero di tracking viene confrontato senza
  spazi né trattini, anche come suffisso (GLS «12345678» = «ZZ12345678») e con il tracking del corriere o il numero
  d'ordine; prende eventi e stato da Parcel, ma solo se più recenti dell'ultima notizia della posta, e una consegna
  conclusa non torna indietro; lo stato messo a mano resta;
- le altre **in arrivo** entrano nella scheda e in Wallet della persona della chiave (fonte «Parcel»); le consegne già
  concluse, quelle senza stato e quelle Amazon (Wallet le segue già) non vengono aggiunte.

Le chiavi stanno in `/app/wallet-orders/parcel/<Persona>.key` (600), con il conteggio delle letture in
`state/parcel-budget-<Persona>.json`; non si rileggono dalla pagina né dall'API e si cancellano con «Rimuovi la chiave». La
chiave unica delle versioni precedenti (`parcel.key`) passa da sola alla persona che ne era titolare.

**Negozi che nominano il corriere solo nel testo (3.59.0).** Un'email con le parole tipiche delle spedizioni nell'oggetto
(«out for delivery», «shipped», «spedito», «in consegna»…) viene letta anche se il mittente non è un corriere o un negozio
noto; diventa una spedizione se il testo cita un corriere per nome e dà un numero nel formato di quel corriere (esempio:
Mimeo Photos con «Carrier: FedEx … Tracking number: …»).

- **Layout come un'app di tracking.** A sinistra l'elenco: icona colorata per stato, nome (negozio o mittente,
  rinominabile), ultimo evento e consegna prevista. A destra il dettaglio:
  - tracking e corriere;
  - cronologia con giorno, luogo e fonte (corriere o email), con «Vedi la cronologia completa»;
  - mappa Apple Mappe con il percorso fra i luoghi degli eventi e la destinazione o il punto di ritiro (dalla 3.66.0 solo Apple
    Mappe: senza la chiave MapKit niente mappa).
- **Filtri e persone:** filtri comuni, più corriere e stato, con la colonna delle persone: l'amministratore vede tutti,
  un utente solo sé.
- **Azioni:** pagina pubblica del corriere, Aggiungi a Wallet, Aggiorna, Consegnata, Togli, Aggiungi a mano, Controlla ora.
  Il nome si cambia con un **doppio clic sul titolo** (Invio o uscita dal campo salva, Esc annulla; dalla 3.35.1, prima era
  un riquadro «Rinomina»); il corriere sta subito dopo il numero di tracking.
- **Corrieri:** parser deterministici per GLS, BRT, Poste, InPost, UPS e DHL, anche con email inoltrate da Vinted o dai
  negozi. Per GLS ci sono anche gli eventi veri della **pagina pubblica di tracking** (la stessa di «Monitora»): un
  controllo ogni 30–60 minuti, senza login né API private.
- **Codici e QR di ritiro (3.32.3):** PIN letto dalle email (Poste, InPost, BRT) e QR mostrato nella scheda. Per BRT il
  QR è generato dal testo che BRT mette nell'immagine; per Poste e InPost è l'immagine originale dell'email. In Wallet il
  ritiro ha il PIN nelle note e il QR vero: BRT dal testo, Poste e InPost leggendo l'immagine con `libzbar` (pacchetto
  `zbar` nell'immagine, dalla 3.34.1).
- **Wallet Orders:** pacchetti `.order` firmati con il certificato **Order Type ID** del proprio account Apple Developer.
  - Il web service ufficiale di Apple risponde su **`/v1/*`, fuori dal login**: Wallet lo chiama da solo, con un token
    per ordine. Senza configurazione risponde 404.
  - A ogni spedizione nuova, la persona riceve nella sua casella iCloud un'email con il `.order` allegato: si apre
    sull'iPhone e si tocca «Aggiungi». Poi gli aggiornamenti arrivano con un push APNs.
- **Procedura guidata** («Configura Wallet», solo amministratore), pensata per chi installa iCloud Control da zero con i
  suoi identificativi:
  1. Order Type ID, Merchant ID e Team ID;
  2. chiave e richiesta di certificato generate **nel container** (la chiave non esce mai);
  3. caricamento del `.cer`, con l'intermedio WWDR scaricato da apple.com e la verifica di UID, Team, scadenza e chiave;
  4. indirizzo pubblico HTTPS e tunnel, con la prova di `/v1` da Internet;
  5. email automatiche e frequenza;
  6. prova sull'iPhone.
- **Cloudflare Access:** davanti a iCloud Control serve un'applicazione Access **separata** con policy **Bypass** solo per
  il percorso `/v1` dello stesso hostname, più un'eccezione per `/v1` nel WAF se c'è un blocco per paese. Il resto resta
  protetto.
- **Dove stanno i dati:** certificato e chiave in `/app/wallet-orders` (appdata, 600), mai nell'immagine. Database in
  `/app/state/shipments.db`, configurazione nella sezione `shipments` di `/app/state/settings.json` (oppure le variabili
  `WALLET_ORDER_TYPE_ID`, `WALLET_MERCHANT_ID`, `WALLET_TEAM_ID`, `WALLET_URL`, `SHIP_EMAIL`, `SHIP_DAYS`, `SHIP_INTERVAL`).
- **Codice e documenti:** `gui/bridge/` e `gui/wallet_orders/` (dal 30/11/2026 si modificano qui: il repository privato
  `sidimam/wallet-shipment-bridge` è stato unito e archiviato), prove in `tests/` (`python3 tests/test_wallet_orders.py`,
  `test_parsers.py`, `test_sync.py`), script della fase di prova in `tools/wallet-poc/`, documenti di progetto in
  [`docs/wallet/`](docs/wallet/README.md).

### Colonna delle persone, Riepilogo unico, Profilo e amministrazione, Pulizia e Cestino (3.24–3.25)

- **Colonna a sinistra in ogni scheda** (Riepilogo, Files, Posta, Calendario, Contatti, Promemoria, Note, Foto, Cerca, Profilo):
  «Vista unica» oppure una persona; sotto, dove servono, le viste condivise (Famiglia, Festività, librerie foto condivise). La scelta
  resta passando da una scheda all'altra (sessione). L'amministratore vede tutte le persone, un utente solo sé stesso. Su schermi
  stretti la colonna diventa una fila di pulsanti in alto. Ha preso il posto dei selettori «Tutti / persona» dentro le pagine.
- **Riepilogo di una persona (3.34.2):** il riquadro Foto conta anche le librerie condivise che scarica il suo account (per
  Simone la libreria Famiglia), numero e spazio su disco; nella vista unica Famiglia resta una voce a parte.
- **La scheda Utenti è dentro il Riepilogo**: in vista unica, sotto riquadri e grafici, le schede di tutte le persone (stato,
  Riavvia/Ferma/Log, spazio sul NAS, servizi dell'account con percorsi e frequenze, Immich, ultima riga di log, riavvio automatico,
  ultimo evento); scegliendo una persona, i suoi numeri e la sua scheda con più dettagli: giri di sincronizzazione, riavvii automatici,
  ultime righe di log. `/users` porta al Riepilogo.
- **Profilo e amministrazione**: per ogni persona (tutte per l'amministratore, la propria per un utente) account collegati, sessione
  Apple (2FA) e impostazioni del container; poi le sezioni di amministrazione. Le etichette sono brevi e ogni spiegazione sta dietro la «i»
  (anche l'avviso «copia di iCloud Drive» in Files).
- **Immagine del profilo** (3.66.0): ogni persona carica la sua in «Il mio profilo» (prima sezione); l'amministratore anche per
  gli altri, dalle righe dei Profili in Amministrazione (Carica/Cambia, Rimuovi). JPEG, PNG, WebP o HEIC dell'iPhone fino a
  25 MB: `gui/avatar.py` la riduce con libvips a un quadrato di 256 px centrato sul soggetto, ruotata dall'EXIF e senza
  metadati (posizione compresa), in `/app/state/avatars/<profilo>.jpg`; servita solo a chi ha fatto l'accesso da
  `/avatar/<profilo>.jpg`. Si vede in alto accanto al nome, nella colonna delle persone e nelle righe dei Profili; senza
  immagine resta l'iniziale. Eliminando un profilo si elimina anche la sua immagine.
- **Stato dei servizi** (3.28.0, solo amministratori, prima sezione di Amministrazione): Apple (iCloud), Google e Microsoft dalle pagine di stato pubbliche (`system_status_it_IT.js` di Apple, `appsstatus/dashboard/incidents.json` di Google, `status.cloud.microsoft/api/posts/m365Consumer`), lette al massimo ogni 5 minuti (`gui/svcstatus.py`) e caricate dopo la pagina. Per ogni fornitore: chi lo usa (Apple = ogni persona con un container iCloud; Google/Microsoft = account collegati Gmail/Outlook), i servizi che ci riguardano (Apple: accesso, Drive, Foto, Mail, Calendario, Contatti, Note, Promemoria, iCloud.com; Google: Gmail, Calendar, Sign In, Drive; Microsoft: Outlook.com, Microsoft 365 consumer, OneDrive), eventi aperti e risolti nelle ultime 24 ore, gli altri servizi con problemi e il link alla pagina ufficiale. Un fornitore con un problema si apre da solo; «Aggiorna ora» rilegge le fonti. Server IMAP generici: nessuna pagina di stato pubblica. Dalla 3.29.0 avvisa anche su Telegram (interruttore in Notifiche Telegram, acceso di base) quando un servizio usato passa a «problema» o «interruzione» e quando torna regolare: controllo ogni 5 minuti (`SVC_INTERVAL`), un messaggio solo al cambio di stato (ricordato in `/app/state/svc_alerts.json`), ore silenziose rispettate, **solo nella chat privata del bot** (id positivo): con un gruppo o senza chat non parte nulla, mai il ripiego sul gruppo di famiglia. Fonte che non risponde = nessun avviso; fornitori senza account = nessun avviso. Dalla 3.30.0 `GET /api/svc_summary` (senza login, come `/healthz`: solo dati pubblici) dà il riassunto in JSON — `{"apple": {"state", "text", "problems"}, "google": …, "microsoft": …, "when"}` — per la carta di Homepage.
- **Pulizia e Cestino** (dalla 3.25 in fondo alla colonna a sinistra di Files, Foto, Posta, Note, Promemoria, Calendario e Contatti;
  in Files anche nella barra). Confronto per contenuto (stessa dimensione + stesso SHA-1, calcolato solo dove le dimensioni coincidono).
  - **File e Foto**: *Doppioni da eliminare* (non più su iCloud, ma con una copia identica che resta: su iCloud o in un'altra cartella /
    in Archivio; preselezionati), *Esistono solo qui* (non più su iCloud e nessun'altra copia), *Copie in altre cartelle* / *Copie in
    Archivio* (identiche a un file o a una foto ancora su iCloud). Servono gli elenchi di iclouddr ≥ 0.2.9.
  - **Posta** (dalla 3.25.3 guarda lo stato di mbsync in `<appdata>/pim-state/<account>/mbsync`, che dice quale file del NAS corrisponde
    a un messaggio sul server): *Doppi solo sul NAS* (stesso Message-ID nella stessa cartella, ma la copia in più non è legata a nessun
    messaggio del server, per esempio una cartella scaricata due volte: resta quella che è su iCloud; preselezionati), *Cancellati dal
    server* (flag T del Maildir: esistono solo qui) e *Doppi anche su iCloud* (solo elenco: il messaggio è due volte sul server, si toglie
    da Mail e al giro dopo la copia del NAS passa in *Cancellati dal server*). Una copia che sta sul server non viene mai proposta: il
    NAS è uno specchio in sola lettura (mbsync `Sync Pull`).
  - **Note, Promemoria, Calendario, Contatti**: sono copie esatte di iCloud (ciò che si cancella su iCloud sparisce anche qui; cancellarlo
    solo qui lo farebbe tornare), quindi la pulizia elenca i doppioni che stanno su iCloud, da sistemare dall'iPhone o da iCloud.com.
    Niente pulsante di eliminazione: il sync è a senso unico. Gli eventi contano come doppi solo nello stesso calendario (dalla 3.25.3,
    mostrato per nome).
  - Dalla 3.25.6 anche la preparazione (lettura dell'elenco di iCloud) gira in background: il pannello risponde subito e la barra parte; il percorso reale si calcola una volta per radice invece che per ogni file (Sofia: da 145 a 18 s con il NAS carico).
  - Si elimina solo ciò che l'analisi ha trovato (il server accetta solo gli indici dei risultati), sempre nel cestino della share
    (`documents/.cestino-dashboard` o `media/photos/.cestino-dashboard`), con Annulla.
  - **Cestino**: elenco dei lavori (data, elementi, file, spazio, da dove venivano, quando scade), *Ripristina* nel posto originale (dalla
    3.25 ogni lavoro ha un `manifest.json` con l'origine; per quelli più vecchi si ripristina in `Ripristinati dal cestino`) ed
    *Elimina per sempre*. Dopo 30 giorni si svuota da solo. Un utente vede solo i lavori delle proprie cartelle.

### Log e blocchi (dalla 2.1)

Per i container iCloud Drive il riquadro mostra lo stato di ogni **giro** (Drive e Foto), ricavato dalle righe `Syncing drive...` /
`Drive synced` e `Syncing photos...` / `Photos synced` delle ultime 48 ore: «in corso dalle 17:19 (14 min) · l'ultimo è durato 55 min»
oppure «completato 18 min fa in 0 min», più l'ora dell'ultima riga di log. Un giro in corso da più del **doppio dell'ultimo giro completo**
(minimo un'ora), o nessuna riga di log da più di due intervalli di sincronizzazione, accende **⚠️ sembra bloccato**: di solito basta
**↻ Riavvia** (la sessione Apple resta valida, nessun codice). Caso reale del 3 nov 2026: un giro su un iCloud Drive con 8.500 cartelle
(libreria Calibre) è rimasto appeso quattro ore su una richiesta ad Apple, con il container acceso e nessun traffico.

**📜 Log** apre l'ultima parte del log del container (100–5000 righe) con errori in rosso e avvisi in arancione, ricerca, filtro «solo errori»,
aggiornamento automatico ogni 15 s e download del file. Per default nasconde gli errori innocui ripetuti a ogni giro (file che iCloud elenca
ma non lascia scaricare, come i database dei password manager, e foto senza versione alternativa), con il conteggio delle righe nascoste.

### Riavvio automatico dei giri bloccati (dalla 2.5)

`mandarons/icloud-drive` a volte resta appeso a metà giro su una connessione morta: nessuna riga di log, rete e CPU ferme, e non
riparte da solo. Ogni 2 minuti il dispatcher guarda i container iCloud Drive accesi con un giro in corso e li **riavvia** se:

- negli ultimi 10 minuti hanno ricevuto meno di 5 MB, **inviato meno di 100 KB** e usato meno di 1 s di CPU, oppure
- il giro dura da più di 4 ore (o di 3 volte l'ultimo giro completo, se più lungo) **e non sta scaricando** (meno di 50 MB negli
  ultimi 10 minuti; dalla 3.19.4: prima il limite interrompeva anche i giri lunghi che scaricavano gigabyte).

Dalla 3.56.2 conta anche quanto il container **invia**: mentre elenca le cartelle di Drive iclouddr manda una richiesta ogni
1–2 secondi (circa 1 MB in 10 minuti) anche quando Apple risponde piano e la CPU resta sotto 1 s; un giro appeso su una
connessione morta manda solo qualche ACK, anche se in arrivo c'è un filo di keep-alive. Prima la regola riavviava i giri lenti ma
vivi (Simone 6 volte fra il 14 e il 16/12) e ogni riavvio rifaceva l'elenco da zero.

Dalla 3.19.4 non c'è più la regola «lento e quasi fermo» della 3.19.1 (doppio del solito con meno di 5 s di CPU e 20 MB in
10 minuti): mentre elenca le cartelle iclouddr aspetta Apple a ogni richiesta e consuma 2–4 s di CPU ogni 10 minuti anche quando
lavora, quindi la regola riavviava giri sani (Sofia 3–4 volte al giorno) e ogni riavvio rifaceva il giro da zero. Il blocco vero
(risposte di Apple «a goccia») lo chiude iclouddr ≥ 0.2.8 da solo dopo 300 s. Per vedere cosa sta facendo un giro:
`unraid/stackdump.py` del repository iclouddr con `sys.remote_exec` (Python 3.14, `docker exec -u abc`).

Al massimo 3 riavvii in 6 ore per container: dopo, un avviso Telegram alla chat predefinita e niente più riavvii automatici per 6 ore.
Gli interventi sono in `/app/state/autoheal.json` e nella scheda dell'utente («Riavvio automatico»). Dalla 3.31.0 la scheda mostra «sospeso fino alle …» in rosso solo mentre la sospensione è in corso (3 riavvii nelle ultime 6 ore); dopo diventa «attivo · ultima sospensione il …, finita». Non interviene durante una
riautenticazione né sui container fermati a mano. Variabili (facoltative): `AUTOHEAL=0` per spegnerlo, `AUTOHEAL_CHECK_S` (120),
`AUTOHEAL_IDLE_MIN` (10), `AUTOHEAL_MAX_CYCLE_H` (4), `AUTOHEAL_MAX_RESTARTS` (3).

Dalla 2.4.1 la pagina principale legge i log una sola volta per container (in parallelo, cache di 15 s): prima impiegava ~7 s.

### Notifiche (dalla 2.6)

Gli avvisi automatici del dispatcher si impostano dalle variabili del template Unraid:

| Variabile | Default | Effetto |
|---|---|---|
| `TELEGRAM_CHAT_ID` | vuoto | Chat degli avvisi automatici; vuoto = `default_chat_id` di `config.json`. La chat scelta in Amministrazione → Notifiche ha la precedenza (dall'8/11/2026: la chat privata del bot, non il gruppo di famiglia) |
| `NOTIFY_AUTOHEAL_RESTART` | `1` | Un messaggio a ogni riavvio automatico di un iclouddr bloccato |
| `NOTIFY_AUTOHEAL_GAVE_UP` | `1` | Avviso quando un container si blocca 3 volte in 6 ore e i riavvii si sospendono |
| `NOTIFY_QUIET_HOURS` | `23:00-07:30` | In questa fascia gli avvisi si accodano (`/app/state/notify_queue.json`) e arrivano insieme in un solo messaggio alla fine; vuoto = sempre subito |

`TELEGRAM_TOKEN` e `ALLOWED_CHATS` (le chat da cui il bot accetta comandi) restano come prima. Le risposte ai comandi del bot e
della GUI non passano dalle ore silenziose: arrivano sempre subito alla chat che le ha chieste.

**Avvisi anche per email (dalla 3.41).** Gli stessi avvisi automatici (riavvii e blocchi dei container, stato dei servizi
esterni) partono anche per posta verso gli indirizzi scelti in Amministrazione → Notifiche → «Email per gli avvisi automatici»
(o `NOTIFY_EMAIL`, separati da virgola; vuoto = nessuna email). Le email partono subito anche nelle ore silenziose. Il server
si configura con le variabili qui sotto, meglio in un `--env-file` in `/boot/config/secrets` che nel template; senza `SMTP_HOST`
o `SMTP_FROM` l'invio è spento. Pulsante «Invia un'email di prova» accanto a quello di Telegram. Codice in `gui/mailer.py`
(smtplib, in un thread per gli avvisi: un server lento non ferma l'autoheal; gli errori vanno nel log, senza la password).

| Variabile | Default | Effetto |
|---|---|---|
| `SMTP_HOST` | vuoto | Server SMTP (iCloud: `smtp.mail.me.com`); vuoto = niente email |
| `SMTP_PORT` | `587` | Porta |
| `SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (porta 465) o `none` |
| `SMTP_USER` / `SMTP_PASSWORD` | vuoti | Accesso (iCloud: l'Apple ID e una password specifica per le app) |
| `SMTP_FROM` | vuoto | Mittente, es. `iCloud Control <icloud@tuodominio.it>` (iCloud: un indirizzo del dominio personalizzato o un alias) |
| `NOTIFY_EMAIL` | vuoto | Destinatari iniziali; quelli salvati nella GUI hanno la precedenza |

### Chiavi Immich per libreria, dalla scheda dell'utente (dalla 3.19)

- In **Utenti → (persona) → Immich** ci sono le librerie di foto della persona (es. Simone: *Personale* e *Famiglia*), ognuna con
  lo stato «chiave API» o «lettura diretta», e **+ Aggiungi una chiave Immich**: si sceglie la libreria e si incolla una chiave
  con il solo permesso `asset.read`, creata in Immich dall'utente proprietario di quella libreria (per *Famiglia* l'utente
  Immich «famiglia@…»). La chiave viene provata subito, mai mostrata, e salvata per libreria in `/app/state/immich.json` (600).
- La ricerca è mista: le librerie con la chiave usano l'API ufficiale di Immich (solo le foto di quella libreria), quelle senza
  la lettura diretta dell'analisi di Immich; i risultati si alternano. Anche con una sola chiave si cerca sempre in tutte le foto.
- In Amministrazione resta l'indirizzo di Immich e il riepilogo di quali librerie hanno la chiave.

### Spazio nel cloud (dalla 3.56)

Nella scheda di ogni persona, sotto «Spazio sul NAS», la sezione «Spazio nel cloud» mostra una barra per servizio con la
percentuale usata: verde, gialla dall'85% (o se il servizio dice «quasi pieno»), rossa dal 95% o se è pieno. **iCloud**: Foto e
video, iCloud Drive e documenti, Backup, Posta e Messaggi della persona, più «Altri della famiglia» se il piano è condiviso;
dietro la (i) l'uso di ogni familiare. **Google**: uno spazio solo per Gmail, Google Drive e Google Foto. **OneDrive**: file e
cestino. Anche la posta IMAP con quota. Nella campanella arriva un avviso dal 90% (rosso dal 98% o pieno), uno solo per il piano
iCloud di famiglia. I dati li legge iclouddr ≥ 0.4.6, in sola lettura e con gli accessi che ha già: iCloud una volta al giorno
con la sessione di note e promemoria, Google, OneDrive e IMAP ogni 6 ore.

### Viaggi: Cloudflare aperto ad altri paesi per un periodo (dalla 3.60)

Se le regole custom del WAF di Cloudflare ammettono da fuori solo l'Italia (per esempio `(ip.src.country ne "IT" or …) →
Block`), in **Profilo e amministrazione › Viaggi** si scrive un viaggio: partenza, ritorno, uno o più paesi (codici ISO di 2
lettere, es. MY, CN) e una nota. Dal giorno prima della partenza al giorno dopo il ritorno iCloud Control riscrive **solo la
parte sul paese** di ogni regola del ruleset `http_request_firewall_custom` che esclude i paesi diversi dall'Italia
(`ip.src.country ne "IT"` → `not ip.src.country in {"IT" "CN" "MY"}`), poi la rimette esattamente com'era. Il resto
dell'espressione, l'azione, la descrizione e l'ordine delle regole non cambiano; l'Italia non si toglie mai. Il controllo gira
ogni 10 minuti e subito dopo ogni modifica (o con «Allinea ora»), ed è idempotente: se l'espressione è già giusta non scrive.
Prima della prima modifica di una regola salva il testo originale della parte sul paese in `state/viaggi.json`. Le regole che
nominano il paese in un altro modo (per esempio `eq "IT"` in una regola Skip) si vedono come «non gestite» e restano come sono.

**Richiudi subito** (dalla 3.61): con un viaggio in corso, il pulsante rosso rimette subito le regole a solo Italia (per
esempio se si perde il telefono); i viaggi restano e «Riapri i viaggi» li riattiva. C'è anche nell'API dell'app.

Su Telegram (`ICLOUD:`) arriva un messaggio solo quando i paesi cambiano («Cloudflare aperto anche a CN, MY fino al 5/1»,
«Cloudflare richiuso: di nuovo solo Italia») o se l'API di Cloudflare dà errore (lo stesso errore al massimo ogni 6 ore);
avvisa anche se un viaggio è in corso e manca il token. La scheda mostra i paesi ammessi ora per ogni regola, letti da
Cloudflare, e l'ora dell'ultimo allineamento. Con una eSIM da viaggio Cloudflare può vedere un altro paese (spesso SG o HK):
conviene aggiungerli al viaggio.

**Token**: uno apposta, su dash.cloudflare.com › Il mio profilo › Token API › Token personalizzato, con il solo permesso
Zona › WAF › Modifica e, in Risorse della zona, solo la zona di casa. Si incolla in **Profilo e amministrazione ›
Impostazioni generali › Token API Cloudflare** (prima di salvarlo iCloud Control prova a leggere le regole e a riscriverne
una identica, per essere sicuro che possa modificarle; resta in `/app/cloudflare/waf.token`, 600, fuori da git) oppure si
passa con la variabile `CLOUDFLARE_WAF_TOKEN`. Il campo non mostra mai il valore: solo se è impostato e l'esito dell'ultima
verifica (pulsante «Verifica»). Niente interruttore: se il token c'è, Viaggi lo usa. Non compare mai in pagina, nei log o nell'API dell'app. Variabili facoltative: `VIAGGI_HOME` (IT),
`VIAGGI_MARGIN` (1 giorno), `VIAGGI_EVERY` (600 s). L'app iPhone usa `GET/POST /api/bridge/v1/viaggi`,
`DELETE /api/bridge/v1/viaggi/<id>` e `POST /api/bridge/v1/viaggi/allinea` (solo amministratori, vedi `docs/bridge-api.md`).

### Campanelle di stato (dalla 3.58)

Ogni servizio della scheda di una persona, ogni gruppo di account, ogni account collegato, la sessione Apple e Parcel hanno
una campanella: **verde** a posto, **arancio** avviso, **rossa** errore, **blu** giro in corso, **grigia** in attesa,
**grigia sbiadita** servizio spento. Toccandola si apre lo stato col motivo (per gruppi e account l'elenco dei servizi con
problemi). La sessione Apple è rossa anche quando i giorni del cookie sono tanti ma Apple non la accetta più (il modulo PIM di
iclouddr segna `sessione_scaduta` e l'impronta del trust token è ancora quella); in quel caso, o con Apple che rifiuta
l'accesso, sono rossi anche iCloud Drive, Foto, Note e Promemoria. L'app iPhone riceve gli stessi livelli in `status` di
`/api/bridge/v1/status` (`level`: off, wait, ok, run, warn, bad; `text`: il motivo).

### Campanella e avvisi (dalla 3.50)

Accanto a «Esci» una campanella dice lo stato di salute: **verde** se non c'è niente da vedere, **gialla** con soli avvisi,
**rossa** con problemi seri, con il numero degli avvisi aperti. Porta alla pagina **Avvisi** (`/avvisi`):
- **rossi:** container mancante o fermo, sessione Apple scaduta, Apple che rifiuta l'accesso (503) o non accetta più la
  sessione (dalla 3.62), note e promemoria non aggiornati, account da ricollegare,
  servizio di un account che non si sincronizza, segreto Microsoft scaduto;
- **gialli:** controllo di salute Docker fallito, sessione Apple a 3 giorni, segreto Microsoft a 30 giorni, documenti di
  Google Drive troppo grandi da esportare (iclouddr ≥ 0.4.3: nome, percorso nel Drive, data di creazione, dimensione quando
  Google la indica, link per aprirli).

«Presa visione» (anche per tutti) toglie il colore e sposta l'avviso in fondo con chi e quando; «Riapri» lo riporta su. Un
avviso torna aperto da solo se cambia (un file in più, un errore diverso, da giallo a rosso); la presa visione di un avviso
sparito si cancella dopo un giorno. Gli avvisi si ricalcolano al massimo una volta al minuto; gli amministratori vedono
tutto, gli altri profili solo la propria persona. Prese visione in `state/alerts-ack.json`, logica in `gui/alerts.py`.

**Sul nome della persona (dalla 3.62).** Nella colonna «Vista» a sinistra ogni persona con un problema ha un pallino rosso
(errore) o arancione (avviso) sull'iniziale e, sul computer, il problema più grave sotto il nome («+n» se ce ne sono altri,
l'elenco intero passando sopra il nome). Gli errori restano finché il problema c'è, anche dopo la presa visione; gli
avvisi arancioni spariscono con la presa visione.

### Pausa dei drive (dalla 3.63, con iclouddr 0.4.8)

Nella scheda della persona, accanto alla campanella di **iCloud Drive**, **Google Drive** e **OneDrive**, l'interruttore
«In pausa» ferma i giri di quel drive: i file già scaricati restano, foto, posta, calendari, contatti, note e OneNote
continuano. La riga diventa grigia con «In pausa dal …». Togliendo la pausa Google Drive e OneDrive ripartono nei
prossimi minuti, iCloud Drive al giro successivo (entro l'intervallo, di solito 30 minuti). La scelta sta in `/config/pausa.json`
del container iclouddr; un profilo «Utente» mette in pausa solo i propri drive. Anche dall'app iPhone
(`POST /api/bridge/v1/persons/<nome>/drive-pausa`).

### Livello di sicurezza (dalla 3.47)

In Amministrazione, la sezione **Livello di sicurezza** dà un punteggio da 0 a 100 a tutto l'impianto: iCloud Control,
container iclouddr e app iPhone. Ha un livello (alto da 90, medio da 65, basso con un rischio grave) e una riga per
controllo con una (i) che spiega il dettaglio e cosa fare.

I controlli leggono lo stato vero a ogni apertura (`gui/posture.py`, fatti in `posture_facts()`):
- **accessi:** profili con password o Pocket ID, secondo fattore degli amministratori, solo passkey da fuori;
- **iCloud Control:** niente comandi in una shell; cookie, header di sicurezza e CSRF; server di produzione; root con il
  socket Docker (dalla 3.54: **rischio** con il socket montato o con un proxy che non filtra, attenzione con mount larghi,
  senza limite di memoria, senza `no-new-privileges` o senza `--cap-drop=ALL`, ok con il proxy dell'installazione
  irrobustita qui sotto); server gunicorn e CSP con nonce (3.53); ogni profilo vede solo la propria persona
  (dalla 3.52: il nome di una persona lo cambia solo un amministratore e due persone non possono averlo uguale, perché i
  permessi di un profilo «Utente» seguono quel nome); permessi dei segreti OAuth e scadenza del segreto Microsoft;
- **iclouddr:** porte pubblicate, versione dell'immagine, permessi di `pim-accounts.json`, account Gmail/Outlook con
  password per app, nomi di file che restano nella cartella (dalla 3.52: serve iclouddr 0.4.4, che non lascia uscire un
  nome come `..%2F..%2Fx` dalla cartella della persona);
- **app iPhone:** dispositivi non visti da 60 giorni, conferma del collegamento, chiave APNs.

Lo stesso JSON è in `/admin/sicurezza.json` e, per l'app iPhone, in `/api/bridge/v1/sicurezza` (solo amministratori).

Riepilogo per Homepage (dalla 3.51): `GET /api/sicurezza/riepilogo` con `Authorization: Bearer <POSTURE_TOKEN>` risponde solo
con i numeri (`app, versione, punteggio, livello, ok, attenzione, problemi, quando`). `POSTURE_TOKEN` arriva dal template con
`--env-file=/boot/config/secrets/posture-icloudcontrol.env`; vuoto → 404, sbagliato → 401 (conta come tentativo fallito del
login). Il token apre solo questo endpoint. Contratto comune alle app di casa: RepoCasa `docs/sicurezza/riepilogo-homepage.md`.
Con `?ambito=iclouddr` (dalla 3.52) dà lo stesso contratto per i soli controlli dei container iclouddr (`app` = «iclouddr»,
`versione` = la più vecchia fra i container), per una carta a parte in Homepage; un altro ambito → 404.

### Confronto con iCloud, cestino e ripristino (dalla 3.42)

Scheda **Confronto** (`/allinea`). Per ogni persona e per ogni ambito (iCloud Drive, Foto, Posta, Note, Promemoria,
Calendario, Contatti) dice quanti elementi sono **solo nel cloud** (iCloud, Gmail, Outlook), **solo su Unraid**, **in
entrambi** o **diversi** (stesso file, dimensione diversa), con il dettaglio per cartella, lista o account e il singolo
elemento. Le spiegazioni sono dietro le (i).

**Allinea a iCloud** porta nel cestino ciò che il cloud ha cancellato, per elemento (caselle nel dettaglio), per ambito,
per persona o per tutta la famiglia. Si fa solo dal pulsante: il confronto si aggiorna da sé ogni 10 minuti ma non sposta mai
niente da solo. Le novità pronte arrivano su Telegram ed email come **riepilogo** (dalla 3.47): al più uno al giorno dalle
9 in poi, oppure uno alla settimana o mai (Confronto › Impostazioni › «Avvisi delle novità»), e ogni elemento si annuncia
una volta sola.

Sicurezze (dati di famiglia):
- un elenco del cloud fallito, vuoto o parziale non conta mai come «cancellato»: serve l'elenco 2 di iclouddr ≥ 0.3.0 con
  `complete: true`; un calo di oltre il 30% rispetto all'elenco completo precedente rende l'elenco sospetto;
- file e foto sono pronti solo dopo **due elenchi completi di fila** senza di loro; la posta quando il server l'ha
  cancellata (flag `T`) o quando la cartella manca da due conteggi completi del server; note, promemoria, eventi e contatti
  quando iclouddr li ha messi in `.cancellati-da-icloud`;
- prima di ogni spostamento c'è una **prova a secco** che mostra cosa succederebbe; il piano vale 30 minuti, solo per chi
  l'ha fatto, e all'esecuzione ogni elemento viene ricontrollato (se nel frattempo è tornato su iCloud resta dov'è);
- **soglia di sicurezza** per persona e ambito: oltre il più grande fra 20 elementi e il 2% dell'ambito l'operazione si
  ferma, non sposta niente e avvisa; si va avanti solo spuntando la conferma esplicita (dalla 3.64 anche dal Registro,
  con «Sposta comunque»);
- un elemento solo su Unraid non ancora confermato (arancione) dice perché e si può togliere solo scegliendolo uno per uno,
  con «Rimuovi comunque da Unraid» e una conferma che spiega il rischio (dalla 3.64); mai in blocco;
- il cestino tiene gli elementi per i giorni della retention e avvisa 7 giorni e 1 giorno prima che si cancellino per
  sempre, ricordando che non sono più in iCloud (quella nel cestino è l'unica copia);
- solo spostamenti dentro la stessa share, nessun chown ricorsivo (le cartelle nuove prendono il proprietario di quella sopra).

Dalla 3.43 tutto questo c'è anche nell'**app iPhone** (build 11): Controllo › *Confronto con iCloud*, con riquadri e
capsule colorate, dettaglio per ambito e scelta dei singoli elementi, prova a secco con soglia e conferma, cestino con
filtri, ripristino ed eliminazione, registro e (solo amministratori) impostazioni. Passa da `/api/bridge/v1/allinea/*`
con le stesse regole della pagina: un utente vede e allinea solo la persona del suo profilo, un amministratore tutte.
Dalla 3.55 (app build 15) ogni elemento «solo su Unraid», «diverso» o nel cestino ha l'**anteprima** (occhio → Quick Look:
foto, video, PDF, documenti; la posta come testo semplice). Dopo «Sposta nel cestino» i file escono subito anche dall'indice
di ricerca, così il Confronto non li rimostra fino alla scansione dopo.

Dalla 3.64 i riquadri dei **Totali** e le capsule sotto ogni persona si toccano: aprono l'elenco di quella categoria su
tutta la famiglia (o su quella persona), con persona e ambito su ogni elemento, e da lì si toglie da Unraid. «In entrambi»
resta un numero. Gli errori 400 delle **cartelle condivise** (Apple non lascia elencare le sottocartelle di una cartella
condivisa a chi non è il proprietario, per esempio `Passwords/<persona>`) diventano una riga sola, «Cartella condivisa
Passwords», con la spiegazione dietro la (i). La linguetta «Confronto» della pagina si chiama «Persone».

**Cestino**: `<share>/.cestino-icloud/<persona>/<ambito>/<data>-<lavoro>/…`. La retention si sceglie in Impostazioni da
1 giorno a 6 mesi (vale anche per ciò che è già nel cestino e per il cestino della scheda Files); alla scadenza gli elementi
si cancellano da soli. **Ripristina** (per elemento, per filtro persona/ambito o tutto) rimette su Unraid, mai nel cloud:
file, foto e posta al posto d'origine (e non vengono più riproposti); note, promemoria, eventi e contatti in
`Ripristinati/` accanto alla copia di iCloud, perché nella copia esatta il giro dopo li ricancellerebbe.

**Notifiche** (Telegram con `ICLOUD:` ed email, come gli altri avvisi): spostamenti nel cestino, ripristini, eliminazioni
definitive, blocchi della soglia, nuovi elementi pronti, scadenza fra 7 giorni (retention ≥ 14) e domani (retention ≥ 2).
Il **Registro** tiene ogni operazione con chi l'ha fatta. Stato in `state/allinea.db`, piani in `state/allinea-piani/`.

### Su iCloud o solo sul NAS (dalla 3.21)

Accanto a ogni elemento di Files (file manager e ricerca), Foto, Note, Promemoria, Posta, Calendario, Cerca e nella scheda del
singolo elemento c'è un'icona, con la spiegazione al passaggio del mouse:

| Icona | Significato |
|---|---|
| nuvola blu | **su iCloud** |
| nuvola tratteggiata | su iCloud? non ancora verificato (iclouddr non ha ancora scritto l'elenco) |
| disco arancione barrato | **solo sul NAS, non più su iCloud**: cancellato là, la copia qui è rimasta (o un messaggio cancellato dal server) |
| nuvola arancione con + | **copia in più sul NAS**: su iCloud lo stesso elemento c'è con un altro nome (es. `IMG_3903__original__….HEIC` rimasta da un vecchio schema di nomi, su iCloud `IMG_3903.HEIC`) |
| disco grigio | **solo sul NAS**: non è mai stato su iCloud (Lavoro, iPhone, Archivio delle foto…) |
| nuvola grigia | su un altro servizio (Gmail, Outlook…), non su iCloud |

Come si decide: iclouddr ≥ 0.2.9 scrive a fine giro l'elenco dei file di Drive e delle foto presenti su iCloud
(`/config/elenco-icloud-{drive,foto}.json.gz`). Un file in una cartella sincronizzata è su iCloud se compare nell'elenco,
altrimenti è rimasto solo sul NAS (con `remove_obsolete` spento iclouddr non cancella le copie). Le cartelle fuori da quelle
sincronizzate sono solo sul NAS. Note e promemoria vengono riesportati per intero a ogni giro, quindi sono sempre su iCloud;
posta, calendari e contatti seguono l'account (iCloud o un altro servizio); un messaggio con il flag `T` nel Maildir è stato
cancellato dal server (mbsync: `Sync Pull`, `Expunge None`). L'elenco si rilegge quando cambia, i dati dei container ogni minuto.

### File manager nella scheda Files (dalla 3.20)

La scheda **Files** è un file manager sulle cartelle di ogni persona sul NAS, `/documents/<persona>`: la copia di iCloud Drive
(`iCloud/`) e le altre cartelle (`Lavoro`, `iPhone`, `Pictures`…). Lavora sul disco, non sull'indice; la ricerca resta quella di
sempre (campo Cerca → risultati dall'indice, con filtri). Ogni utente vede solo le proprie cartelle, l'amministratore tutte.

- **Uno o due pannelli** (◫ Affianca, ⌘\) in stile commander, ciascuno con persona, percorso cliccabile, ‹ › indietro/avanti,
  ↑ cartella superiore e filtro sui nomi. Tab passa da un pannello all'altro.
- **Selezione** singola (clic), multipla (⌘/Ctrl-clic, caselle), a intervallo (⇧-clic, ⇧-frecce), tutto (⌘A); frecce, Invio
  per aprire, ⌫ per salire, una lettera salta al primo nome che inizia così.
- **Operazioni**: nuova cartella (F7), rinomina (F2), copia/taglia/incolla (⌘C/⌘X/⌘V, anche fra pannelli e fra persone),
  copia e sposta nell'altro pannello (F5/F6), trascinamento (sposta; con ⌥/Alt copia) su una cartella, sul percorso o
  sull'altro pannello, elimina (⌫ con ⌘, F8, Canc). Menu con il tasto destro. Mai sovrascrivere: un nome già usato diventa
  «nome 2» (spostando) o «nome copia» (copiando nella stessa cartella).
- **Annulla / Ripeti** (⌘Z, ⇧⌘Z) per le ultime 50 operazioni di ogni utente (in memoria: si azzerano al riavvio del container).
  Eliminare **sposta nel cestino** `/documents/.cestino-dashboard/<data>-<lavoro>/`, svuotato dopo 30 giorni (`FM_TRASH_DAYS`);
  annullare una copia o una nuova cartella le rimanda lì, ripetere le rimette a posto.
- Le operazioni girano in background con avanzamento (copie grandi comprese) e un pulsante Annulla nell'avviso.
- **Ordina** per nome, tipo, dimensione, data di modifica, data aggiunta, ultimo accesso, A→Z / Z→A (o clic sulle colonne);
  cartelle sempre in cima. Vista **Elenco** o **Icone** con miniature (foto, HEIC, video, PDF), file nascosti a richiesta (.*).
- **Anteprima** (spazio) a destra: foto, video, audio, PDF, testo, con tipo, dimensione, date (modifica, aggiunta, ultimo
  accesso), percorso, Apri e Scarica. Su Linux la «data aggiunta» è il cambio di stato del file (ctime).
- I file nuovi diventano `nobody:users` (99:100, `FM_UID`/`FM_GID`) come il resto delle share.
- **Nella copia di iCloud le modifiche restano sul NAS**: la sincronizzazione è a senso unico (iCloud → NAS), quindi non arrivano
  su iCloud né sugli altri dispositivi, e al giro successivo iclouddr può rimettere i file com'erano su iCloud. La pagina lo
  ricorda con un avviso quando si è lì dentro (scelta dell'utente del 9/11/2026: tutto modificabile).
- Sicurezza: percorsi risolti e confinati nella cartella della persona (niente `..`, niente collegamenti simbolici verso fuori),
  la radice non si elimina, le operazioni accettano solo richieste JSON dalla pagina, i file HTML/SVG si aprono in sandbox.

### Files, viste, ordine delle schede, ora e meteo (dalla 3.18)

- Schede nell'ordine **Riepilogo, Files, Posta, Calendario, Contatti, Promemoria, Note, Foto, Utenti, 🔍**.
- **Files**: l'iCloud Drive di ogni persona come in Finder (Tutti → persona → cartelle, percorso cliccabile), con campo Cerca
  (testo completo), Filtri (nome, estensione, date, ordinamento) e le cartelle condivise in blu.
- **Selettore di vista** in ogni scheda, ricordato per scheda nel browser: Files *Elenco / Miniature / Dettagli*, Posta e
  Promemoria *Elenco / Dettagli*, Note *Elenco / Schede / Dettagli*, Contatti *Schede / Elenco / Dettagli*, Foto
  *Miniature / Miniature grandi / Dettagli* (il Calendario ha già Anno, Mese, Settimana, Giorno, Agenda).
- **Pagine leggere (dalla 3.65)**: CSS e script comuni in `gui/static/` (`style.css`, `base.js`, `cleanup.js`) e icone in un
  solo `/icons.svg` richiamato con `<use>`. Gli indirizzi portano `?v=<versione>` e il browser li tiene in cache finché la
  versione non cambia. I Contatti mostrano le prime 200 schede, poi «Mostra tutti». Il meteo usa icone a tratto, non emoji.
- **iPhone e iPad (dalla 3.65.1)**: accanto al titolo, in piccolo, le versioni di iCloud Control e di iclouddr lette dai
  container. Il percorso a briciole (scheda › persona › elemento) è la base dei gesti. Nell'app aggiunta alla schermata Home:
  - dal bordo sinistro verso destra si torna indietro di un livello;
  - dal bordo destro verso sinistra si va avanti;
  - giù dalla cima si aggiorna.

  In Safari il gesto dal bordo resta quello del browser. Le finestre si chiudono trascinandole giù.

  Dalla 3.65.2 le pagine sono provate a 375 px (iPhone) e 768 px (iPad mini), in chiaro e in scuro:
  - le righe con etichette (profili, stato dei servizi) sono come le celle di Impostazioni di iOS, con le etichette sotto il nome;
  - la barra delle schede parte dalla prima scheda, con una sfumatura sul bordo da cui ce ne sono altre;
  - nessuna parola spezzata lettera per lettera e nessun elemento fuori dalla scheda.
- **Riepilogo**: ora (che scorre) e data e **meteo solo da Apple WeatherKit** (dalla 3.66.0; prima Open-Meteo, poi WeatherKit
  dalla 3.35.0 con Open-Meteo di riserva): adesso con UV, le **prossime 12 ore**, i prossimi giorni e le **allerte meteo
  ufficiali** della zona (`weatherAlerts` col paese di casa, preso dalle festività scelte, altrimenti IT), le più gravi prima.
  Posizione dalla procedura guidata (o `WEATHER_LAT`, `WEATHER_LON`, `WEATHER_PLACE`), in cache 15 minuti. Servono, in
  Amministrazione → «Meteo del Riepilogo», la chiave `.p8` con il servizio WeatherKit, il Key ID e un identificativo con
  WeatherKit (Team ID quello delle Spedizioni): `gui/weatherkit.py` firma il gettone JWT nel container, la chiave sta in
  `/app/wallet-orders/weatherkit.p8` (600) e il Riepilogo mostra « Meteo» con il link alle fonti, come chiede Apple. Se
  Apple per un po' non risponde resta l'ultimo meteo buono (fino a 6 ore, segnato «non aggiornato»); senza chiave niente meteo
  e l'amministratore vede dove configurarla.
- Contatti uniti fra più rubriche: un nome vero vince sempre su un numero di telefono.
- **Selettore dell'account in ogni scheda** (3.26.0 Contatti, dalla 3.27.0 anche Posta, Calendario, Promemoria, Note e Foto): accanto ai filtri un menu con «Tutti gli account», per ogni persona «tutti gli account» (se ne ha più di uno) e ogni account con il numero di elementi (es. «Simone · iCloud», «Simone · Gmail»); nelle Foto si chiama «Libreria» (Personale, Famiglia, Archivio) e sostituisce il vecchio menu degli album. Parametro `acct` (`Persona/Account` o `Persona/`), che si somma alla persona scelta a sinistra, ai filtri e alla ricerca e resta aprendo una cartella o una lista. Nel Calendario un calendario condiviso conta per ogni persona che lo vede; le festività solo con «Tutti». Files resta per cartelle (gli account di una persona sono le sue cartelle: iCloud, Gmail…). Nei Contatti «Presente in» indica persona e account di ogni scheda.

### Descrizioni dietro la «i» e ricerca foto su tutta la famiglia (dalla 3.17)

- Le descrizioni (es. «Un utente = un container iCloud…», le spiegazioni di Amministrazione, Nuovo utente, Contatti, Calendario,
  dei moduli degli account, lo stato dell'indice nel Riepilogo) sono dietro un pulsante **i**: un clic apre il popup, un altro
  clic, un clic fuori o Esc lo chiudono. Restano in vista solo i messaggi di stato e le istruzioni dei passaggi di accesso
  (codici di recupero, codice 2FA).
- **Ricerca nelle foto**: con le **chiavi API dedicate** di Immich (una per utente Immich, solo permesso `asset.read`, in
  Amministrazione, una per riga) usa l'API ufficiale e unisce i risultati, perché ogni chiave vede solo le foto del suo utente.
  Senza chiavi legge l'analisi di Immich direttamente e in sola lettura su tutte le foto: il motore CLIP di Immich
  (`docker exec Immich … :3003/predict`, modello `IMMICH_CLIP_MODEL`, default `ViT-B-32__openai`) trasforma il testo in un
  vettore e la ricerca dei più vicini avviene nel database di Immich (`smart_search`, pgvector), ~0,5 s.

### Utenti in stile pannello iCloud (dalla 3.16)

- Dalla **3.16.1** le foto stanno in `media/photos/<persona>/<account>/<libreria>` (es. `Simone/iCloud/Famiglia`), come i
  documenti in `documents/<persona>/<account>/…`; «Nuovo utente» propone `media/photos/<Persona>/iCloud/Personale`.

- Ogni persona ha una scheda come il pannello iCloud: iniziale, nome, Apple ID, stato, azioni, **barra dello spazio sul NAS** per
  tipo (dalla misura con `du`) e la sezione **Account**: *Apple · iCloud* (iCloud Drive, Foto, Note, Promemoria, Posta, Calendario,
  Contatti) e ogni altro account collegato (*Gmail*, *Outlook*, IMAP) con i suoi servizi; per ogni servizio stato, frequenza,
  ultimo giro, conteggi e **percorsi** sul NAS (`/mnt/user/documents/<persona>/<account>/…`). Il nome del container e
  dell'immagine non compare più nei titoli (resta nelle Impostazioni della scheda).
- **Disposizione** orizzontale (schede affiancate) o verticale (una per riga, servizi su due colonne), ricordata nel browser.

### Ricerca intelligente nelle foto e informazioni (dalla 3.15)

- **Cerca cosa c'è nelle foto** (es. «sedia», «spiaggia», «cane sul divano») nella scheda Foto: la ricerca la fa **Immich**, che
  ha già analizzato con CLIP le stesse foto di `media/photos` (185.584 su 188.122 il 6/11/2026); i risultati tornano nella
  galleria della dashboard, nell'ordine di somiglianza (fino a 500), con i filtri di persona, album, anno e tipo. Si collega in
  **Amministrazione → Ricerca intelligente nelle foto (Immich)** con una chiave API creata in Immich (Impostazioni account →
  Chiavi API, permesso `asset.read`), salvata solo in `/app/state/immich.json` (600). Percorsi di Immich → indice con
  `IMMICH_PATH_MAP` (default `/external=/mnt/user/media/photos`), indirizzo con `IMMICH_URL`. Senza chiave si cerca nel nome del file.
- **ⓘ sulle miniature**: apre la foto direttamente con le informazioni. Nel visualizzatore il pannello Informazioni ha il suo
  «Chiudi» (ed Esc lo chiude per primo): si torna alla foto grande senza uscire dall'anteprima.

### Fusi orari, festività, ricerca e contatti (dalla 3.14)

- **Calendario**: a destra del selettore la data di oggi e l'ora, con il **fuso orario** (quello del dispositivo o uno scelto,
  ricordato nel browser; FullCalendar + Luxon 3.7.2 nell'immagine). Gli eventi creati in un altro fuso (`TZID`, anche i nomi di
  Outlook come «W. Europe Standard Time») ora sono alla loro ora vera: prima venivano letti come ora italiana (es. un volo da
  Londra un'ora prima). La scheda dell'evento mostra il fuso in cui è stato creato e l'ora di lì. Gli eventi si rileggono una
  volta sola all'aggiornamento (pochi secondi).
- **Festività**: il calendario pubblico di Apple delle festività italiane (`HOLIDAYS_URL`, default
  `https://calendars.icloud.com/holidays/it_it.ics`, scaricato una volta al giorno in `/app/state/holidays.ics`) è una voce a
  parte del selettore (Tutti → Famiglia → persone → Festività) e compare anche in «Tutti», con colore e casella come gli altri.
- **Campo Cerca** sempre visibile in Note, Promemoria, Posta e Calendario: testo completo dall'indice (titolo e contenuto; in
  Posta anche mittente, destinatari e allegati; in Calendario un elenco degli appuntamenti trovati in qualsiasi data, con il
  pulsante che porta il calendario a quel giorno). I Filtri restano per nome, date e ordinamento.
- **Contatti**: se il «nome visualizzato» (FN) è vuoto il nome viene dal campo N (nome e cognome; tutta la rubrica di Daniela era
  così), poi dal soprannome o dall'organizzazione; quelli senza alcun nome sono nella sezione ripiegabile «Numeri senza nome».
  Con 4 o più numeri di telefono (es. «Spam Call», 450) i numeri sono ripiegati.

### Calendari e promemoria di famiglia (dalla 3.13)

- Un calendario iCloud condiviso compare in ogni persona che lo vede, con gli stessi eventi (stesso UID). La dashboard li
  riconosce (eventi in comune per almeno metà del più piccolo) e li mostra **una volta sola**, con il nome in blu e l'elenco di chi
  lo vede; in «Tutti» niente più eventi ripetuti (es. Famiglia ×4: 4.545 eventi invece di 18.000).
- Il calendario di famiglia (nome «Famiglia» o «Family», variabile `FAMILY_NAMES`) è la voce **Famiglia** del selettore, come la
  libreria di foto condivisa: Tutti → Famiglia → persone. Nella vista di una persona il calendario di famiglia non c'è; gli altri
  condivisi (es. Liceo Socrate, Ingegneria) restano a ognuno dei membri.
- **Promemoria**: la lista di famiglia condivisa (dal modulo PIM, «condivisi») è la voce Famiglia e non compare più sotto la
  persona che la possiede. Le liste che altri condividono con una persona Apple non le espone.
- Riepilogo: gli eventi di famiglia contano sotto Famiglia, gli altri calendari condivisi una volta sola.

### Riepilogo, log e filtri (dalla 3.12)

- **Riepilogo** (pagina iniziale `/`; l'elenco dei container è passato in `/users`): riquadri con il numero di file, foto, messaggi,
  note, promemoria, eventi e contatti e lo spazio di ciascuno; quattro anelli (elementi e spazio per tipo, spazio ed elementi per
  persona; la libreria condivisa Famiglia è una voce a sé) con legenda, valori e percentuali, fette cliccabili; tabella per
  persona con i link alle schede già filtrate. Sezioni ripiegabili: **Dettagli e ultime sincronizzazioni** (per persona: stato del
  container, giorni di sessione, ultimo giro di Drive, Foto, Note, Promemoria, Posta, Calendario, Contatti, condivisi, riavvii
  automatici, link a scheda utente, log e ricerca) e **Indice di ricerca** (ultimo giro, elementi, durata ed esito di ogni sorgente).
- **Spazio su disco vero**: un ciclo a bassa priorità misura con `du` ogni 6 ore (`DISK_INTERVAL`) le cartelle iCloud di ogni
  persona (iCloud Drive, Posta, Note, Promemoria, Calendario, Contatti, account collegati) e gli album di foto (circa 3 minuti),
  in `/app/state/disk.json`; finché non c'è la prima misura lo spazio è stimato dai file indicizzati.
- **Amministrazione → Log**: log della dashboard e di ogni container iCloud con ricerca (testo o espressione regolare, evidenziata),
  livello (tutti, avvisi ed errori, solo errori), componente (Drive, Foto, PIM, posta/calendari/contatti, sessione Apple, riavvio
  automatico, indice), periodo (1 h – 7 giorni), righe, ordine, errori innocui nascosti o mostrati, aggiornamento ogni 15 s.
- **Filtri in ogni scheda** (pannello ripiegabile, si apre da solo quando un filtro è attivo): nome, estensione (Foto), intervallo
  di date (modifica, scadenza, scatto, data), ordinamento (data, nome, dimensione, organizzazione…) e ordine ascendente o
  discendente; in Calendario il filtro per titolo, luogo o calendario, in Cerca l'ordine ascendente/discendente.
- Indice della posta: salva ogni 2.000 messaggi (un riavvio non fa più ricominciare da capo) e stima la dimensione degli allegati
  dal testo codificato invece di decodificarli: circa 70 messaggi al secondo.

### Elementi condivisi in blu e filtro delle foto (dalla 3.11)

- **Condivisi in blu**: note, liste di promemoria (e i loro promemoria) ed elementi di iCloud Drive che la persona condivide con
  altri hanno il titolo in blu nelle schede Note, Promemoria, Cerca e nella scheda dell'elemento («condiviso»). L'elenco lo scrive
  il modulo PIM di iclouddr ≥ 0.2.6 in `pim-status.json` (`condivisi`) a ogni giro; il contenuto di una cartella del Drive
  condivisa è condiviso con lei. Per il Drive valgono anche le cartelle che altri condividono con la persona (es. Passwords
  di Simone vista da Daniela); per note e liste Apple espone solo quelle della persona stessa.
- **Foto**: il filtro è «Tutti, Famiglia, Simone, Daniela, Sofia, Maria»: le librerie condivise (ogni album diverso da Personale,
  es. Famiglia) sono una voce a sé, visibile a tutti; una persona mostra solo le sue foto personali. Le persone nuove compaiono da
  sole in tutte le schede appena il loro container è configurato.
- **Archivio** (dalla 3.19.3): le foto che non vengono da iCloud stanno in `media/photos/<Persona>/Archivio/<cartella>` (es.
  `Simone/Archivio/Scuola`). L'indice le legge come foto personali della persona (album «Archivio», come «Personale»), quindi
  non diventano una libreria condivisa; in Immich la cartella è un secondo percorso della libreria personale della persona.
- Le nuove persone create da qui usano `ghcr.io/sidimam/iclouddr:0.2.15` (`ICLOUDDR_IMAGE`).

### Foto, mappa, miniature e metadati (dalla 3.9)

- L'indice comprende le **foto e i video** che iclouddr scarica in `media/photos/<Persona>/iCloud/<album>` (Personale, Famiglia; prima del 6/11/2026 senza `iCloud/`):
  188.113 elementi in circa 90 s. Gli amministratori vedono tutte le persone, un utente solo le proprie.
- **Foto**: galleria per persona, album, anno, foto o video, 120 per pagina; visualizzatore a schermo intero (frecce, Esc, «i»
  per i metadati; HEIC mostrato come JPEG, video riprodotti dal browser). **Mappa** in stile app Foto: i punti vicini si
  raggruppano in una miniatura con il conteggio (Leaflet.markercluster 1.5.3), il clic avvicina la zona e mostra sotto la griglia
  delle foto di quel gruppo; si allarga a tutto schermo. **Dalla 3.35.0 con Apple Mappe** (MapKit JS, la stessa chiave della
  scheda Spedizioni): i gruppi li calcola la pagina, in celle di ~70 px sulla vista attuale unite se si toccano, perché la vista
  unica ha ~100.000 foto con posizione. Dalla 3.66.0 solo Apple Mappe: senza chiave MapKit, o se Apple non risponde, al posto
  della mappa c'è un messaggio (Leaflet e OpenStreetMap tolti, anche dall'immagine).
- **Coordinate e data di scatto**: un ciclo in background legge con exiftool (`-fast2`, priorità bassa) 400 foto ogni ~10 s
  finché non le ha lette tutte (circa 80 minuti), poi solo le nuove; la data di scatto sostituisce quella del file.
- **Miniature** con vips (JPEG, HEIC, PNG, TIFF, PDF) e ffmpeg (fotogramma dei video), in cache in `/app/state/thumbs`
  (circa 20 KB l'una); si creano al primo sguardo e un ciclo a bassa priorità le prepara tutte, dalle più recenti
  (`THUMB_WARM=0` lo spegne).
- **Riquadro Informazioni** nella scheda di ogni elemento e nel visualizzatore: tutti i metadati del file letti da exiftool
  (qualsiasi formato: foto, video, audio, PDF, Office…), raggruppati, con il link alla mappa se c'è il GPS; in cache nell'indice.

### Calendario, Posta, Contatti e anteprime (dalla 3.7)

- **Calendario**: viste anno, mese, settimana, giorno e agenda (FullCalendar 6.1.22, dentro l'immagine e controllato con lo sha256 di `vendor.sha256`), tutti o una persona,
  calendari da mostrare o nascondere e colore scelto per ognuno (salvato in `settings.json`), eventi ripetuti espansi
  (`icalendar` + `recurring-ical-events` sul file .ics originale), clic → scheda dell'evento. **Mappa** (Apple Mappe, MapKit JS
  con la chiave delle Spedizioni) con i luoghi che hanno coordinate (GEO o luogo scelto da Mappe); in Amministrazione si può
  attivare la ricerca delle coordinate degli altri indirizzi con la **Maps Server API di Apple** (dalla 3.66.0, prima Nominatim
  di OpenStreetMap; al massimo 15 per vista, in cache in `state/applemaps.db`). Anche il link GPS dei dettagli di una foto e la
  ricerca della città nella procedura guidata usano Apple Mappe (senza chiave: coordinate scritte a mano).
- **Posta**: cartelle per persona e account, messaggi in ordine di data, scheda con testo (HTML in pagina isolata, immagini remote
  bloccate), allegati da scaricare e .eml; la ricerca con tutti i filtri è nella scheda Cerca.
- **Contatti**: rubrica unica o per persona; la stessa persona salvata da più di voi (e-mail o ultime 9 cifre del telefono uguali)
  compare una volta sola, con «presente in» e le schede originali.
- **Anteprima dei file** nella scheda: immagini, PDF, video, audio e testi (fino a 200 KB); i file serviti dalla GUI hanno
  `Content-Security-Policy: sandbox` (un HTML o un SVG non può eseguire script). «Esci» anche in fondo a «Il mio profilo».

### Cerca, Note, Promemoria (dalla 3.6)

- **Indice «iclouddb»**: un file SQLite con ricerca full-text (FTS5, senza distinzione di accenti) in `/app/state/iclouddb.db`,
  dentro questo container (nessun database a parte). Ogni 15 minuti (`INDEX_INTERVAL`) rilegge i file di iCloud Drive di ogni
  persona (nome, cartella, tipo, dimensione, data), le note e i promemoria del modulo PIM e, quando ci sono, posta, eventi e contatti
  degli account collegati; rilegge solo ciò che è cambiato. Primo giro su 4 persone: 38.900 file, 69 note, 1.317 promemoria in 24 s,
  36 MB. Stato e «Reindicizza ora» nella scheda Amministrazione.
- **Cerca**: tutto o una persona, per tipo (file, note, promemoria, posta, calendario, contatti), con filtri per data, account,
  mittente, destinatari, nome dell'allegato, tipo di file, dimensione, solo con allegati; ordinamento per pertinenza, data,
  dimensione o nome. Le parole valgono come prefisso; le frasi tra virgolette restano esatte.
- **Note**: cartelle per persona e note in ordine di modifica; la nota si apre in una pagina isolata (niente script, immagini solo
  dagli allegati della nota). **Promemoria**: liste per persona, da fare/fatti/tutti, scadenze passate in rosso.
- Un utente con ruolo «Utente» vede solo i propri dati anche qui.

### Account collegati (dalla 3.5, in «Il mio profilo» dalla 3.23)

Gli account si aggiungono, modificano e tolgono da **«Il mio profilo»**: ogni utente vede la sezione **Account collegati** del suo
container iclouddr (immagine `ghcr.io/sidimam/iclouddr` ≥ 0.2), l'amministratore una sezione per ogni persona. Nella scheda Utenti
resta solo l'elenco con lo stato e il pulsante «Gestisci». Tipi: iCloud, Gmail, Outlook o un altro IMAP; ognuno scrive in sola
lettura in `documents/<Persona>/<account>/{Posta,Calendario,Contatti}` (la cartella è il nome del servizio, o l'etichetta se è
già usata). I dati iCloud della persona restano dove sono: file, note e promemoria in `documents/<Persona>/iCloud`, foto in
`media/photos/<Persona>/iCloud/<libreria>`. Il modulo ha etichette brevi: esempi (con il nome della persona, es. «Gmail di Simone»)
e spiegazioni stanno dietro la «i». Con Gmail e Outlook oggi si copiano la posta (Gmail, con password per app) e i calendari
pubblicati con un link ICS; contatti, Drive/OneDrive, Google Foto e Keep chiedono l'accesso OAuth e non ci sono ancora.
Il file è `/config/pim-accounts.json` del container (600, utente 99:100): la GUI non mostra mai le password e le sostituisce solo
se ne viene scritta una nuova. «Sincronizza ora» crea `/config/pim-run-now`. La sezione «Cosa scarica» riassume lo stato di ogni
servizio per tutti gli account.

### Ruoli (dalla 3.4)

Ogni profilo è **Amministratore** (vede tutti i container, «Nuovo utente» e le sezioni di amministrazione) oppure **Utente** (vede e gestisce
solo il proprio container, quello che si chiama `iclouddr-<profilo>`, più il proprio profilo; le altre pagine rispondono 403).
Il ruolo si sceglie dalla scheda Amministrazione; il profilo `admin` resta sempre amministratore e deve restarne almeno uno.

### Aspetto, lingua e messaggi (dalla 3.2)

- Grafica nello stile delle Impostazioni di iOS/macOS: liste raggruppate, colori di sistema Apple, icone SVG proprie nello stile dei
  simboli Apple, interruttori e controlli segmentati; ogni sezione si apre e si chiude e il browser ricorda quali sono aperte.
- **Tema** sistema/chiaro/scuro e **lingua** italiano/inglese da «Il mio profilo» (o dalla pagina di accesso): salvati nel profilo e
  in un cookie. I testi sono in italiano nel codice; le traduzioni stanno in `gui/i18n_en.py` (chiave = testo italiano).
- Ogni messaggio Telegram del bot e della GUI inizia con **`ICLOUD:`** (variabile `TELEGRAM_PREFIX`), così in chat si capisce chi
  scrive: gli altri sistemi di casa usano `HOME ASSISTANT:`, `UNRAID:`, `PROXMOX:`, `UPTIME KUMA:`, `WELLNESS:`.

### Accesso con Pocket ID (dalla 3.38)
Con tre variabili d'ambiente — `OIDC_ISSUER` (a casa `https://id.manieridimambro.it`), `OIDC_CLIENT_ID` e
`OIDC_CLIENT_SECRET` — la pagina d'accesso mostra «Accedi con Pocket ID»: si entra con la passkey (Face ID, Touch ID o il
telefono), senza password né codice a 6 cifre. A casa le variabili stanno in `/boot/config/secrets/icloud-control-oidc.env`
(600), letto con `--env-file` negli «Extra Parameters» del modello: mai nel modello stesso. `OIDC_LABEL` cambia il nome del
pulsante; senza le tre variabili la pagina resta quella di sempre.

- Flusso OpenID Connect «authorization code» con PKCE; l'ID token si controlla davvero (firma RS256 verificata in Python puro
  con le chiavi pubblicate dal provider, emittente, destinatario, scadenza, nonce). Codice in `gui/oidc.py`.
- Si entra solo nel profilo **collegato** all'utente di Pocket ID (`oidc_sub` in `profiles.json`, per `sub`, mai per nome o
  email). Si collega da «Il mio profilo › Pocket ID › Collega», dopo essere entrati con la password; da lì anche «Scollega».
- **Da fuori casa solo Pocket ID**, come nel Raccoglitore: dal nome pubblico (richieste con le intestazioni di Cloudflare)
  la pagina non mostra profilo e password, il server rifiuta la password (403) e codice e recupero rimandano all'accesso.
  Da casa o con la VPN, dall'indirizzo di rete, restano password, codice e recupero (l'unica via se Pocket ID è fermo).
- Client in Pocket ID: «iCloud Control», confidenziale, PKCE, solo gruppo `famiglia`, chiede di nuovo la passkey a ogni
  accesso; ritorni `https://icloud.manieridimambro.it/login/pocket-id/callback` e `http://192.168.0.100:8787/login/pocket-id/callback`.

### Accesso con profili e 2FA (dalla 3.0)

La GUI ha un profilo **admin** e, se vuoi, un profilo per persona (fino alla 3.32 l'installazione di casa ne creava quattro di serie; dalla 3.33 nessuno).
Stanno in `/app/state/profiles.json` (permessi 600): hash scrypt della password, segreto TOTP, ultimo accesso.

- **Primo avvio della 3.0**: l'admin conserva la password della 2.x (`/app/state/gui_password` o `GUI_PASSWORD_HASH`); i profili
  personali nascono senza password e non entrano finché un amministratore non gliela imposta dalla scheda **Amministrazione**.
- **Il mio profilo**: cambio password e verifica in due passaggi TOTP (QR da inquadrare con l'app Password dell'iPhone, Google
  Authenticator, Bitwarden o 1Password, oppure chiave da inserire a mano; per spegnerla serve la password).
- **Amministrazione** (solo amministratori; dalla 3.23 sta in fondo a «Il mio profilo», che per loro si chiama «Profilo e
  amministrazione»; `/admin` porta lì): elenco dei profili con stato di password e 2FA, impostazione o reimpostazione della
  password, spegnimento del 2FA di un profilo, nuovi profili, eliminazione (non di sé stessi né dell'admin); notifiche Telegram
  (chat, avvisi di riavvio e di blocco, ore silenziose) salvate in `/app/state/settings.json` con precedenza sulle variabili del
  template, e un messaggio di prova.
- **Recupero**: all'attivazione del 2FA la GUI mostra **8 codici di recupero** monouso (formato `k7m2-x9qp`, salvati solo come hash;
  rigenerabili dal profilo con la password). In alternativa «Password dimenticata o telefono perso?» manda un codice a 6 cifre
  (10 minuti, 5 tentativi) alla **chat Telegram privata** collegata al profilo, con cui si sceglie una password nuova e/o si spegne il
  2FA. La chat la collega la persona dal suo profilo (verifica con un codice) o un amministratore. La pagina risponde sempre allo
  stesso modo, così non rivela quali profili esistono; ogni recupero e ogni accesso con codice di recupero viene segnalato alla chat
  delle notifiche.
- **Password dell'admin dimenticata o telefono perso**: compila `GUI_RESET_PASSWORD` nel template e applica: all'avvio reimposta la
  password dell'admin e gli spegne il 2FA (se il profilo admin era stato eliminato, lo ricrea). Poi svuota la variabile, altrimenti
  lo rifà a ogni riavvio (la GUI lo segnala).
- **Eliminare un profilo** (Il mio profilo › Amministrazione › Profili, «Elimina profilo»): dalla 3.49.0 anche il profilo `admin`,
  quando gli amministratori entrano con Pocket ID o con il proprio profilo. Non si elimina mai il profilo con cui si è entrati né
  l'ultimo amministratore, e all'avvio `admin` torna solo se non resta nessun amministratore.
- Sessione firmata con chiave persistente (`/app/state/gui_secret`), «Ricordami» 30 giorni, cookie `icloudcontrol_session` `HttpOnly` e `SameSite=Lax`,
  10 tentativi falliti in 10 minuti per IP (password e codice 2FA insieme), `/healthz` libero per i monitor.
- Dalla 3.48.0: ogni POST/PUT/PATCH/DELETE con `Origin` o `Referer` deve arrivare dallo stesso indirizzo della pagina
  (pubblico o di casa), altrimenti 403 e riga «sicurezza: richiesta da un altro sito rifiutata» nel log (CSRF); `Origin: null`
  rifiutato. Su ogni risposta `X-Frame-Options: SAMEORIGIN`, `Content-Security-Policy: frame-ancestors 'self'`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`. App iPhone e Wallet non cambiano.

## Installazione da zero (dalla 3.33)

Chiunque può installare iCloud Control e iclouddr con il proprio Apple ID, le proprie cartelle, il proprio bot e il proprio
tunnel: nel codice e nei template non ci sono più valori di casa. Dettagli, passi e tabella di cosa è diventato
configurabile: [`docs/installazione-da-zero.md`](docs/installazione-da-zero.md).

1. **Unraid → Docker → Add Container**, template [`unraid/my-icloud-control.xml`](unraid/my-icloud-control.xml)
   (immagine `ghcr.io/sidimam/icloud-control`). Mount: `/app` (configurazione e stato), `/mnt/user` → `/mnt/user` (le
   share, per scegliere le destinazioni), socket Docker (per creare i container iclouddr), cartella dei template di
   Unraid; porta 8787. Nessuna variabile obbligatoria.
2. Nel **log del container** c'è la riga `PROCEDURA GUIDATA: … codice di installazione: xxxx-xxxx-xxxx`.
3. Apri **`http://<Unraid>:8787`**: la procedura guidata chiede il codice e poi, un passo per pagina, profilo
   amministratore, luogo (meteo e festività), bot Telegram (facoltativo), cartelle di documenti, foto e appdata, la prima
   persona (crea il suo container `iclouddr-<nome>` con quelle cartelle, `config.yaml` e template Unraid), il **primo
   accesso Apple dal browser** (password nel portachiavi del container e codice a 6 cifre), posta e calendari, indirizzo
   pubblico e tunnel (facoltativi, con il collegamento alla procedura Wallet) e un riepilogo.

La procedura compare solo su un'installazione nuova e non configurata, mai dopo un aggiornamento. Le pagine dei passi
restano in «Il mio profilo» → Amministrazione → Installazione; «Primo accesso Apple» sta nella scheda di ogni persona.

- **Cartelle:** iCloud Control legge i propri mount dal socket Docker e traduce da solo i percorsi fra host e container,
  quindi funzionano sia il mount unico `/mnt/user` del template nuovo sia i mount `/appdata`, `/photos`, `/documents`
  delle installazioni precedenti. Ogni persona: `<documenti>/<Persona>/iCloud/{iCloud Drive, Note, Promemoria}`,
  `<documenti>/<Persona>/<account>/{Posta, Calendario, Contatti}`, `<foto>/<Persona>/iCloud/Personale`,
  `<appdata>/iclouddr-<nome>`.
- **Telegram:** token e chat scelti nella procedura stanno in `/app/state/telegram.json` (600); `TELEGRAM_TOKEN` e
  `ALLOWED_CHATS` nel template, se compilate, hanno la precedenza. Senza token il bot aspetta e la GUI funziona lo stesso.
- **Fuori casa:** non aprire la porta 8787. La procedura spiega Cloudflare Tunnel con un'applicazione Access (o VPN,
  reverse proxy); Wallet ha la sua procedura in `/shipments/setup`.
- **iclouddr da solo** (senza iCloud Control): template `unraid/my-iclouddr.xml` del repository iclouddr, con `APPLE_ID`
  il primo avvio genera `config.yaml`; primo accesso con `docker exec -it iclouddr-<nome> accesso-apple`.
- Script facoltativo `unraid/icloud_2fa_autostart.sh` (User Scripts, ogni giorno): avvisa prima della scadenza della
  sessione e avvia da solo la riautenticazione; legge `ICLOUD_CONTROL_CONFIG`, `TELEGRAM_ENV` e `ICLOUD_2FA_CHAT`.

### Installazione irrobustita: proxy del socket e mount stretti (dalla 3.54)

Con il template base iCloud Control monta il socket Docker, cioè può fare qualunque cosa sull'host. L'installazione
irrobustita (quella di casa dal 7/12/2026) toglie il socket e passa da un proxy che lascia fare solo ciò che serve.

1. `docker network create icc-docker`
2. Container [`unraid/my-icloud-control-socket-proxy.xml`](unraid/my-icloud-control-socket-proxy.xml)
   (`wollomatic/socket-proxy:1.14.0`): rete `icc-docker`, nessuna porta, socket in sola lettura, utente `65534:281`
   (281 = gruppo `docker` di Unraid), `--read-only --cap-drop=ALL --security-opt=no-new-privileges:true`. Accetta solo il
   container `icloud-control` e solo: `_ping`, `version`, inspect e log di `iclouddr-*`, `icloud-control`, `Immich`,
   `Immich_PostgreSQL` (i log anche per ID a 64 cifre: `docker logs` legge prima il container per nome e poi chiede i log
   per ID; gli ID non si possono elencare); exec su `iclouddr-*`, `Immich`, `Immich_PostgreSQL`; restart/start/stop di
   `iclouddr-*`. Il resto
   riceve 403 (e finisce nel log del proxy come «blocked request»). Va avviato prima di iCloud Control.
3. Template di iCloud Control: rete `icc-docker` (la porta 8787 resta pubblicata), variabile
   `DOCKER_HOST=tcp://icloud-control-socket-proxy:2375`, niente `/var/run/docker.sock`; al posto di `/mnt/user` o
   `/mnt/user/appdata` un mount per persona `/mnt/user/appdata/iclouddr-<nome>` → `/appdata/iclouddr-<nome>`, più
   documenti, foto (`/photos` in scrittura: il cestino `.cestino-dashboard` sta lì), `/app` e `/templates`; in ExtraParams
   `--memory=1g --pids-limit=512 --security-opt=no-new-privileges:true --cap-drop=ALL --cap-add=CHOWN --cap-add=DAC_OVERRIDE
   --cap-add=FOWNER` (scrivere e dare 99:100 ai file nelle share; nient'altro serve).
4. **Persona nuova** con il proxy: «Aggiungi persona» crea cartelle e modello `my-iclouddr-<nome>.xml` (con `APPLE_ID`,
   `PERSONA`, `ICLOUD_IGNORE`: iclouddr scrive `config.yaml` al primo avvio), poi da Unraid **Docker › Aggiungi container ›
   modello `iclouddr-<nome>`**, e nel template di iCloud Control il mount della sua appdata. Senza proxy resta il `docker run`
   automatico.

Il livello di sicurezza verifica tutto da solo: `DOCKER_HOST` in TCP, `docker image ls` rifiutato con 403, mount, memoria,
`no-new-privileges` e `cap-drop` dal `docker inspect` del container stesso.

### Velocità delle pagine (3.35.1)

- **Conteggi in memoria** (`SI.agg` in `gui/search_index.py`): le query aggregate delle pagine (librerie di foto, anni,
  tipi di file, cartelle della posta, account, numeri del Riepilogo e di Cerca) restano in memoria e un filo in background
  le ricalcola ogni 5 minuti finché qualcuno le usa; dopo un giro dell'indice si ricalcolano subito, dopo una modifica fatta
  dalla GUI (POST) si buttano. Nuovi indici `items_kap`, `items_ext`, `items_mailf` per le stesse query; schema e
  migrazioni una volta per processo invece che a ogni connessione.
- **Profili** (`gui/accounts.py`): `profiles.json` si rilegge solo quando cambia. Prima lingua e tema lo rileggevano a ogni
  testo tradotto, cioè migliaia di volte per pagina (Contatti: 14.000 letture, 4 s).
- **Docker**: `docker inspect` tenuto 3 s (la pagina Account lo chiedeva fino a 4 volte per container), il controllo del
  rinnovo 2FA 10 s, i log di sincronizzazione letti per differenza (solo le righe nuove dopo la prima lettura di 72 ore).
- **Su Unraid** monta `/app` da **`/mnt/cache/appdata/icloud-control`** (se la share appdata sta solo sulla cache) e non da
  `/mnt/user/…`: SQLite attraverso il livello FUSE di `/mnt/user` (shfs) è 2–3 volte più lento.
- Misure in produzione (pagina già aperta una volta): Riepilogo da 2,8 s a ~0,1 s, Foto da 3,6 s, Contatti da 4,3 s,
  Account da 3 s, Cerca da 2,2 s, Posta da 1,9 s, Note da 1 s; dettagli nel changelog.

## Sicurezza

- Con il template base il socket Docker dà a iCloud Control il controllo dell'host (crea e gestisce i container iclouddr): va trattato come root, e la GUI non va pubblicata senza una protezione davanti (Access, VPN). Dalla 3.54 l'installazione irrobustita lo sostituisce con un proxy che lascia passare solo exec, log, inspect e riavvio dei container iclouddr (vedi sopra).
- Il primo avvio chiede il codice di installazione scritto nel log, così chi apre per primo la pagina non può prendersi l'installazione.
- I comandi sono accettati solo dalle chat ammesse (procedura guidata o `ALLOWED_CHATS`).
- Il codice 2FA transita in chiaro nella chat Telegram: è monouso e vale pochi minuti.
- Dalla 3.45.0 nessun comando passa da una shell: GUI e bot chiamano `docker` con gli argomenti in lista, e l'Apple ID arriva a
  `docker exec … sh -c` come `$1`, mai dentro il testo del comando. L'Apple ID si accetta solo se è un indirizzo email o un
  numero di telefono (stessa regola in Python e in `bot.sh`), anche quando è già scritto in `config.json`.
- Dalla 3.45.0, se `state/profiles.json` non si legge (rovinato, permessi) la GUI risponde 503 a ogni pagina tranne `/healthz`
  e all'avvio non riscrive il file; se nessun profilo ha una password entra solo la procedura guidata di un'installazione
  nuova, altrimenti 503 con l'indicazione di impostare `GUI_RESET_PASSWORD`. Un profilo nuovo è «Utente» se non si sceglie
  il ruolo (prima era amministratore). Il token Telegram passa a curl dallo standard input (`-K -`), non dalla riga di comando.

Licenza MIT.

### Outlook e Gmail con OAuth (3.46.0)

Con iclouddr ≥ 0.4.0 un account collegato Outlook o Gmail si collega **senza password, in sola lettura**: posta, One Drive e
OneNote (Outlook), Google Drive (Gmail), calendari e contatti. Guida alla registrazione delle due app (Microsoft Entra e Google
Cloud, una volta sola): [`docs/oauth-registrazione.md`](docs/oauth-registrazione.md).

- **Amministrazione › Account collegati con OAuth**: indirizzo pubblico https di iCloud Control, ID e segreto client di
  Microsoft (con la scadenza del segreto) e di Google. Salvati in `/app/state/oauth-clients.json` (600), mai mostrati dopo il
  salvataggio; un segreto nuovo passa da solo agli account già collegati. Sotto ogni app l'indirizzo di ritorno da copiare
  nella registrazione (`<indirizzo pubblico>/oauth/<microsoft|google>/callback`).
- **Account collegati › Outlook/Gmail › «Collega con Microsoft/Google»**: si avvia solo dall'indirizzo pubblico (da casa il
  pulsante porta lì); consenso della persona presso Microsoft o Google; ritorno con PKCE e `state` monouso legato al profilo
  (10 minuti). Se il consenso è dato con un altro indirizzo l'accesso viene revocato e non salvato; se la persona toglie un
  permesso, il messaggio dice quali servizi daranno errore. Con OAuth la password per app non resta salvata.
  **«Scollega»** revoca presso Google (Microsoft: dalla pagina del consenso dell'account) e cancella i token.
- Interruttori **One Drive** e **OneNote** (Outlook) e **Google Drive** (Gmail), attivi solo con OAuth. Dalla 3.47 il
  selettore ha il nome del servizio, non «Drive».
- La (i) accanto a «Accesso Microsoft/Google (OAuth)» spiega passo per passo come si collega (dalla 3.47), compreso
  l'avviso di Google «app non verificata», cosa può fare l'accesso e come si revoca.
- **Server CalDAV e CardDAV** già compilati con gli indirizzi standard del servizio (iCloud, Gmail); si salva solo un
  indirizzo diverso, così un account «Altro» può avere il suo CalDAV/CardDAV.
- **Avvisi** (Telegram ed email, prefisso di iCloud Control, una volta sola finché la situazione non cambia): account da
  ricollegare, account OAuth che non sincronizza da 6 ore, segreto Microsoft che scade fra 30 e fra 7 giorni. Solo cose da
  fare: dalla 3.54.3 non arriva più la conferma «il collegamento Google funziona ancora dopo 8 giorni».

- **Informativa sulla privacy** (dalla 3.47.1): `/privacy` si apre senza login, in italiano o inglese. Google la chiede
  per pubblicare l'app «In produzione»: va nel campo «Link alle norme sulla privacy» del Branding. Non mostra nessun dato
  dell'installazione.

### Scheda della persona: collegamenti ed errori (3.31.0)

Nella scheda di ogni persona (pagina principale) icona e nome di ogni servizio aprono la sua sezione già filtrata:
iCloud Drive → **File** della persona, Foto, Note e Promemoria → la scheda con la persona scelta, Posta, Calendario e Contatti
di un account → la scheda con la persona e l'account (`acct=Persona/Account`, per esempio Contatti di Simone · Gmail). Le
librerie Immich aprono Foto (Famiglia, condivisa, apre quella). Un servizio spento non ha link.

Se l'ultimo giro di un account collegato non è riuscito, la riga del servizio dice «ultimo giro non riuscito: …» con il motivo e
il gruppo dell'account ha l'etichetta «errore». Con iclouddr ≥ 0.2.13 l'errore è per servizio (`errors` in `pim-status.json`):
un errore della posta non segna più calendario e contatti.

### App iPhone, scheda «Casa» e orologio di Apple (3.33.0)

L'app **iCloud Control per iPhone** (repo `icloud-control-ios`) collega il telefono di ogni persona a questa GUI e fa ciò che
il NAS non può fare da solo. Contratto dell'API: [`docs/bridge-api.md`](docs/bridge-api.md); perché e cosa no:
[`docs/apple-kits-valutazione.md`](docs/apple-kits-valutazione.md).

- **Scheda «iPhone»** (`/devices`): *Collega un iPhone* mostra un QR e un codice `ABCD-EFGH` (15 minuti, una volta sola, legato
  al profilo); l'app lo apre dalla fotocamera (`icloudcontrol://enroll?...`). Elenco dei dispositivi con ultimo contatto e
  *Scollega*; *Comandi Rapidi e Siri* (le azioni dell'app); *Controllo di completezza*; *Orologio*; per gli amministratori la
  chiave APNs (.p8) delle notifiche, con una notifica di prova.
- **API** `/api/bridge/v1/*`: app Flask separata montata davanti alla GUI (`DispatcherMiddleware`), fuori dal login e dalla
  procedura guidata; ogni richiesta porta `Authorization: Bearer <token del dispositivo>` (sul server solo lo SHA-256, in
  `/app/state/bridge/devices.json`, 600). Un amministratore vede e rinnova tutte le persone, un utente solo la sua. Registro
  senza contenuti in `/app/state/bridge/audit.log`. Fuori casa, dietro Cloudflare Access, l'app manda anche gli header del
  service token (`CF-Access-Client-Id/Secret`).
- **Rinnovo 2FA dal telefono, da Siri e dai Comandi Rapidi**: «Rinnova accesso Apple» e «Invia codice» fanno quello che fanno
  `#nome auth` e `#nome 123456` su Telegram; widget con i giorni al rinnovo più vicino. Ogni 30 minuti, se una sessione scade
  fra 3 giorni o meno, una notifica (una al giorno) ai telefoni della persona e degli amministratori.
- **Scheda «Casa»** (`/casa`): fotografia di Apple Casa mandata dall'app (HomeKit, solo lettura): stanze con accessori
  (produttore, origine — Home Assistant, bridge, diretto —, entità di HA ricavata dal numero di serie, stati principali), scene
  con le loro azioni, automazioni con quando scattano, condizioni e cosa fanno, zone. Una fotografia nuova si conserva solo
  quando cambia la configurazione (non gli stati), al massimo 400, in `/app/state/bridge/casa/` (gzip); *Confronta con* mostra
  accessori, scene, automazioni e stanze aggiunti, tolti o cambiati; ricerca nella pagina; *Esporta JSON*. La vedono tutti i
  profili: la casa è della famiglia.
- **Controllo di completezza**: l'app manda l'elenco (non i file) di Foto, Contatti, Calendari o Promemoria della persona del
  profilo e iCloud Control lo confronta con la copia del NAS (indice di ricerca): cosa manca sul NAS, cosa c'è solo sul NAS, Live
  Photo senza video (con l'elenco, dalla 3.66.1). Foto: nome originale (accenti uniformati in NFC) e mese di scatto, cioè la
  cartella AAAA/MM in cui iclouddr mette la foto oppure la data del file ±36 ore (dalla 3.66.1: la data del file è spesso quella
  del download); il video di una Live Photo è il file con lo stesso nome accanto alla foto, e conta «senza video» solo se il
  telefono il video ce l'ha. Librerie condivise comprese; contatti: nome,
  email o ultime 9 cifre del telefono; eventi: UID o titolo e ora (da 2 anni fa a 1 anno avanti); promemoria: lista e titolo.
  Vale sempre e solo per i propri dati, anche per un amministratore.
- **Ripristino selettivo**: contatti (vCard originale del NAS), eventi e promemoria che sono sul NAS ma non più sul telefono;
  li scrive l'app dopo l'anteprima e la conferma. Il NAS e iclouddr non scrivono mai verso Apple.
- **Orologio**: Unraid si sincronizza con `time.apple.com` e `time.euro.apple.com` (dal 30/11/2026); la scheda iPhone e il passo
  «App iPhone» della procedura guidata mostrano lo scarto del NAS da `time.apple.com` (SNTP) e quello di ogni container iclouddr
  (stesso orologio del NAS, pochi millisecondi di misura).
- **Procedura guidata**: nuovo passo facoltativo «App iPhone» dopo «Indirizzo pubblico» (QR, orologio, notifiche).
- Variabili facoltative: `BRIDGE_BUNDLE_ID` (default `com.sdimambro.icloudcontrol`), `BRIDGE_LAN_URL` (indirizzo in casa da
  mettere nel QR), `BRIDGE_NTP` (default `time.apple.com`), `BRIDGE_APNS_KEY_ID`, `BRIDGE_TEAM_ID`, `BRIDGE_LOOP=0` (niente
  controlli periodici). La chiave `.p8` sta in `/app/state/bridge/apns/AuthKey.p8` (600), caricata dalla scheda iPhone.

