# Architettura

## Decisione del 30/11/2026: tutto dentro iCloud Control

Simone ha deciso che il servizio vive in **iCloud Control** (che «deve fare da tunnel, mai il Mac»). Il resto di questa
pagina descrive la proposta iniziale con un container separato: resta per storia; il flusso valido è questo.

```text
iclouddr-<persona> (invariato)            iCloud Control (:8787, icloud.manieridimambro.it, Access «Famiglia»)
  Maildir in sola lettura          ──►      indice di ricerca (già c'è) ──► scansione spedizioni ogni 15 min (bridge/)
                                            ├─ pagine pubbliche dei corrieri (GLS…) per eventi e luoghi
                                            ├─ shipments.db in /app/state (solo spedizioni da consegnare)
                                            ├─ scheda «Spedizioni» (login, ruoli e persone di iCloud Control)
                                            ├─ email con .order allegato nella casella iCloud della persona
                                            └─ /v1/* web service Wallet (fuori dal login, Access Bypass solo su /v1)
                                                     ▲ registrazione / download          │ push APNs (certificato Order Type ID)
                                                     └──────────── Wallet su iPhone ◄────┘
```

Certificato e chiave in `/mnt/user/appdata/icloud-control/wallet-orders/` (600, mai nell'immagine), copia nel kit
RestoreMac. Il codice di `bridge/` e `wallet_orders/` resta in questo repository e viene copiato in iCloud Control a ogni
versione (script di sincronizzazione, una sola fonte).

# Proposta iniziale (fase 1, superata)

```text
iclouddr-<persona> (esistente)                         iCloud Control (esistente, :8787, dietro Access «Famiglia»)
  mbsync sola lettura ogni 15 min                         nuova scheda «Spedizioni» (contatori, filtri, timeline,
  → /mnt/user/documents/<P>/<Account>/Posta (Maildir)       aggiunta manuale, archivio, «Aggiungi a Wallet»)
          │ mount in SOLA LETTURA                                   │ API interna (LAN, token condiviso)
          ▼                                                         ▼
wallet-bridge (NUOVO container, da approvare) ── SQLite WAL /mnt/user/appdata/wallet-bridge/data
  ingestion Maildir (checkpoint per file) → parser deterministici GLS/BRT (poi DHL, UPS, Poste/SDA, InPost…)
  → deduplica (persona, corriere, tracking normalizzato) → shipments + tracking_events
  → adattatori corriere (link ufficiale; API solo se autorizzate) → stato normalizzato
  → servizio Wallet Orders: pacchetti .order firmati, registrazioni, push APNs
          │ solo /v1/* pubblico
          ▼
wallet.example.it (NUOVA rotta del tunnel, app Access con Bypass solo su /v1/*)  ◄── Wallet su iPhone
```

## Scelte e motivi

- **Container separato invece di un modulo dentro iCloud Control.** Gli endpoint Wallet devono essere raggiungibili da
  Internet senza Access (il dispositivo li chiama da solo). iCloud Control monta `docker.sock` e tutto `appdata` e
  `documents` in scrittura: esporre anche solo un percorso dello stesso processo allargherebbe molto la superficie.
  Il bridge non ha `docker.sock`, monta la posta in sola lettura, gira come utente non root (99:100) con limiti di
  memoria e CPU.
- **Nessuna nuova connessione IMAP** per gli account iCloud: si leggono le Maildir che iclouddr già scarica. Nessuna
  nuova credenziale da conservare. Gmail/Outlook seguiranno la stessa via quando la posta di quegli account sarà
  attivata in iclouddr (scelta di Simone: oggi Gmail di Simone ha `mail=false`, Outlook richiede OAuth).
- **iclouddr resta invariato** salvo, eventualmente, un file di stato in più: nessuna migrazione dei suoi dati.
- **iCloud Control** riceve solo una scheda e una piccola API client verso il bridge; i permessi restano i suoi (admin
  vede tutti, utente solo la propria persona). Il bridge applica lo stesso isolamento sul token di servizio + persona.
- **Python, solo libreria standard + openssl/curl** come iCloud Control e iclouddr; SQLite in WAL; WSGI servito da
  un server semplice nel PoC (da valutare waitress/gunicorn: software nuovo, solo con ok).

## Dati (modello minimo della specifica §8)

`users` (persone, da iCloud Control), `mail_accounts` (riferimenti alle Maildir, nessuna password), `mail_checkpoints`
(file già letti: percorso + mtime + dimensione, come l'indice di iCloud Control), `shipments`, `tracking_events`
(fonte: email/corriere/parcel/manuale/test, timestamp con fuso, id dell'evento), `wallet_orders`,
`wallet_registrations`, `job_runs`. Nel PoC esistono già shipments, wallet_orders, wallet_registrations, wallet_logs.

## Sicurezza

Email = input non attendibile (nessuna istruzione eseguita, nessun link aperto se non verso domini ufficiali dei
corrieri in lista, con controllo anti-SSRF su indirizzi privati e redirect); chiavi e certificati in
`/mnt/user/appdata/wallet-bridge/secrets` montato in sola lettura, 600, mai nell'immagine; log senza contenuti di
email, token o identificativi del dispositivo; token casuali per ordine; scadenza dei certificati in dashboard e
avviso Telegram con prefisso dedicato.
