# Apple Wallet Orders: fattibilità e PoC (gate della fase 1)

Stato al 30/11/2026. Fonti lette: documentazione Apple `walletorders` (Order, ShippingFulfillment, PickupFulfillment,
Merchant, OrderProvider, LineItem, «Creating the source for an order», «Building a distributable order package», i
cinque endpoint del web service), WWDC22 10041, Tech Talk 110336, applepaydemo.apple.com/order-tracking, la guida di
parcelLab (piattaforma terza). Dove le fonti non dicono una cosa, è scritto «non documentato».

## 1. Esito in breve

| Domanda | Risposta | Fonte |
|---|---|---|
| Wallet Orders è una cosa diversa da pass e FinanceKit? | Sì: pacchetto `.order` (MIME `application/vnd.apple.finance.order`), sezione **Ordini** di Wallet, iOS 16+. I pass `.pkpass` (PassKit) finiscono fra i pass; FinanceKit è l'API delle app per leggere transazioni/ordini, non serve qui | doc Apple, WWDC22 |
| Serve un Pass Type ID? | **No**: serve un **Order Type ID** e il suo «Order Type ID Certificate» | «Building a distributable order package» |
| Serve un'approvazione o un entitlement? | Non documentato per gli ordini (l'entitlement di cui parla la WWDC22 riguarda la verifica d'identità). Si crea dal portale: Identifiers → + → Order Type ID | WWDC22, doc |
| Serve Apple Pay? | No per il pacchetto. Apple Pay è il modo «senza attrito» per i negozi; il test ufficiale è l'AirDrop del file | doc |
| Serve un Merchant ID? | **Sì, di fatto**: `merchant.merchantIdentifier` è obbligatorio e la guida di risoluzione problemi chiede che corrisponda all'account del certificato. Il Merchant ID si crea gratis nel portale; non serve il certificato di pagamento | Merchant, «Troubleshoot issues» |
| Ordini di negozi terzi (Zalando, eBay…)? | Lo schema lo permette: `merchant.displayName` è testo libero e `orderProvider` esiste proprio per «order data not provided by the merchant, but by a third party». Apple cita piattaforme terze (Shopify, Narvar, Route). **Nessuna regola trovata** né a favore né contro un uso familiare privato; parcelLab usa però gli ID del negozio. Da confermare sul dispositivo | Order, OrderProvider, WWDC22, parcelLab |
| Distribuzione | AirDrop (documentato), link HTTPS con MIME `application/vnd.apple.finance.order` (MIME documentato per l'endpoint degli ordini; il comportamento di Safari va provato), allegato in Mail (da provare). Niente inserimento silenzioso | doc, demo |
| Aggiornamenti | Wallet registra il dispositivo sul nostro `webServiceURL`; noi mandiamo un push APNs (topic = Order Type ID, payload vuoto) e Wallet riscarica l'ordine. Senza `/v1/log` che risponde 200 Wallet **ignora i push** | doc, demo |
| APNs: certificato o chiave? | Tech Talk: «You can use the Order Type ID certificate to communicate with APNs». La demo Apple usa una chiave APNs (.p8). Il PoC supporta entrambi; quale funzioni lo dice il test sul dispositivo | Tech Talk 110336, demo |
| Amazon già in Wallet | Non leggibile da terzi: si escludono le email Amazon con una regola configurabile | specifica §4, nessuna API |

**Verdetto tecnico:** fattibile secondo la documentazione, con due incognite che solo l'iPhone può sciogliere:
(1) Wallet accetta un ordine il cui negozio non è il titolare dell'Order Type ID? (2) gli aggiornamenti via push
arrivano senza nuova conferma? Il PoC è costruito per rispondere a entrambe.

## 2. Prerequisiti (stato al 30/11/2026, fine giornata)

P1 Order Type ID, P2 Merchant ID, P3 certificato e P4 intermedio WWDR G4 sono **fatti** (vedi changelog 0.2.1). Restano P5
(chiave APNs, solo se il push con il certificato non basta) e P6 (prove sull'iPhone). Tabella di partenza:

| # | Cosa | Stato | Chi |
|---|---|---|---|
| P1 | Order Type ID `order.com.sdimambro.spedizioni` | da creare (l'API non li elenca: verificare nel portale che l'opzione «Order Type IDs» compaia) | Simone nel portale |
| P2 | Merchant ID `merchant.com.sdimambro.spedizioni` | nessun Merchant ID nel team | Simone nel portale |
| P3 | Order Type ID Certificate (da CSR) | nessuno | CSR e chiave li genero io sul Mac (chiave in `RestoreMac/wallet-orders/`, 600, mai in chat); upload e download dal portale li fa Simone |
| P4 | Intermedio WWDR che ha emesso il certificato | da scaricare da apple.com/certificateauthority dopo aver visto l'emittente (`poc.py diag` lo dice) | io, con l'ok al download |
| P5 | Per APNs a token: chiave APNs .p8 | non so se esiste (l'API non elenca le chiavi); con il metodo a certificato non serve | Simone, solo se il certificato non basta |
| P6 | iPhone con iOS 16+ | iPhone 17 Pro Max di Simone | Simone |

## 3. Il PoC costruito (cartelle `wallet_orders/` e `poc/`)

Solo libreria standard di Python 3.9+ e `openssl`/`curl` del sistema: niente software nuovo da installare.

| Parte | File | Cosa fa |
|---|---|---|
| Modello | `wallet_orders/model.py` | spedizione interna → `order.json` (schemaVersion 1, `ecommerce`), mappa degli stati, `orderIdentifier` stabile e opaco (SHA-256 di persona+corriere+tracking), nessuna ETA inventata |
| Controllo | `wallet_orders/validate.py` | chiavi obbligatorie, valori ammessi (`open/completed/cancelled`; `open/processing/onTheWay/outForDelivery/delivered/shipped/issue/cancelled`…), RFC 3339, durate ISO 8601, https, immagini citate presenti |
| Pacchetto | `wallet_orders/package.py` | `manifest.json` con SHA-256, firma PKCS #7 staccata con `openssl smime` (PEM o `.p12` + file password), zip `.order`, limite 5 MB; `verify()` per le prove |
| Certificati | `wallet_orders/certs.py` | UID = Order Type ID, OU = Team ID, scadenza, intermedio giusto, catena fino alle radici Apple (nessun segreto stampato) |
| Web service | `wallet_orders/webservice.py` | i cinque endpoint ufficiali con `AppleOrder <token>`, 201/200/204/304/401 come da documentazione, `Last-Modified`/`If-Modified-Since`, link temporaneo HMAC (15 min) per il primo download |
| Dati | `wallet_orders/store.py` | SQLite WAL: shipments, wallet_orders (token casuale per ordine, `updatedAt` monotono), wallet_registrations, wallet_logs |
| Push | `wallet_orders/apns.py` | HTTP/2 via curl, certificato o JWT ES256; 410 → registrazione tolta; chiavi passate a curl da stdin |
| Comando | `poc/poc.py` | `test-certs`, `diag`, `seed`, `build`, `serve`, `link`, `advance`, `push`, `show` |

Mappa degli stati (scelta del PoC, da confermare sul dispositivo):

| Interno | Wallet `fulfillment.status` | Ordine | Testo |
|---|---|---|---|
| detected | open | open | Spedizione rilevata dalla posta |
| label_created | processing | open | Etichetta creata, in attesa del corriere |
| in_transit | onTheWay | open | In viaggio |
| out_for_delivery | outForDelivery | open | In consegna oggi |
| available_for_pickup | issue | open | In giacenza al punto di ritiro (alternativa da provare: `PickupFulfillment` con `readyForPickup`) |
| delivered | delivered (+ `deliveredAt`) | **completed** | Consegnata |
| exception | issue | open | Problema con la consegna |
| returned | issue | open | Reso al mittente |
| unknown | open | open | Stato non verificato in tempo reale |

## 4. Prove eseguite senza iPhone (30/11/2026, Mac, Python 3.9.6, LibreSSL 3.3.6)

Con una CA e un certificato **di prova** generati al volo (Wallet non li accetta; servono a provare il meccanismo):

- `python3 tests/test_wallet_orders.py`: **14 prove, tutte ok**. Coprono: pacchetto firmato e verificato, contenuto
  esatto dello zip, manomissione rilevata, tutti i 9 stati validi, errori del validatore, deduplica per tracking
  normalizzato e isolamento fra persone, `updatedAt` monotono, diagnostica del certificato, registrazione
  (401 senza token, 401 con token di un altro ordine, 201, 200, 400 su pushToken non valido), elenco con
  `ordersModifiedSince` (200/204), download con `Last-Modified` → 304 → 200 dopo l'aggiornamento, aggiornamento nello
  stesso secondo (regressione trovata nella prova HTTP e corretta), `/v1/log` (200, 400 oltre 64 KB), link
  temporaneo (200, manomesso 404, scaduto 404), composizione della richiesta APNs con certificato e con JWT.
- Prova dal comando con un vero server HTTP su 127.0.0.1: firma da `.p12` con password, `seed` → `build` (6,8 KB) →
  `serve` → registrazione 401/201/200 → elenco 200 → ordine 200 `application/vnd.apple.finance.order` → 304 →
  `/v1/log` 200 → `advance delivered` → 200 con `delivered`/`completed` → cancellazione 200 → elenco 204. Nei log del
  server non compaiono token né identificativi del dispositivo.

**Non provato** (serve il certificato vero o l'iPhone): accettazione del pacchetto da parte di Wallet, comparsa nella
sezione Ordini, registrazione reale del dispositivo, push APNs verso Apple (il Mac usa curl con SecureTransport: il
push va mandato dal container Linux o con il metodo a token), aggiornamento senza conferma, comportamento di Safari e
Mail con il link.

## 5. Istruzioni per il passo con l'iPhone

### 5.1 Nel portale Apple (Simone, circa 10 minuti)

1. developer.apple.com/account/resources/identifiers/list → **+** → **Order Type IDs** → Descrizione «Spedizioni di
   casa», identificativo `order.com.sdimambro.spedizioni`. *Se «Order Type IDs» non compare fra le opzioni, fermarsi:
   è il blocco principale, va riferito.*
2. Di nuovo **+** → **Merchant IDs** → «Spedizioni di casa», `merchant.com.sdimambro.spedizioni`. Nessun certificato
   di pagamento.
3. Dirmi «fatto»: genero sul Mac la chiave e la richiesta di certificato con
   `openssl req -new -newkey rsa:2048 -nodes -keyout ~/Claude/RestoreMac/wallet-orders/order-type-id.key -out ~/Claude/RestoreMac/wallet-orders/order-type-id.csr -subj "/CN=Spedizioni di casa"`
   (cartella 700 nel kit RestoreMac, file 600: fuori dal repository e fuori da `mirror.sh`; la chiave non esce dal Mac).
4. Certificates → **+** → **Order Type ID Certificate** → scegliere `order.com.sdimambro.spedizioni` → caricare
   `~/Claude/RestoreMac/wallet-orders/order-type-id.csr` → scaricare il `.cer` in `~/Downloads`. Io lo converto in
   `RestoreMac/wallet-orders/order-type-id.pem`,
   scarico l'intermedio WWDR indicato da `poc.py diag` e rilancio `diag` finché dice OK.
5. Copia di sicurezza: stanno già nel kit RestoreMac (copia sul NAS in `programs/RestoreMac`); sul NAS, per il
   container, andranno in `/mnt/user/appdata/wallet-bridge/secrets` (600, montata in sola lettura).

### 5.2 Prova A: il pacchetto (solo firma, nessun server)

1. `python3 poc/poc.py --config poc/config.json seed` e `build <OID> -o ~/Desktop/prova-gls.order`
   (in `config.json` togliere `webServiceURL` per questa prova: pacchetto statico).
2. AirDrop del file all'iPhone. **Atteso:** finestra «Aggiungi ordine» di Wallet. Toccare Aggiungi.
3. Aprire Wallet → **Ordini** (in alto a destra nel menu «…» oppure nella sezione Ordini): l'ordine «Negozio di prova»
   con la spedizione GLS «In viaggio» deve essere lì, **non** fra le carte/pass.
4. Evidenza: due screenshot (finestra di aggiunta, sezione Ordini). Se compare un errore, annotarne il testo esatto.

### 5.3 Prova B: web service, link e aggiornamento via push

1. Sul Mac: `cloudflared tunnel --url http://127.0.0.1:8596` (tunnel rapido temporaneo di Cloudflare, già installato;
   indirizzo casuale `*.trycloudflare.com`, nessuna modifica all'account Cloudflare né al NAS). Copiare l'indirizzo in
   `webServiceURL` e `publicBaseURL` di `poc/config.json`.
2. `seed` con `testTracking` nuovo (es. `TEST0000000002`: l'indirizzo del servizio cambia a ogni tunnel), poi
   `serve --port 8596` e `link <OID>`.
3. Sull'iPhone **in rete cellulare** (prova fuori casa): aprire il link in Safari entro 15 minuti → Aggiungi.
   **Atteso nel log del server:** `POST /v1/devices/…/registrations/… 201` e `GET /v1/orders/… 200`.
   Ripetere la prova mandando il link per email a se stessi e aprendolo da Mail.
4. `advance <OID> out_for_delivery`: **atteso** push 200 da APNs, notifica sull'iPhone, Wallet mostra «In consegna
   oggi» **senza chiedere conferma**. Poi `advance <OID> delivered`: ordine chiuso, «Consegnata».
5. `show <OID>`: registrazioni e messaggi di `/v1/log` (gli errori di Wallet arrivano lì).
6. Se il push con il certificato fallisce (403 o errore TLS), riprovare con `"auth": "token"` e una chiave APNs .p8
   (P5) e annotare quale dei due funziona.

### 5.4 Criteri di go / no-go

- **Go:** A e B riuscite (ordine nella sezione Ordini, aggiornamento via push senza nuova conferma). Si passa alla fase 2
  (ingestion e parser GLS/BRT).
- **Go con riserva:** A riuscita, B riuscita solo in parte (per esempio aggiornamento solo all'apertura di Wallet):
  si prosegue, con l'aggiornamento al pull documentato come limite.
- **No-go:** Order Type ID non disponibile nel portale, oppure Wallet rifiuta l'ordine di un negozio terzo. Proposte
  alternative: pass `.pkpass` dinamici (servono un Pass Type ID e il suo certificato; **non** compaiono nella sezione
  Ordini), oppure email standardizzata letta da Apple Intelligence (sperimentale, nessuna garanzia).

## 5.5 Risultati delle prove sull'iPhone (30/11/2026)

| Prova | Esito | Note |
|---|---|---|
| A — AirDrop di un `.order` statico (senza web service) | **Accettato**: finestra «Aggiungi ordine», poi l'ordine «non rimane» (Simone) | Motivo non noto: senza `webServiceURL` Wallet non ha dove scrivere i log. Non riprovato: superato dalla prova con web service |
| Email con `.order` allegato (con web service sul tunnel temporaneo) | **Aggiunti e rimasti**: due «SEKO Logistics – Arriva oggi» nella sezione **Ordini** (screenshot) | Firma, schema, Merchant ID e Order Type ID quindi funzionano |
| «Monitora spedizione» | Portava a `icloud.manieridimambro.it/spedizioni/…` (Access + 404) | Corretto nella 0.2.2: pagine pubbliche del corriere |
| Registrazione del dispositivo sul web service | **Riuscita** con iCloud Control 3.32.0 (`https://icloud.manieridimambro.it/v1`, Bypass Access): 09:53 e 09:54 `POST …/registrations/…` 201 per i due ordini GLS aggiunti dall'email, subito dopo `GET /v1/orders/…` 200 | Sul tunnel temporaneo del mattino nessuna registrazione: probabilmente l'ordine era stato aggiunto da un pacchetto senza web service |
| Aggiornamento via push | Push a vuoto (nessuna modifica) accettato da APNs (200) con il certificato Order Type ID; Wallet non ha chiamato il servizio nei 2 minuti successivi | Da verificare al primo cambio vero (consegna GLS): atteso `GET /v1/devices/…/registrations/…?ordersModifiedSince=` e poi `GET /v1/orders/…` |
| Aggiornamento via push, giro completo | **Riuscito una volta**: alle 09:59 Wallet (`financed/376.1.6`) ha chiamato `GET …/registrations/…` 200 e poi `GET /v1/orders/…` 304 per i due GLS | Visto nelle statistiche Cloudflare (`httpRequestsAdaptiveGroups`, filtro sul percorso `/v1%`). Il percorso push → lista → ordine quindi funziona |
| Push dopo la consegna GLS (11:30, 11:48, 11:50, 11:57, 12:05) | APNs 200 ogni volta (anche con `apns-push-type: background`, priorità 5), ma **nessuna richiesta dell'iPhone**, né arrivata né bloccata da Cloudflare | L'iPhone rimanda gli aggiornamenti: probabile limite dei push in background dopo molti push di prova, o telefono bloccato. Non mandare raffiche di push. Aprire l'ordine in Wallet forza il `GET /v1/orders/…` |
| Aggiornamento alla consegna | **Riuscito**: dopo il push delle 12:05:40, alle 12:08 Wallet ha chiamato `GET …/registrations/…` 200 e poi `GET /v1/orders/…` 200 per i due GLS; Simone conferma «Consegnato» | Ritardo di circa 2–3 minuti: il controllo fatto 90 secondi dopo il push era troppo presto. I push precedenti (11:30–11:57) non avevano avuto risposta, forse per i molti push di prova. Per verificare un push aspettare almeno 5 minuti e guardare le statistiche Cloudflare |
| `POST /v1/log` | Quelli visti dopo i push erano la verifica periodica di iCloud Control (`iCloudControl-verifica`), non Wallet | Dal tunnel i corpi chunked arrivano con la cornice dei blocchi: tolta nella 0.5.3 |
| Posizione in Wallet | Gli ordini Amazon compaiono nella schermata principale di Wallet, i nostri solo toccando l'icona «Ordini» | Le regole con cui Wallet sceglie cosa mostrare in primo piano non sono documentate: da studiare (candidati: immagine del prodotto nei `lineItems`, registrazione al web service, notifiche attive); nessuna promessa |

## 6. Limiti da non promettere

- Nessun inserimento silenzioso: ogni ordine nuovo richiede il tocco su «Aggiungi».
- Nessuna sincronizzazione bidirezionale: non si sa se l'utente ha cancellato l'ordine da Wallet finché il dispositivo
  non chiama la DELETE; un click sul link non dimostra l'installazione (la dashboard mostrerà «registrato» solo dopo
  la POST di registrazione).
- APNs avvisa che c'è un aggiornamento, non porta l'ordine: Wallet lo riscarica da `/v1/orders`.
- Gli ordini creati su macOS non si vedono nell'interfaccia di macOS (demo Apple).
