# Decisioni e blocchi

Aggiornato il 30/11/2026 (fine della fase 1). «Proposta» = scelta mia da confermare; «Decisa» = confermata da Simone.

## Blocchi (servono azioni di Simone)

| # | Blocco | Cosa serve | Sblocca |
|---|---|---|---|
| ~~B1–B3~~ | **Risolti il 30/11/2026**: Order Type ID, Merchant ID e certificato creati | | |
| B1 | Nessun Order Type ID nel team (l'API non li elenca: va guardato nel portale) | crearlo dal portale (§5.1 di `apple-wallet-poc.md`) | prove A e B |
| B2 | Nessun Merchant ID nel team | crearlo dal portale (gratis, senza certificato di pagamento) | prove A e B |
| B3 | Nessun Order Type ID Certificate | caricare la CSR che genero io e scaricare il `.cer` | prove A e B |
| B4 | Prova sull'iPhone | prove A e B, con screenshot | decisione go/no-go |
| ~~B5~~ | **Risolto il 30/11/2026**: app Access «icloud» con Bypass solo su `icloud.manieridimambro.it/v1` ed eccezione per `/v1/` nella regola WAF «Home Services solo Italia» (fatte da Simone, verificate via API) | | |
| B7 | Chiave API di Parcel (Premium) | se Simone ha Premium: chiave generata su web.parcelapp.net salvata in `~/Claude/RestoreMac/wallet-orders/parcel-api-key` (600), mai in chat | stato vero del corriere per tutti i 310 corrieri |
| B6 | Email vere GLS e BRT per i test | ok a cercarle nelle Maildir di famiglia e a farne fixture anonimizzate (indirizzi, nomi, tracking sostituiti) | fase 2 |

## Decisioni aperte

| # | Tema | Proposta |
|---|---|---|
| D1 | Nome e posto del progetto | `~/Claude/WalletShipments/git/wallet-shipment-bridge`, repository GitHub **privato** `sidimam/wallet-shipment-bridge` (creato il 30/11/2026; `fase1-poc` unito in `main` lo stesso giorno, quando Simone ha deciso di proseguire). **Dal 30/11/2026 sera unito in iCloud Control** (`gui/bridge`, `gui/wallet_orders`, `tests/`, `tools/wallet-poc/`, `docs/wallet/`) e repository archiviato |
| D2 | Identificativi Apple | `order.com.sdimambro.spedizioni`, `merchant.com.sdimambro.spedizioni`, nome visibile «Spedizioni di casa» |
| D3 | Negozio mostrato in Wallet | nome del negozio come testo (`merchant.displayName`), **nessun logo del negozio** (marchi di terzi), logo generico nostro; `orderProvider` = «Spedizioni di casa» |
| D4 | Dove gira il servizio | **Decisa da Simone (30/11/2026): dentro iCloud Control**, che «deve fare da tunnel, mai il mio Mac». Al posto del container separato proposto prima: modulo in iCloud Control, che ha già posta, indice, persone, ruoli e rotta Cloudflare. Rischio da contenere: iCloud Control monta `docker.sock`, quindi i `/v1/*` pubblici restano piccoli, autenticati per ordine, con limiti di dimensione e senza nessun accesso al resto dell'app |
| D5 | Posta | riuso delle Maildir di iclouddr, nessuna nuova connessione IMAP; Gmail/Outlook solo se Simone attiva la posta di quegli account |
| D6 | Esposizione | **webServiceURL = `https://icloud.manieridimambro.it/`** (rotta esistente del tunnel «Home Tunnels» verso :8787). Serve un'app Access **separata** con Bypass solo per il percorso `icloud.manieridimambro.it/v1` (lo fa Simone dal pannello: il token dell'assistente non può), il resto resta dietro «Cloudflare protection 2» (Famiglia). Più un'eccezione nel WAF «solo Italia» per `/v1/*`, altrimenti gli aggiornamenti all'estero (es. Erasmus in Svezia, primavera 2027) non arrivano |
| D7 | APNs | prima il certificato Order Type ID (nessuna chiave in più); chiave .p8 solo se il test lo richiede |
| D8 | Parcel | Simone, 30/11/2026: «integra tutti i corrieri da parcel». Codici e catalogo (310 corrieri) di Parcel per tutti i corrieri; parser propri per quelli della posta di famiglia; API ufficiale Premium (20 aggiunte/giorno, 20 letture/ora) come fonte degli eventi veri **se c'è la chiave** (B7) |
| D9 | GLS/BRT | email + link ufficiale, stato «non verificato in tempo reale» finché non c'è un'API autorizzata |
| D10 | Amazon | **Decisa** (Simone, 30/11/2026: «quelli amazon già funzionano da soli con wallet»): escluse le email Amazon e le consegne «da AMAZON EU». **Eccezione** (Simone, 30/11/2026 pomeriggio: «ci sono delle spedizioni che hanno bisogno di un QR code o pin per essere ritirate e wallet non lo presenta»): i pacchi da ritirare (`pickup-point@amazon.*`, «Pacco pronto per il ritiro») entrano con codice di ritiro e Code 128; «Ritirato» li chiude |
| D11 | Scansione iniziale | ultimi 30 giorni di posta, configurabile |
| D12 | Notifiche Telegram | prefisso nuovo `SPEDIZIONI:` (da aggiungere all'elenco della regola dei prefissi) |

## Decisioni prese

| Data | Decisione |
|---|---|
| 30/11/2026 | Fase 1 fatta senza toccare la produzione: niente container, rotte o template modificati |
| 30/11/2026 | PoC con sola libreria standard di Python + openssl/curl (nessun pacchetto da installare) |
| 30/11/2026 | Prova B con tunnel rapido `trycloudflare.com` dal Mac: nessuna modifica all'account Cloudflare né al NAS |
| 30/11/2026 | Fase 2 avviata da Simone prima del certificato: lettura della posta vera (sola lettura, dentro icloud-control), Amazon escluso, tutti i corrieri del catalogo Parcel |
| 30/11/2026 | Le giacenze sono «ritiri» in Wallet (`PickupFulfillment` `readyForPickup`), non «problemi» |
| 30/11/2026 | Parcel escluso (Simone: «parcel no»): stati solo dalle email |
| 30/11/2026 | Solo spedizioni ancora da consegnare: le consegnate non entrano nel database, quelle già in Wallet ricevono l'ultimo aggiornamento e basta |
| 30/11/2026 | Il tunnel temporaneo dal Mac è stato fermato: mai più web service sul Mac (Simone). Gli ordini aggiunti oggi con l'indirizzo `trycloudflare.com` non si aggiornano: si rimandano con l'indirizzo di iCloud Control |
| 30/11/2026 | Gli ordini vanno anche per email nella casella iCloud di ciascuno, con il `.order` allegato (Simone): automatico a ogni spedizione nuova da consegnare |
| 30/11/2026 | Scheda «Spedizioni» in iCloud Control con la logica di Parcel (vedi `spedizioni-tab.md`): filtri, persone, corriere, link al corriere, mappa con i passaggi spedizione per spedizione |
| 30/11/2026 | Eventi del corriere dalla **pagina pubblica ufficiale di tracking** (la stessa di «Monitora»), a bassa frequenza, senza login né API private. GLS verificato (eventi con data, luogo e stato già nell'HTML); gli altri corrieri si verificano uno per uno, altrimenti restano gli eventi delle email |
