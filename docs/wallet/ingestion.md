# Ingestion della posta e corrieri (fase 2, avviata il 30/11/2026)

Richiesta di Simone (30/11/2026): «deve prendere gli attuali messaggi di posta e vedere il tracking delle cose non
ancora consegnate e proporli in wallet»; «quelli amazon già funzionano da soli con wallet, il problema sono tutti gli
altri corrieri»; «integra tutti i corrieri da parcel».

## Flusso

```text
/mnt/user/documents/<Persona>/<Account>/Posta   (Maildir di iclouddr, sola lettura)
  → bridge/scan.py: file degli ultimi N giorni (30 di base) → intestazioni → solo mittenti di corrieri e negozi
  → bridge/mailparse.py: testo plain + HTML ripulito, link (mai aperti)
  → bridge/parsers.py: avvistamenti (corriere, tracking, stato, direzione, negozio, ordine, data stimata, link ufficiale)
  → aggregazione per (persona, corriere, tracking): stato dell'email più recente, «consegnata» finale
  → poc.py import-scan → SQLite → poc.py proposals / pagina /poc/proposals/<link firmato> → «Aggiungi a Wallet»
```

Finché il container `wallet-bridge` non è approvato, `poc/remote_scan.py` fa girare lo scanner dentro `icloud-control`
(che monta già `/documents`): il codice arriva da stdin e resta in memoria, nel container non si scrive nulla, esce
solo il JSON delle spedizioni (nessun testo delle email). I candidati vengono dall'indice di ricerca di iCloud Control
(sola lettura): 14 secondi per tutta la famiglia. **Attenzione:** il nome dei file Maildir porta l'ora del download di
iclouddr (copia completa di novembre 2026), non quella di arrivo: il filtro per data usa l'intestazione `Date`.

## Prima scansione vera (30/11/2026, ultimi 30 giorni)

288 candidati, 254 messaggi unici, 19 spedizioni (Amazon escluso): 9 consegnate, 4 in uscita (resi e vendite), 3 «da
verificare» (in consegna dal 24/11 senza altre notizie, giacenza BRT scaduta il 28/11, UPS di Apple senza stato chiaro),
**3 proposte**: 2 GLS di Simone (mittente SEKO Logistics, consegna prevista il 30/11 09:25–13:25) e 1 giacenza Poste
di Sofia (Vinted Go, ritiro entro il 09/12). Gli ordini Wallet delle tre passano il controllo dello schema.

## Corrieri

| Corriere (codice Parcel) | Come lo riconosco | Tracking | Stati dalle email | Link ufficiale |
|---|---|---|---|---|
| GLS Italy (`glsit`) | mittente gls-italy.com / gls-rtt.com | sede + numero (es. «ZZ 12345678») | in arrivo, partenza, preadvice, in consegna oggi | link GLS dell'email |
| BRT (`bartol`) | mittente brt.it o inoltro di Vinted «da parte di BRT» | BRTcode | affidamento, da ritirare al Fermopoint | link myBRT dell'email |
| Poste Italiane (`it`) | mittente posteitaliane.it / poste.it | codice spedizione | da ritirare, in consegna, ritardo, consegnata | `poste.it/cerca/…/risultati-spedizioni/<codice>` |
| InPost Italy (`inpostit`) | mittente inpost.it o inoltro Vinted | numero di tracciamento | preso in carico, al Locker/Point (PIN), consegnato | — |
| UPS (`ups`) | mittente ups.com | 1Z… | spedito, domani, oggi, consegnato | `ups.com/track?tracknum=` |
| DHL Express (`dhl`) | mittente dhl.com | 10 cifre | in arrivo con data | link DHL dell'email |
| FedEx, TNT, DPD, Vinted Go | regole di base (nome + formato) | | | |
| **tutti gli altri 300 del catalogo Parcel** | parser generico: nome del corriere (catalogo Parcel letto da `supported_carriers.json`, in cache 24 h in `data/`) + numero vicino a «tracking/spedizione» in email di negozi | | stato dalle parole dell'email | — |

Spedizioni **in uscita** (resi, vendite Vinted, consegne a UPS Access Point/InPost, ritiri a domicilio) sono riconosciute
e non vengono proposte in Wallet. **Amazon** è escluso (mittenti Amazon e consegne «da AMAZON EU»): Wallet lo gestisce già. **Eccezione dal 30/11/2026:** i
pacchi da ritirare a un punto (mittente `pickup-point@amazon.*`). Wallet li mostra «Pronto per il ritiro» ma senza codice.
- «Pacco pronto per il ritiro» porta il codice («Il tuo codice di ritiro è …»), il punto e gli orari, «Ritiro entro il …».
  C'è anche un'immagine del codice a barre: il suo indirizzo `…/barcodes/…_ZX<esadecimale>,…` contiene i caratteri del font
  Code 128 (Start B, dati, controllo, Stop).
- `bridge/code128.py` lo legge senza aprire l'immagine, e lo legge solo se il controllo torna. Sulle 8 email vere è sempre
  uguale al codice di ritiro.
- Il pacco si identifica con numero d'ordine + `shipmentId` del link «Traccia il pacco» (corriere `amzlit`, si mostra il
  numero d'ordine).
- «Ritirato/Ritirati» porta lo stesso link e chiude il pacco.
- Le altre email Amazon restano escluse.

## Parcel per avere eventi veri di tutti i corrieri

Dalla 3.36.0 (2/12/2026) la lettura è in produzione: chiave API in **Configura Wallet › Spedizioni di Parcel**, salvata in
`/app/wallet-orders/parcel.key` (600, mai in chat né in git). `shipments.parcel_once` chiama `GET deliveries`
(`filter_mode=recent`, così vede anche le consegne appena concluse) al massimo ogni 10 minuti, con il budget di 20 all'ora
in `state/parcel-budget.json`; `bridge/sync.merge_parcel` unisce le consegne:
- **abbinamento** (`parcel_match`): tracking normalizzato (solo lettere e cifre, maiuscole) uguale, oppure suffisso
  dell'altro con almeno 8 caratteri (GLS), confrontato con `tracking_norm`, `ref_tracking` e `order_number`;
- **già nota**: eventi aggiunti con fonte `parcel`; lo stato cambia solo se diverso, se non è stato messo a mano, se la
  notizia di Parcel non è più vecchia dell'ultima della posta (−60 s) e se non riporterebbe indietro una consegna conclusa;
- **nuova**: solo se in arrivo (non consegnata, non resa, stato noto), non Amazon e con l'ultimo evento negli ultimi
  21 giorni; va alla persona scelta, con descrizione di Parcel come negozio, consegna prevista da `timestamp_expected(_end)`;
- **date degli eventi** (3.36.1): Parcel le passa come le scrive il corriere («30.11.2026 21.00», «October 28 2026 15:15»,
  «lunedì 30 novembre 12:02» senza anno); un evento di smarrimento o danno porta lo stato a `exception` anche se Parcel
  dice «in transito».

Mappa degli stati Parcel (0–8) presa dalla pagina ufficiale. `add-delivery` (20 al giorno) resta in `bridge/parcel.py` ma
non è usato. Senza chiave tutto funziona come prima, con gli stati delle email.

## Limiti

- Lo stato viene dalle email: se il corriere non manda l'email di consegna, la spedizione resta «in arrivo» finché
  passano 21 giorni senza notizie, poi va fra «da verificare» e non è più proposta.
- Negozi che mettono il tracking solo dietro un link di redirect (es. Mango): non si apre il link, si aspetta l'email del
  corriere (per Mango arriva da GLS, mittente «SEKO Logistics»).
- Le email in arrivo nello stesso minuto in più cartelle iCloud sono un solo messaggio (Message-ID).
