# Parcel: analisi funzionale e possibilità d'integrazione

Stato al 30/11/2026, fase 1. Parcel (parcelapp.net, app iOS/macOS con web app web.parcelapp.net) è il **riferimento
funzionale**, non una dipendenza. La web app autenticata **non è stata ispezionata**: richiede un account con Premium
e il login di Simone nel browser (vedi §4).

## 1. Cosa è pubblico (evidenze)

| Fonte | Cosa dice |
|---|---|
| web.parcelapp.net (pagina pubblica) | accesso con email e password o «Accedi con Apple»; serve l'app Parcel con abbonamento Premium; dalla web app si aggiungono, modificano ed eliminano spedizioni e si vede lo storico |
| parcelapp.net/help/api-view-deliveries.html | API ufficiale **in lettura**: `GET https://api.parcel.app/external/deliveries/` con intestazione `api-key` (chiave generata in web.parcelapp.net), `filter_mode=active|recent`; **20 richieste/ora**; risposta in cache (la chiamata non fa aggiornare il tracking); solo Premium; «non pensata come sostituto completo dell'app» |
| parcelapp.net/help/api-add-delivery.html | API ufficiale **in scrittura**: `POST https://api.parcel.app/external/add-delivery/` con `tracking_number`, `carrier_code` (elenco in `https://api.parcel.app/external/supported_carriers.json`), `description`, facoltativi `language`, `send_push_confirmation`, `postcode`, `email`; **20 richieste al giorno**, contano anche quelle fallite; una spedizione per richiesta; il tracking arriva dopo |

Campi di una spedizione nell'API di lettura: `carrier_code`, `description`, `status_code` (0 = completata … 8 = il
corriere ha i dati ma non il pacco), `tracking_number`, `events[]` (`event`, `date`, `location`, `additional`),
`extra_information`, `date_expected`, `date_expected_end`, `timestamp_expected`, `timestamp_expected_end`.

## 2. Modello funzionale osservabile (da fonti pubbliche)

- **Ciclo di vita:** aggiunta (a mano, API, o rilevata) → eventi del corriere → consegnata/completata; finestre di
  consegna stimate con inizio e fine (`date_expected`, `date_expected_end`): stesso concetto di
  `estimatedDeliveryAt` + `estimatedDeliveryWindowDuration` di Wallet.
- **Rilevamento del corriere:** il codice corriere è esplicito nell'API (nessun riconoscimento automatico garantito
  via API: «il formato del tracking deve essere noto»).
- **Eventi:** lista di eventi testuali con data e luogo; lo stato è un numero da 0 a 8.
- **Aggiornamento:** lato Parcel, non controllabile dall'API (la lettura è in cache).
- **Notifiche:** push dell'app Parcel (`send_push_confirmation` all'aggiunta).

Da osservare nella sessione autenticata (non ancora fatto): stati intermedi mostrati, come gestisce multi-collo e
tracking riutilizzati, frequenza reale degli aggiornamenti, archiviazione, rilevamento da email.

## 2-bis. Interfaccia dell'app (screenshot dell'account di Simone, 30/11/2026)

Elenco con icona colorata per stato, nome dato dall'utente, ultimo evento e consegna prevista; dettaglio con tracking e
corriere, cronologia (giorno e ora, luogo, testo), «Vedi la cronologia completa», mappa con il percorso tratteggiato;
azioni rinomina, elimina, segna consegnata, apri pagina del corriere, traduci, condividi, cerca. Gli eventi con luogo sono
quelli del corriere. Riproduzione funzionale indipendente in `spedizioni-tab.md`. Decisione di Simone: **Parcel non si
usa** come fonte («parcel no»), resta solo il riferimento.

## 3. Confronto: integrazione ufficiale con Parcel vs motore indipendente

| Aspetto | Parcel via API ufficiale | Motore indipendente (questo progetto) |
|---|---|---|
| Costo/accesso | Premium obbligatorio, una chiave per account | nessun abbonamento |
| Limiti | 20 aggiunte/giorno, 20 letture/ora | solo quelli dei corrieri e delle email |
| Copertura corrieri | quella di Parcel (elenco giornaliero) | GLS e BRT prima, poi gli altri (parser propri) |
| Dati in tempo reale | eventi del corriere letti da Parcel | email + link ufficiale; stato «non verificato in tempo reale» se il corriere non ha API utilizzabili |
| Privacy | tracking, descrizione e CAP passano a un servizio esterno | resta sul NAS |
| Famiglia (4 persone) | un account Parcel per persona o tutto su quello di Simone | isolamento per persona già nel modello |
| Wallet | Parcel non scrive negli Ordini di Wallet | obiettivo del progetto |

**Proposta:** motore indipendente come base. Parcel **facoltativo**, solo se Simone ha già Premium: un adattatore
«fonte eventi» che legge `deliveries` (20/ora bastano con un giro ogni 5–10 minuti per tutto l'account) e arricchisce
gli stati delle spedizioni già note, marcando la fonte come `parcel`. Niente uso di API private della web app.

## 4. Sessione autenticata (da fare solo con il consenso di Simone)

Se Simone ha Premium: login **fatto da lui** nel browser integrato su web.parcelapp.net; io guardo solo pagine e
richieste del suo account, senza salvare password, cookie o token nelle trascrizioni; eventuali HAR anonimizzati
(tracking, email, indirizzi sostituiti) in `docs/parcel-har/`. Le interfacce osservate restano documentazione:
nessuna chiamata a endpoint non documentati nel codice di produzione.

## 5. Corrieri GLS e BRT (per la fase 4)

Ricerca iniziale: per GLS Italia le API ufficiali di tracking richiedono un contratto da mittente (credenziali di
sede/cliente, oggi unificate nel portale sviluppatori GLS Europa); per BRT non è stata trovata un'API pubblica di
tracking per i destinatari. Aggregatori (AfterShip, TrackingMore) offrono GLS Italia a pagamento. **Nessuna API
gratuita da promettere**: base = email del negozio/corriere + link ufficiale, stato marcato come non verificato in
tempo reale. Da approfondire nella fase 4 prima di scrivere gli adattatori.
