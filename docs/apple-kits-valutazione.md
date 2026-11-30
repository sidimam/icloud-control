# Framework Apple in iCloud Control e iclouddr: valutazione (fase 1)

> Fase 1 della roadmap della specifica «Integrazione Apple SDK in iCloud Control e iCloudDR» (`~/Claude/icloud-control/specifica-apple-kits.md`,
> 30/11/2026): discovery, matrice di compatibilità, blocchi reali, ADR e piano. **Nessun codice e nessuna modifica alla produzione.**
> Wallet, Wallet Orders e scheda Spedizioni li segue un'altra sessione (repo `wallet-shipment-bridge`): qui sono solo citati.
>
> Data: 30/11/2026. Stato di ogni voce: **verificato** = letto nella documentazione Apple ufficiale oggi; **da provare** = va confermato
> su un dispositivo vero; **da decidere** = serve una risposta di Simone (§7).

## Decisioni di Simone (30/11/2026)

- **Si fanno tutti e cinque i punti del §0** («ok facciamo tutti e 5 i punti ed integrali nella parte anche di wizard»): scheda
  «Casa», rinnovo 2FA da Siri/Comandi Rapidi/widget, controllo di completezza, ripristino selettivo, notifiche. Implementati nella
  **3.33.0** di iCloud Control (`gui/devices.py`, schede «Casa» e «iPhone», passo «App iPhone» della procedura guidata; API in
  [`bridge-api.md`](bridge-api.md)) e nell'app `icloud-control-ios`. Comandi Rapidi anche come scheda dell'app e sezione della
  scheda «iPhone» («aggiungi anche eventuali TAB per comandi rapidi»).
- **Ora da Apple**: Unraid (e quindi iCloud Control e gli iclouddr) si sincronizza con `time.apple.com`/`time.euro.apple.com`;
  iCloud Control mostra lo scarto.
- Risposte trovate nel frattempo: la chiave APNs token di Wellness Gateway è **di team** e vale in sandbox e produzione anche per
  `com.sdimambro.icloudcontrol` (prova del 30/11: Apple risponde `BadDeviceToken` a un token finto, cioè chiave e topic accettati;
  domanda 9). Versione minima dell'app: iOS 18 (domanda 3, provvisoria). Salute (HealthKit) resta fuori finché Simone non sceglie.

## 0. In breve

- Unraid non può eseguire i framework Apple: per HealthKit, HomeKit, PhotoKit, Contacts, EventKit e gli altri serve un'**app iOS**
  che legge sul telefono, con il permesso della persona, e manda i dati a iCloud Control via HTTPS. Su questo la specifica è giusta.
- **Buona parte del catalogo esiste già in casa** con altri strumenti: iclouddr copia Drive, foto, note, promemoria, posta, calendari e
  contatti; Home Assistant comanda la casa e ha l'app Companion sui telefoni (posizione, notifiche, widget); SparkyFitness raccoglie
  nutrizione, Withings, Polar e Apple Salute tramite la sua app iPhone; Immich cerca nelle foto; Paperless archivia i documenti;
  Open-Meteo dà il meteo al Riepilogo; Leaflet/OpenStreetMap le mappe; Telegram gli avvisi; Unraid Drive ha già un File Provider.
  Rifare queste cose dentro un'app nuova vorrebbe dire due copie degli stessi dati.
- Quello che **solo un'app sul telefono può dare** e che oggi manca:
  1. **Controllo di completezza** (non una seconda copia): confrontare ciò che c'è sul telefono (Foto, Contatti, Calendari, Promemoria)
     con la copia sul NAS e dire cosa manca. È lo «stato del backup» che iCloud Control non può calcolare da solo.
  2. **Ripristino selettivo** di contatti, eventi e promemoria dalla copia del NAS, eseguito dal telefono con anteprima e conferma.
     iclouddr resta in sola lettura verso Apple.
  3. **Fotografia descrittiva di Apple Casa**: stanze, accessori, scene e automazioni. Le automazioni di casa stanno in Apple Casa
     (non in HA), Casa non ha un'esportazione e oggi non ne esiste copia. **Confermato da Simone il 30/11/2026: si fa, con una
     scheda «Casa» dentro iCloud Control** (dettagli nella scheda HomeKit, §2.2).
  4. **Comodità per il 2FA**: azione di Comandi Rapidi/Siri «Invia codice a iCloud Control» e un widget con i giorni che mancano al
     rinnovo, al posto del messaggio `#nome 123456` su Telegram.
  5. **Salute**: solo se Simone vuole un archivio che SparkyFitness non copre, con i vincoli forti del §3.1.
- **Esclusi o inutili** (motivo nel §2): FinanceKit (permesso gestito da Apple, serve un account Developer da organizzazione), EnergyKit
  (guida energetica solo negli Stati Uniti continentali), MailKit (solo macOS; la posta arriva già via IMAP), CarPlay, MatterSupport,
  WeatherKit, CloudKit come canale dati, MusicKit, CoreMotion, Speech. Note di Apple, Messaggi, Password, Posta iOS, Dov'è e
  cronologia di Mappe **non hanno API pubbliche**: nessuna app li può leggere.
- Architettura raccomandata (ADR-001, §5): **una nuova app privata «iCloud Control» per iPhone**, convenzioni delle altre app, che parla
  solo con iCloud Control su `https://icloud.manieridimambro.it/api/bridge/v1/…` con token per dispositivo; moduli indipendenti
  accesi per persona; iclouddr non cambia.

## 1. Discovery: cosa c'è oggi (AS IS)

### 1.1 Repository e strumenti

| Elemento | Stato al 30/11/2026 |
|---|---|
| `icloud-control` | `sidimam/icloud-control`, branch `main` pulito a `3b5d8bc` (3.31.0). GUI Flask in `gui/` (`app.py` ~2.260 righe, `fm.py`, `search_index.py`, `accounts.py`, `svcstatus.py`…), `bot.sh` per Telegram, immagine `ghcr.io/sidimam/icloud-control` costruita da `.github/workflows/docker.yml` a ogni push su `main`, base `docker:cli`, porta 8787, stato in `/app/state` (appdata `/mnt/user/appdata/icloud-control`). Monta il socket Docker: va trattato come root |
| Accesso a iCloud Control | Fuori casa via tunnel Cloudflare «Home Tunnels» → app Access «Cloudflare protection 2» (policy Famiglia, sessione 24 h) → WAF «solo Italia» → login della GUI (password scrypt + TOTP, codici di recupero, recupero via Telegram), ruoli Amministratore/Utente. **Nessuna API con token**: solo cookie di sessione; liberi soltanto `/healthz` e `/api/svc_summary` |
| Dati in iCloud Control | Indice SQLite FTS5 `/app/state/iclouddb.db` (file, note, promemoria, posta, eventi, contatti, foto con EXIF e GPS), `profiles.json`, `settings.json`, `immich.json`, `disk.json`, `autoheal.json`, miniature |
| `iclouddr` | `sidimam/iclouddr`, immagine per persona = mandarons/icloud-drive 2.3.0 fissata per digest + modulo PIM (`pyicloud`): iCloud Drive, foto (Personale/Famiglia), note (HTML), promemoria (JSON+MD), posta (mbsync, `Sync Pull`), calendari e contatti (CalDAV/CardDAV, anche Gmail), elenco «cosa c'è su iCloud». **Mai scritture verso Apple.** Workflow `docker.yml` e `upstream.yml` |
| Wallet / Spedizioni | Altra sessione (`~/Claude/WalletShipments/git/wallet-shipment-bridge`): web service Wallet su `/v1/*` dentro iCloud Control, Order Type ID e Merchant ID già creati. **Il percorso `/v1/` è riservato a Wallet**: il bridge non deve usarlo |
| Xcode e SDK sul Mac | Xcode 27.2 (27B52), SDK iOS/iPadOS 27.2, macOS 27.2, tvOS 27.2 (`xcodebuild -showsdks`) |
| Account Apple Developer | Team personale di Simone (certificati a nome suo: account individuale, da confermare), chiave API di App Store Connect, chiave **APNs token** già in uso da Wellness Gateway (ambiente produzione); identificativi nel kit RestoreMac, non qui |
| App SwiftUI esistenti | Unraid Drive (App Store, 5 piattaforme, File Provider), aMule Remote (App Store), Wellness Booking (TestFlight, iPhone + Watch, APNs). Convenzioni comuni: xcodegen, `com.sdimambro.*`, lingua sorgente italiana, solo font di sistema, impostazioni in iCloud KVS, icone alternative, Watch via WatchConnectivity |

### 1.2 Servizi di casa che coprono già parte del catalogo

| Bisogno della specifica | Chi lo fa già | Note |
|---|---|---|
| Contatti, calendari, promemoria, note, posta | iclouddr (PIM) → iCloud Control (schede, ricerca, doppioni, «su iCloud / solo sul NAS») | Copie a senso unico; le versioni vecchie restano sul disco USB Elements |
| Foto e video | iclouddr (mandarons) → `media/photos/<P>/iCloud/<libreria>`; Immich (CLIP, 185.000+ foto analizzate); icloudpd per i container vecchi | Ricerca per contenuto già in iCloud Control tramite Immich |
| Casa, accessori, scene | Home Assistant sul NUC: bridge HomeKit (70 accessori), Zigbee2MQTT, Matter Server, Nuki via Thread; le automazioni stanno in Apple Casa | HA comanda; nessuna copia della configurazione di Apple Casa |
| Salute, sport, nutrizione | SparkyFitness (Unraid :3004): diario alimentare, Withings e Polar via OAuth, app iPhone che legge Apple Salute; Technogym scrive in Salute | SparkyFitness non deduplica fra fonti (Salute contro Polar) |
| Posizione, notifiche sul telefono, widget, Siri | App Companion di Home Assistant (dispositivi `mobile_app`), script HA esposti a Siri via HomeKit; Telegram con prefissi per mittente | |
| Documenti e scanner | Paperless-ngx (consume, OCR, Tika/Gotenberg); scanner di Note/File su iPhone | |
| Meteo e mappe | Open-Meteo nel Riepilogo (15 min di cache); Leaflet + OpenStreetMap; Nominatim facoltativo | |
| File | Unraid Drive (File Provider su iPhone e Mac); scheda Files di iCloud Control | |

## 2. Matrice dei framework (AS IS → TO BE)

Fonti: documentazione Apple letta il 30/11/2026 dagli indici JSON di developer.apple.com, App Review Guidelines aggiornate al
16/10/2026, SDK 27.2. «SDK minimo» = prima versione in cui il framework esiste; la versione minima dell'app la decide il §7.

### 2.1 Riepilogo

| Framework | SDK minimo (iOS) | Entitlement / Info.plist | Italia | Già coperto da | Verdetto | Fase |
|---|---|---|---|---|---|---|
| HealthKit | 8.0 (watchOS 2, macOS 14) | `com.apple.developer.healthkit` (+ `.background-delivery`), `NSHealthShareUsageDescription`, `NSHealthUpdateUsageDescription` | sì | SparkyFitness + sua app iPhone | **da decidere** (archivio sì/no) | 4 |
| WorkoutKit | 17.0 (watchOS 10) | autorizzazione `WorkoutScheduler` | sì | — | no nel bridge; eventualmente in Wellness Booking | — |
| HomeKit | 8.0 | `com.apple.developer.homekit`, `NSHomeKitUsageDescription` | sì | HA (comandi) | **sì**: fotografia descrittiva di Apple Casa | 4 |
| MatterSupport | 16.1 | `com.apple.developer.matter.allow-setup-payload` (facoltativo) | sì | Apple Casa + HA Matter Server | no | — |
| Contacts | 9.0 (accesso limitato da 18.0) | `NSContactsUsageDescription`; note dei contatti: `com.apple.developer.contacts.notes` su richiesta ad Apple | sì | iclouddr (CardDAV iCloud e Gmail) | **sì**: controllo + ripristino selettivo | 3 |
| EventKit | 4.0 (accesso completo/solo scrittura da 17.0) | `NSCalendarsFullAccessUsageDescription`, `NSRemindersFullAccessUsageDescription` | sì | iclouddr (CalDAV, promemoria via pyicloud) | **sì**: controllo + ripristino selettivo | 3 |
| PhotoKit | 8.0 (cronologia modifiche da 16.0) | `NSPhotoLibraryUsageDescription` (+ `AddUsage` per scrivere) | sì | iclouddr + Immich | **sì**: solo controllo di completezza | 3 |
| CloudKit | 8.0 | iCloud container proprio | sì | KVS nelle app | no come canale dati | — |
| PassKit / Wallet | 6.0 (Orders 16.0) | Pass Type ID / Order Type ID | sì | altra sessione | fuori da questo lavoro | 5 |
| WeatherKit | 16.0 (+ REST) | capability WeatherKit; attribuzione obbligatoria | da provare | Open-Meteo | no | — |
| MapKit / CoreLocation | 3.0 / 2.0 (MapKit JS, Maps Server API) | token Maps; `NSLocationWhenInUseUsageDescription` | sì | Leaflet/OSM; HA Companion per la posizione | no (forse MapKit JS per Spedizioni) | — |
| App Intents | 16.0 | nessuno | sì | script HA via Siri | **sì** (2FA, stato, sincronizza ora) | 2 |
| WidgetKit / ActivityKit | 14.0 / 16.1 | estensione widget; push con APNs | sì | widget HA Companion | **sì** (giorni al 2FA, ultimo giro, errori) | 2/6 |
| VisionKit / Vision / PDFKit | 13.0 / — / 11.0 | `NSCameraUsageDescription` | sì | Paperless + scanner di iOS | forse (solo «Scansiona in Paperless») | 6 |
| Foundation Models / Core ML | 26.0 / 11.0 | nessuno; dispositivo con Apple Intelligence | da provare (lingua) | progetto Casa AI (LLM locale) | no per ora | — |
| MusicKit | 15.0 | servizio MusicKit sull'App ID | sì | Plex/Lidarr | no (salvo uso di Apple Music) | — |
| File Provider / document picker | 11.0 | estensione File Provider | sì | Unraid Drive | no (il picker sì, se serve) | — |
| MailKit | solo macOS 12 | estensione di Mail | — | iclouddr (IMAP) | no | — |
| APNs / UserNotifications | 10.0 | Push Notifications; chiave token del team | sì | Telegram, HA Companion | **sì**, solo per svegliare il bridge e per gli avvisi del bridge | 2 |
| BackgroundTasks | 13.0 (`BGContinuedProcessingTask` 26.0) | `BGTaskSchedulerPermittedIdentifiers` | sì | — | **sì** (infrastruttura) | 2 |
| CarPlay | 12.0 | entitlement per categoria | — | — | no (nessuna categoria adatta) | — |
| CoreMotion, Speech | 4.0 / 10.0 | — | — | HealthKit, — | no | — |
| WatchConnectivity | 9.0 | — | — | Wellness Booking | no per ora | — |
| EnergyKit | 26.0 | EnergyKit Entitlement | **no**: «Energy guidance is only available in the contiguous United States» | HA Energia | **escluso** | — |
| FinanceKit | 17.0 | entitlement gestito + account organizzazione + Account Holder | dati bancari no (specifica) | — | **escluso** | — |

### 2.2 Schede

#### HealthKit — [documentazione](https://developer.apple.com/documentation/healthkit)
- **Requisiti verificati**: capability HealthKit; `NSHealthShareUsageDescription` per leggere e `NSHealthUpdateUsageDescription` per
  scrivere (senza, l'app si chiude alla richiesta); `isHealthDataAvailable()` prima di tutto. Tipi molto sensibili (cartelle cliniche)
  con [`com.apple.developer.healthkit.access`](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.healthkit.access),
  che qui non serve. Aggiornamenti in background con
  [`com.apple.developer.healthkit.background-delivery`](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.healthkit.background-delivery) (iOS 15+).
- **Cosa si legge davvero**: ogni tipo va autorizzato uno per uno; l'app **non sa se la lettura è stata negata** (vede solo i propri
  campioni: «dato assente» e «permesso negato» sono indistinguibili, come chiede la specifica); la persona può concedere solo una
  **finestra recente** invece di tutta la storia (`getEarliestAuthorizedSampleDate`)
  ([Authorizing access](https://developer.apple.com/documentation/healthkit/authorizing-access-to-health-data)). Con il telefono
  **bloccato l'archivio è cifrato** e in background non si legge ([Protecting user privacy](https://developer.apple.com/documentation/healthkit/protecting-user-privacy)).
  Il risveglio in background arriva al più con la frequenza ammessa per tipo (i passi al massimo ogni ora); se l'app non chiama il
  completion handler tre volte, HealthKit smette di svegliarla
  ([enableBackgroundDelivery](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:frequency:withcompletion:))).
  Le query ancorate (`HKAnchoredObjectQuery`) danno aggiunte e cancellazioni: sono il cursore giusto.
- **Cosa si scrive**: campioni nuovi, con il bridge come sorgente. Un «ripristino» non ricrea i campioni originali (sorgente e
  dispositivo cambiano) e l'app può cancellare solo i propri: **niente ripristino vero**, al massimo una reimportazione marcata.
- **Regole Apple** (App Review 5.1.3, verificate): niente uso pubblicitario né cessione a terzi; si dichiarano i dati raccolti;
  **«may not store personal health information in iCloud»**; serve una privacy policy per ogni app che usa HealthKit; HealthKit solo
  per scopi di salute e fitness chiari nell'interfaccia (2.5.1). Un server personale di famiglia non è un «terzo», ma va scritto
  nella privacy policy e nell'interfaccia.
- **Già in casa**: SparkyFitness legge Salute dalla sua app e riceve Withings e Polar; Technogym scrive in Salute.
- **TO BE**: decisione di Simone (§7). Opzione A, consigliata: **niente sincronizzazione nuova**; al più una scheda «Salute» in
  iCloud Control che mostra i numeri di SparkyFitness. Opzione B: archivio personale di pochi tipi (sonno, allenamenti, peso,
  frequenza a riposo, totali giornalieri) visibile **solo al proprietario**, mai in iCloud, mai ai modelli esterni.

#### WorkoutKit — [documentazione](https://developer.apple.com/documentation/workoutkit)
- iOS 17 / watchOS 10. Crea allenamenti (personalizzati, obiettivo, ritmo, triathlon), li mostra in anteprima, li apre in Allenamento
  su Apple Watch o li **programma** con `WorkoutScheduler` dopo `requestAuthorization()`; compaiono in Allenamento con nome e icona
  dell'app. **Non legge** la libreria di allenamenti del sistema né quelli di altre app: l'«esportazione» è solo dei piani propri.
- Le lezioni Technogym (Reformer, pilates) non sono intervalli o ritmi: il valore è basso. **TO BE**: niente nel bridge; se un giorno
  serve, va in Wellness Booking, che ha già l'app per Watch.

#### HomeKit — [documentazione](https://developer.apple.com/documentation/homekit)
- Capability HomeKit + `NSHomeKitUsageDescription` (senza, l'app si chiude); la persona può negare o revocare l'accesso in
  Impostazioni ([Enabling HomeKit](https://developer.apple.com/documentation/homekit/enabling-homekit-in-your-app)). Il database di
  Casa è condiviso fra l'app Casa e le altre app «da pari» ([HMHomeManager](https://developer.apple.com/documentation/homekit/hmhomemanager)).
  Su Mac solo tramite Catalyst.
- **Si legge**: case, stanze, zone, accessori con servizi e caratteristiche, scene (`HMActionSet`), automazioni (`HMEventTrigger`,
  `HMTimerTrigger`). **Si scrive**: stati delle caratteristiche, scene e automazioni nuove. **Non si legge** nulla del pairing
  (chiavi, codici di configurazione): niente ripristino di una casa, al massimo ricreare scene e automazioni su accessori già
  abbinati.
- **Da provare**: l'accesso a HomeKit con l'app in background (atteso: solo in primo piano) e quanti dettagli delle automazioni di
  Casa espone l'API (condizioni, automazioni basate sulla presenza).
- **Già in casa**: HA comanda tutto e pubblica 70 accessori in Casa; le automazioni stanno in Apple Casa e oggi **non hanno copia**.
- **Decisione di Simone (30/11/2026)**: «una fotografia di Apple Casa… in un tab dentro icloud-control». Il modulo si fa e i dati
  si vedono in una **scheda «Casa»** di iCloud Control, accanto a Riepilogo, Files, Posta e le altre: stanze con i loro accessori,
  scene, automazioni (quando scattano, condizioni, cosa fanno), origine di ogni accessorio e collegamento all'entità di HA, elenco
  delle fotografie con data e dispositivo che l'ha fatta, differenze fra due fotografie (automazione aggiunta, tolta o cambiata),
  ricerca ed esportazione JSON. Casa è condivisa dalla famiglia: la scheda la vedono tutti i profili, nessun dato per persona.
- **TO BE**: modulo «Casa» in sola lettura: fotografia di stanze, accessori (con l'origine: bridge HA, Matter, nativo), scene e
  automazioni, salvata a ogni apertura dell'app, con le differenze fra una fotografia e l'altra. Nessun comando da iCloud Control
  (lo fa HA). Deduplica con HA: il bridge HomeKit di HA mette l'`entity_id` nel numero di serie dell'accessorio (da provare), così
  si collegano accessorio di Casa ed entità di HA.

#### MatterSupport — [documentazione](https://developer.apple.com/documentation/mattersupport)
- iOS 16.1; serve a un'app che è un proprio ecosistema Matter per abbinare dispositivi; non funziona da Catalyst.
  [`matter.allow-setup-payload`](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.matter.allow-setup-payload)
  solo per passare il codice di configurazione.
- In casa l'abbinamento lo fanno Apple Casa e il Matter Server di HA; l'inventario Matter c'è già in HA. **TO BE**: no.

#### Contacts — [documentazione](https://developer.apple.com/documentation/contacts)
- `NSContactsUsageDescription`; da iOS 18 la persona può dare **accesso limitato** a una parte dei contatti
  ([`CNAuthorizationStatus.limited`](https://developer.apple.com/documentation/contacts/cnauthorizationstatus/limited)). Il campo
  **note** richiede [`com.apple.developer.contacts.notes`](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.contacts.notes),
  da chiedere ad Apple prima dell'invio.
- **Si legge** ogni account configurato sul telefono (iCloud, Gmail, **anche Exchange di lavoro**: va escluso). **Si scrive**
  con `CNSaveRequest`; i contatti ripristinati hanno identificativi nuovi; vCard in entrata e uscita con `CNContactVCardSerialization`.
- **Già in casa**: iclouddr copia i contatti iCloud e Gmail (CardDAV, ogni 24 ore); iCloud Control li unisce e trova i doppioni.
- **TO BE**: niente seconda copia. (a) Controllo: numero e impronte dei contatti per account sul telefono contro la copia del NAS;
  (b) ripristino selettivo: dalla copia del NAS (anche da una versione vecchia sul disco Elements) l'app propone i contatti mancanti
  o diversi, mostra l'anteprima e li salva nel contenitore scelto solo dopo conferma.

#### EventKit — [documentazione](https://developer.apple.com/documentation/eventkit)
- Da iOS 17: **niente sola lettura**; per leggere serve l'accesso completo (`requestFullAccessToEvents`,
  `requestFullAccessToReminders`), altrimenti c'è il solo-scrittura che vede un calendario virtuale. Chiavi
  `NSCalendarsFullAccessUsageDescription`, `NSRemindersFullAccessUsageDescription` (senza, iOS nega da solo)
  ([Accessing the event store](https://developer.apple.com/documentation/eventkit/accessing-the-event-store)).
- **Si legge** ogni calendario sul telefono (iCloud, Gmail, iscrizioni, Exchange di lavoro da escludere) e i promemoria.
  **Si scrive**: eventi e promemoria nuovi; il ripristino deve mappare il calendario per nome e account. Alcune funzioni recenti di
  Promemoria (sezioni, sottoattività, tag) potrebbero non essere esposte: da provare.
- **Già in casa**: calendari via CalDAV (ogni ora), promemoria via pyicloud (ogni 24 ore), festività, calendario di famiglia.
- **TO BE**: come per i contatti, controllo e ripristino selettivo (eventi da ICS, promemoria dal JSON del PIM) con anteprima e
  conferma. EventKit è anche la **riserva** se un giorno pyicloud non riuscisse più a leggere i promemoria.

#### PhotoKit — [documentazione](https://developer.apple.com/documentation/photokit)
- `NSPhotoLibraryUsageDescription`; dalla 14 la persona può dare una **libreria limitata** (si controlla con
  `authorizationStatus(for:)`, non con il vecchio metodo che risponde «autorizzato» anche se limitato)
  ([Enhanced privacy](https://developer.apple.com/documentation/photokit/delivering-an-enhanced-privacy-experience-in-your-photos-app)).
  Cronologia delle modifiche con [`fetchPersistentChanges(since:)`](https://developer.apple.com/documentation/photos/phphotolibrary/fetchpersistentchanges(since:))
  da iOS 16: il token può scadere (`persistentChangeTokenExpired`) e allora si riconcilia tutto.
- **Si legge**: elenco delle risorse di ogni foto (originale, versione modificata, video della Live Photo, dati della modifica) e
  i loro byte con `PHAssetResourceManager`; con «Ottimizza spazio» gli originali vanno scaricati da iCloud (lento, consuma dati).
  Album, preferiti, nascoste. **Non si legge**: volti e persone, ricerche di Foto. Gli identificativi locali non sono stabili fra
  dispositivi.
- **Già in casa**: iclouddr scarica le librerie Personale e Famiglia (188.000 elementi), Immich le indicizza.
- **TO BE**: **nessun secondo backup**. Modulo «Controllo foto»: il telefono manda un inventario leggero (data di scatto, nome
  originale, dimensione, tipi di risorsa, album, preferita/nascosta, impronta) e iCloud Control lo confronta con l'indice del NAS:
  foto che mancano sul NAS, Live Photo senza video, modifiche non conservate. Caricare dal telefono **solo ciò che manca**, se
  Simone lo vuole, con `BGContinuedProcessingTask` e upload riprendibile.

#### CloudKit — [documentazione](https://developer.apple.com/documentation/cloudkit)
- Solo i container iCloud dell'app; nessun accesso a Note, Promemoria o altri container (pyicloud di iclouddr usa endpoint web
  privati, fuori dall'SDK). I dati di salute **non possono** stare in iCloud (5.1.3). **TO BE**: niente canale dati in CloudKit;
  le impostazioni dell'app (indirizzo del server) in iCloud KVS come nelle altre app.

#### PassKit, Wallet Passes, Wallet Orders, FinanceKit
- [PassKit](https://developer.apple.com/documentation/passkit): un'app vede **solo i pass dei propri Pass Type ID**
  ([`passes()`](https://developer.apple.com/documentation/passkit/pkpasslibrary/passes())): nessuna lettura generale del Wallet.
  [Wallet Orders](https://developer.apple.com/documentation/walletorders) iOS 16: lo segue l'altra sessione.
- [FinanceKit](https://developer.apple.com/documentation/financekit) (iOS 17): oltre ai dati finanziari gestisce anche gli ordini in
  Wallet, ma richiede l'**entitlement gestito**, un **account Developer da organizzazione** e il login come Account Holder, più
  `NSFinancialDataUsageDescription`. Con un account individuale non è ottenibile. Escluso, come dice la specifica.

#### WeatherKit — [documentazione](https://developer.apple.com/documentation/weatherkit), [REST](https://developer.apple.com/documentation/weatherkitrestapi)
- iOS 16; API REST con token JWT per i server; **attribuzione obbligatoria**; chiave e servizio da attivare nel portale.
- Il Riepilogo usa già Open-Meteo, gratis e senza chiave. **TO BE**: no. Riconsiderare solo se Simone vuole le allerte meteo
  ufficiali (copertura italiana da provare con l'endpoint `availability`).

#### MapKit / CoreLocation — [MapKit](https://developer.apple.com/documentation/mapkit), [MapKit JS](https://developer.apple.com/documentation/mapkitjs), [Maps Server API](https://developer.apple.com/documentation/applemapsserverapi)
- La GUI è web: servirebbe MapKit JS (token Maps). Maps Server API fa geocodifica, ricerca, ETA dal server: **25.000 chiamate al
  giorno** per team, condivise con MapKit JS (verificato). Potrebbe sostituire Nominatim per gli indirizzi del Calendario.
- CoreLocation nel bridge: la posizione la dà già l'app Companion di HA (zone, presenza); nessuna cronologia di Apple Mappe è
  accessibile. **TO BE**: no; MapKit JS eventualmente per la mappa delle Spedizioni (decisione dell'altra sessione).

#### App Intents — [documentazione](https://developer.apple.com/documentation/appintents)
- iOS 16, nessun entitlement. **TO BE**: azioni per Siri e Comandi Rapidi: «Stato di iCloud Control» (giorni al rinnovo, ultimo
  giro, errori), «Sincronizza ora» (oggi `/config/pim-run-now`), «**Invia codice 2FA**» (la persona detta o incolla il codice che
  Apple le ha mandato; al posto di `#nome 123456`), «Riavvia il container» solo per amministratori e con conferma.

#### WidgetKit / ActivityKit — [WidgetKit](https://developer.apple.com/documentation/widgetkit), [ActivityKit](https://developer.apple.com/documentation/activitykit)
- Widget (iOS 14) con giorni al rinnovo della sessione Apple, ultimo giro, errori; Live Activity (iOS 16.1) durante il rinnovo 2FA
  (attesa del codice, 10 minuti), aggiornabile da server con push ActivityKit
  ([guida](https://developer.apple.com/documentation/activitykit/starting-and-updating-live-activities-with-activitykit-push-notifications)).
  Le Live Activity delle spedizioni appartengono all'altra sessione.
- Alternativa senza app: pubblicare gli stessi numeri come sensori in HA e usare widget e notifiche dell'app Companion.

#### VisionKit / Vision / PDFKit — [VisionKit](https://developer.apple.com/documentation/visionkit), [PDFKit](https://developer.apple.com/documentation/pdfkit)
- Scanner di documenti `VNDocumentCameraViewController` (iOS 13), `DataScannerViewController` (iOS 16), OCR di Vision sul telefono,
  PDF con PDFKit. Paperless fa già l'OCR dal server e iOS ha già lo scanner in Note e File.
- **TO BE**: al più un'azione «Scansiona in Paperless» (PDF + checksum inviati all'API di Paperless con il token della persona).
  Bassa priorità; chiedere se in famiglia si usa già un'app Paperless.

#### Foundation Models / Core ML — [Foundation Models](https://developer.apple.com/documentation/foundationmodels)
- iOS 26 (watchOS 27); serve un dispositivo con Apple Intelligence e una regione supportata (`SystemLanguageModel.availability`);
  tre versioni del modello (26.0–26.3, 26.4, 27.0). Nella 27 il framework parla anche con «any server model provider».
- **TO BE**: no per ora. L'AI di casa è il progetto Casa AI (LLM locale su Proxmox), che Simone vuole locale; niente invio
  implicito di dati personali a modelli esterni.

#### MusicKit — [documentazione](https://developer.apple.com/documentation/musickit)
- iOS 15; servizio MusicKit sull'App ID; `MusicLibraryRequest` (iOS 16) legge la libreria della persona; niente audio protetto.
  La musica di casa passa da Plex/Lidarr. **TO BE**: no, salvo che la famiglia usi Apple Music e voglia l'elenco della libreria.

#### File Provider / document picker — [documentazione](https://developer.apple.com/documentation/fileprovider)
- Il File Provider espone i file **dell'app** alle altre app; non dà accesso a iCloud Drive. L'accesso a un file di iCloud Drive
  passa dal document picker (scelto dalla persona). Unraid Drive ha già un File Provider sulle cartelle del NAS. **TO BE**: no;
  eventualmente un'estensione «Condividi con iCloud Control».

#### MailKit — [documentazione](https://developer.apple.com/documentation/mailkit)
- Solo macOS 12+, estensioni dentro Mail. Su iOS non esiste un'API per leggere la posta di Mail. La posta arriva già via IMAP.
  **TO BE**: no.

#### APNs / UserNotifications / BackgroundTasks
- APNs con **chiave token**: le chiavi a livello di team valgono per tutti i topic del team
  ([token-based](https://developer.apple.com/documentation/usernotifications/establishing-a-token-based-connection-to-apns));
  la chiave APNs di Wellness Gateway può servire anche al bridge se è di team (da controllare nel portale: può essere
  legata a un topic). APNs conserva una sola notifica per app per dispositivo offline. Le **notifiche silenziose** (`apns-push-type:
  background`, priorità 5) sono a bassa priorità, **non garantite** e limitate dal sistema; dopo la chiusura forzata dell'app vanno
  perse ([background updates](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app)).
- [BackgroundTasks](https://developer.apple.com/documentation/backgroundtasks): `BGAppRefreshTask` (brevi), `BGProcessingTask`
  (lunghi, quando decide iOS), [`BGContinuedProcessingTask`](https://developer.apple.com/documentation/backgroundtasks/bgcontinuedprocessingtask)
  (iOS 26: parte in primo piano, prosegue in background con avanzamento in una Live Activity, annullabile), sessioni URLSession in
  background per gli upload. **Nessun intervallo garantito**: serve sempre «Sincronizza ora».
- **TO BE**: Telegram resta il canale degli avvisi; APNs serve a svegliare il bridge («sincronizza ora» dalla GUI) e per gli avvisi
  propri dell'app.

#### Altri (CarPlay, CoreMotion, Speech, WatchConnectivity)
- [CarPlay](https://developer.apple.com/documentation/carplay) richiede un entitlement per categoria (audio, navigazione,
  messaggi…): nessuna categoria adatta. CoreMotion: i passi arrivano già da Salute. Speech: nessun caso d'uso. WatchConnectivity:
  solo se un giorno servisse un'app per Watch. **TO BE**: no.

#### Cose che nessuna API pubblica dà
Note di Apple, Messaggi, Password/Portachiavi di iCloud, Posta di iOS, Dov'è, cronologia di Apple Mappe, preferiti di Safari,
l'intero iCloud Drive (solo file scelti dalla persona), le carte del Wallet. Per note, promemoria e Drive resta la strada di iclouddr.

## 3. Blocchi reali

| # | Blocco | Effetto | Chi lo scioglie |
|---|---|---|---|
| B1 | **Distribuzione dell'app alla famiglia.** TestFlight interno vuole che ogni tester sia un utente App Store Connect del team; TestFlight esterno passa la Beta App Review (quindi 5.1.3 e privacy policy) e le build scadono dopo 90 giorni; ad hoc vuole i dispositivi registrati | Decide quanto lavoro di revisione serve | Simone (§7) |
| B2 | **Cloudflare Access + WAF «solo Italia».** Un'app non fa il login Access via browser: serve un service token come per SparkyFitness (header `CF-Access-Client-Id/Secret`). Il WAF blocca chi è all'estero (per esempio chi studia fuori Italia nel 2027) | Senza, il bridge funziona solo in casa | Simone nel pannello Cloudflare |
| B3 | **iCloud Control non ha API con token** e ha il socket Docker. Esporre un'API nuova su Internet nello stesso processo aumenta il rischio | Serve un livello di autenticazione nuovo e limitato (§5) | Progetto (fase 2) |
| B4 | **HealthKit sul server.** 5.1.3 vieta iCloud e l'uso pubblicitario, chiede privacy policy e dichiarazione dei dati. «L'amministratore non vede la salute degli altri» oggi sarebbe solo una regola dell'app: Simone è root sul NAS. Per renderlo vero serve la cifratura con chiave sul telefono (e allora il server non può mostrare grafici) | Cambia il modulo Salute | Simone (§7) |
| B5 | **iOS decide quando il bridge gira.** Archivio Salute cifrato a telefono bloccato, HealthKit al massimo orario per molti tipi, push silenziosi limitati, niente dopo la chiusura forzata | Nessuna promessa di intervalli; stato «non aggiornato» visibile | Progetto |
| B6 | **Volume foto.** 188.000 elementi; con «Ottimizza spazio» gli originali vanno scaricati da iCloud | Solo inventario; upload solo dei mancanti e solo su Wi-Fi e in carica | Progetto |
| B7 | **Note dei contatti**: entitlement da chiedere ad Apple | Senza, il ripristino perde il campo note | Simone (modulo Apple) |
| B8 | **Account individuale**: FinanceKit impossibile; certe capability richiedono l'Account Holder | FinanceKit escluso | — |
| B9 | **Prove solo su dispositivi veri**: HealthKit in background e HomeKit non si provano bene sul simulatore («Background server queries aren't supported on the Simulator») | Ogni modulo chiude con una prova sull'iPhone | Progetto |
| B10 | **Versioni di iOS dei dispositivi di famiglia** sconosciute: contatti limitati da 18, `BGContinuedProcessingTask` da 26 | Decide la versione minima dell'app | Simone (§7) |

## 4. Cosa non promettere
- Nessuna copia completa di iCloud né ripristino di una casa, di Salute o della libreria Foto «come prima»: identificativi, sorgenti
  e modifiche non si ricreano.
- Nessun intervallo di sincronizzazione garantito.
- Nessuna lettura di Wallet, Note, Messaggi, Password, Posta di iOS.
- Un dato vuoto da HealthKit non significa «nessun dato»: può essere un permesso negato.

## 5. ADR-001 — Architettura del bridge

**Contesto.** Servono dati che esistono solo sul telefono (inventari, Casa, eventualmente Salute) e azioni comode (2FA, sincronizza
ora). iCloud Control è il portale; iclouddr fa le copie a senso unico. Wallet vive già dentro iCloud Control su `/v1/*`.

**Decisione.**
1. **Nuova app privata «iCloud Control»** per iPhone (bundle `com.sdimambro.icloudcontrol`), SwiftUI, con le convenzioni delle altre
   app (xcodegen, team di Simone, lingua sorgente italiana, solo font di sistema, impostazioni in iCloud KVS). iPad gratis; Mac e
   Watch solo se servono. Nessuna estensione delle app pubbliche: HealthKit e HomeKit in Unraid Drive o aMule Remote
   complicherebbero la revisione dell'App Store e lo scopo dichiarato (2.5.1). Wellness Booking resta l'eventuale casa di WorkoutKit.
2. **API nuova dentro iCloud Control** (blueprint separato `bridge/`), sotto `/api/bridge/v1/…` (mai `/v1/`, che è di Wallet):
   `POST enroll`, `GET status`, `POST sync/<modulo>`, `GET restore/<modulo>`, `POST intents/<azione>`, `DELETE device`.
   Niente container nuovo (Simone ha già deciso «tutto dentro iCloud Control» per Wallet); da riconsiderare se il rischio del socket
   Docker preoccupa (§7).
3. **Autenticazione a due livelli**: service token Cloudflare dedicato al bridge (come l'app di SparkyFitness) + **token per
   dispositivo** emesso da «Il mio profilo» con un QR monouso (codice a scadenza breve, legato al profilo). Il token sta nel
   Portachiavi del telefono, sul server solo come hash, revocabile dalla pagina «Dispositivi». Nessuna password Apple nel bridge.
   I token del bridge non possono usare le azioni Docker se non quelle che il ruolo del profilo già permette, e sempre con conferma.
4. **Contratto di sincronizzazione** come chiede la specifica: busta con `schema`, `user`, `device`, `source`, `ts` UTC, `rev`,
   `checksum`, `auth_state` (concesso / limitato / sconosciuto), `cursor`, `tombstone`; chiave di idempotenza per lotto; il cursore
   sul telefono avanza solo dopo la conferma del server; conflitti per dominio.
5. **Dati** in `/app/state/bridge/<profilo>/<modulo>.db` (SQLite, uno per persona e modulo, separato da `iclouddb.db`), retention per
   modulo; i moduli sensibili (Salute) visibili solo al proprietario, anche per gli amministratori; audit senza contenuti.
6. **Moduli indipendenti con interruttore per persona**: `inventario-foto`, `contatti`, `calendari`, `casa`, `salute`, `intents`.
   Un modulo non verificato su dispositivo resta spento.
7. **iclouddr non cambia** e resta in sola lettura verso Apple: ogni scrittura verso Apple (ripristino) la fa il telefono, con
   anteprima e conferma della persona.
8. **Notifiche**: Telegram resta il canale principale; APNs con chiave token per svegliare il bridge e per gli avvisi dell'app.

```mermaid
flowchart LR
  subgraph iPhone["iPhone di ogni persona"]
    A["App «iCloud Control»<br/>PhotoKit · Contacts · EventKit<br/>HomeKit · (HealthKit)<br/>App Intents · Widget"]
  end
  A -- "HTTPS + service token CF<br/>+ token dispositivo" --> CF["Cloudflare Access / WAF"]
  CF --> IC["iCloud Control (Flask)<br/>/api/bridge/v1/* · GUI · indice"]
  IC -- "/v1/* (altra sessione)" --- W["Wallet Orders"]
  IC -- "legge" --> NAS["Copie sul NAS<br/>(iclouddr: Drive, foto, PIM)"]
  IC -- "APNs (sveglia)" --> A
  IC -- "Telegram" --> T["Avvisi"]
  D["iclouddr (per persona)"] -- "sola lettura" --> AP["iCloud"]
  D --> NAS
```

**Alternative scartate.** Estendere Unraid Drive o aMule Remote (app pubbliche, scopo diverso); solo app Companion di HA (non
legge Foto, Contatti, Casa né manda inventari); container separato (un servizio in più senza vantaggi per ora); CloudKit come
trasporto (vietato per la salute e non raggiungibile da Unraid).

**Conseguenze.** Un'app in più da mantenere e rilasciare (skill `rilascio-app` da estendere); un'API pubblica in più su iCloud
Control, con test di isolamento fra persone obbligatori; le regole di App Review valgono se si usa TestFlight esterno.

## 6. Piano a fasi (rivisto)

L'ordine della specifica resta; cambiano i contenuti per non duplicare e si anticipa ciò che vale di più con meno rischio.

| Fase | Contenuto | Prova di accettazione |
|---|---|---|
| 2 | Progetto xcodegen dell'app; enrollment con QR; API `/api/bridge/v1` con token per dispositivo; pagina «Dispositivi» nel profilo (ultima sincronizzazione, moduli, revoca); audit; **App Intents** «Stato», «Sincronizza ora», «Invia codice 2FA»; **widget** giorni al rinnovo; APNs di sveglia | Test di isolamento fra due profili (un token di Sofia non legge nulla di Simone), revoca immediata, token scaduto, server non raggiungibile; prova del codice 2FA vero sull'iPhone |
| 3 | Inventario **Foto** e confronto con l'indice del NAS; **Contatti** e **Calendari/Promemoria**: confronto e ripristino selettivo con anteprima (dry run) | Fixture sintetiche; ripristino di un contatto e di un evento di prova sull'iPhone e verifica dell'impronta; nessuna scrittura senza conferma |
| 4 | **Casa** (confermato da Simone): fotografia di Apple Casa dall'app, scheda «Casa» in iCloud Control con differenze fra fotografie e collegamento alle entità di HA; **Salute** solo dopo la decisione su B4 | Fotografia confrontata con la configurazione del bridge HA; HealthKit provato sul dispositivo con dati finti |
| 5 | Wallet e spedizioni (altra sessione); widget/Live Activity delle spedizioni se lo decide quella sessione. WeatherKit e mappe: no | — |
| 6 | Facoltativi: «Scansiona in Paperless», estensione «Condividi con iCloud Control» | — |
| 7 | Prove end-to-end, deploy e rollback, manuale (README, wiki in inglese, La Nostra Casa), rapporto finale | Regressione zero sulle funzioni di iCloud Control |

## 7. Domande per Simone

1. **Salute**: basta SparkyFitness (opzione A) o vuoi un archivio personale di alcuni tipi su Unraid (opzione B)? Con B: va bene
   che sia «solo il proprietario lo vede» come regola dell'app, o vuoi la cifratura con chiave sul telefono (niente grafici sul web)?
2. **Distribuzione**: TestFlight interno (le altre tre persone diventano utenti App Store Connect del team), TestFlight esterno
   (revisione Apple) o ad hoc con dispositivi registrati?
3. **Dispositivi**: quali iPhone/iPad e quale versione di iOS hanno Daniela, Sofia e Maria? Chi ha un Apple Watch? Decide la
   versione minima (proposta: iOS 18, o 26 se sono tutti aggiornati).
4. **Cloudflare**: posso preparare (non creare) un service token e un'eccezione del WAF solo per `/api/bridge/v1/*`, utile anche
   a chi è all'estero?
5. **Dove vive l'API**: dentro iCloud Control (consigliato, come Wallet) o in un container a parte per tenere lontano il socket
   Docker?
6. **Moduli**: la fotografia di Apple Casa in una scheda di iCloud Control è **confermata** (30/11). Per gli altri: confermi le
   priorità (2FA e widget → controllo foto/contatti/calendari con ripristino)? La Casa va anticipata rispetto alla fase 4?
   Quali non ti interessano?
7. **Foto**: solo controllo di completezza o anche caricare dal telefono ciò che manca sul NAS?
8. **Note dei contatti**: chiedo ad Apple l'entitlement (modulo online) o il ripristino può fare a meno delle note?
9. **APNs**: la chiave APNs di Wellness Gateway è di team o legata a Wellness? (si vede nel portale, Keys)
10. Usate **Apple Music** in famiglia o un'app per **Paperless** sul telefono? Se no, MusicKit e scanner restano fuori.

## 8. Metodo e limiti di questa valutazione

- Documentazione letta dagli indici JSON di `developer.apple.com/tutorials/data/documentation/…` (stesso contenuto delle pagine),
  incluse le pagine degli entitlement; App Review Guidelines dalla pagina ufficiale (aggiornata al 16/10/2026, punti 2.5.1, 2.5.4 e
  5.1.3); SDK installati con `xcodebuild -showsdks`.
- **Non provato su dispositivo**: HomeKit in background, dettagli delle automazioni esposti da HomeKit, numero di serie degli
  accessori del bridge HA, funzioni di Promemoria via EventKit, disponibilità di WeatherKit e lingua di Foundation Models in Italia.
  Restano «da provare» finché un modulo non le chiude.
- La disponibilità bancaria di FinanceKit e le regole di EnergyKit vengono dalle pagine Apple (EnergyKit: solo Stati Uniti
  continentali).
