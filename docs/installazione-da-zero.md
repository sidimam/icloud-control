# Installazione da zero di iCloud Control + iclouddr (3.33.0 / 0.2.14)

Richiesta (30/11/2026): chiunque deve poter installare iCloud Control e iclouddr con le proprie credenziali, i propri
certificati, il proprio tunnel e le proprie cartelle, con un primo avvio guidato che sceglie le destinazioni su Unraid e le
passa ai container iclouddr.

## Come si installa

1. Unraid → Docker → Add Container → template `unraid/my-icloud-control.xml` (o il suo indirizzo raw). Valori proposti:
   `/app` = `/mnt/user/appdata/icloud-control`, `/mnt/user` = `/mnt/user` (le share, con lo stesso percorso nel
   container), socket Docker, `/templates` = cartella dei template utente di Unraid, porta 8787. Nessuna variabile
   obbligatoria.
2. Log del container → riga `PROCEDURA GUIDATA: … codice di installazione: xxxx-xxxx-xxxx`.
3. `http://<Unraid>:8787` → la procedura guidata:

| Passo | Cosa chiede | Dove finisce |
|---|---|---|
| Benvenuto | il codice di installazione dal log | sessione (il codice sta in `state/setup_code`, 600, cancellato dopo il passo 2) |
| Amministratore | password (≥ 8) e lingua del profilo `GUI_USER` (predefinito `admin`) | `state/profiles.json` |
| Luogo | città (geocodifica Open-Meteo, posizione arrotondata a 0,01°) e calendario delle festività di Apple per paese, o un .ics | `state/settings.json` → `site` |
| Telegram (facoltativo) | token di @BotFather (verificato con `getMe`), poi le chat trovate con `getUpdates`: chat privata (ammessa e usata per il recupero dell'accesso) e gruppo facoltativo; dove vanno gli avvisi | `state/telegram.json` (600; `bot.sh` lo rilegge a ogni giro), `settings.json` → `notify.chat`, profilo admin → `telegram` |
| Cartelle | documenti, foto e appdata dei container iclouddr, fra le cartelle che iCloud Control vede (creazione facoltativa, proprietario 99:100) | `config.json` → `destinations` |
| Persona | nome, Apple ID, foto sì/no; avanzate: nome breve, nome Telegram, cartelle da saltare, cartelle diverse, chat; profilo utente facoltativo | container `iclouddr-<nome>`, template in `/templates`, `config.yaml` da `iclouddr_config.py`, `config.json` → `users` |
| Accesso Apple | password dell'Apple ID e codice a 6 cifre | la password va nel portachiavi del container via stdin (`keyring`, servizio `icloudpy://icloud-password`), poi lo stesso `icloud --username` della riautenticazione legge il codice dalla FIFO |
| Posta e calendari | account iCloud/Gmail/Outlook/IMAP con password per app (lo stesso modulo della scheda della persona) | `/config/pim-accounts.json` del container (600) |
| Indirizzo pubblico | spiegazione di Cloudflare Tunnel + Access, VPN o reverse proxy; indirizzo https facoltativo; collegamento alla procedura Wallet (`/shipments/setup`, non modificata) | `settings.json` → `site.public_url` |
| App iPhone (facoltativo) | collegamento dell'app «iCloud Control» per iPhone (passo aggiunto con l'app iPhone nella stessa 3.33.0) | vedi `gui/devices.py` |
| Riepilogo | controllo di ogni punto, «Finisci» o «Aggiungi un'altra persona» | `settings.json` → `setup.done` |

La procedura compare **solo** su un'installazione nuova e non configurata: nessun profilo con password, nessun utente in
`config.json`, procedura mai conclusa. Un aggiornamento di un'installazione esistente non la mostra mai. Mentre è attiva
il menu delle schede è nascosto e ogni pagina riporta al passo corrente, tranne quelle che i passi usano (profilo,
aggiunta degli account, procedura Wallet). Dopo la fine le pagine Cartelle, Telegram, Luogo, Indirizzo pubblico e
Riepilogo restano in «Il mio profilo» → Amministrazione → Installazione, e «Primo accesso Apple» nella scheda di ogni
persona.

## Cosa era legato alla casa e cosa è diventato

| Prima (fino alla 3.32) | Dove | Ora |
|---|---|---|
| Profili creati al primo avvio: `sdimambro,dmanieri,sofdimambro,mdimambro` | `accounts.py` `GUI_PROFILES` | nessuno; l'admin nasce nella procedura, gli altri profili dall'Amministrazione o dal passo Persona |
| `config.example.json` con sei utenti di famiglia, alias e `tz: Europe/Rome` | `gui/config.example.json` | utenti e alias vuoti, niente fuso orario |
| Percorsi host fissi `/mnt/user/appdata`, `/mnt/user/documents`, `/mnt/user/media/photos` per tradurre host ↔ container | `app.py` (`host_to_local`, `_local_to_host`, `conf_path`, cestini, file manager) | mount letti da `docker inspect` del container stesso (`self_mounts`); destinazioni da `config.json` → `destinations`, altrimenti le sorgenti dei mount `/documents`, `/photos`, `/appdata` |
| Persone nuove sempre in `/mnt/user/documents/<Persona>/…` e `/mnt/user/media/photos/<Persona>/…` | `new_drive` | `person_paths()` sulle destinazioni scelte; stessa struttura `<Persona>/iCloud/…` |
| Controllo «la destinazione deve stare sotto /mnt/user/documents» | `new_drive` | basta che sia dentro un mount dei dati di iCloud Control (`reachable`) |
| Primo accesso Apple solo dal terminale | messaggio dopo la creazione | dal browser (procedura e scheda della persona) o `docker exec -it … accesso-apple` (iclouddr 0.2.14) |
| `config.yaml`: `Documents/Claude` e `Home` saltate per tutti tranne una persona | `iclouddr_config.py` / `make_config.py` | nessuna cartella saltata di serie; `--ignore`, `--shared-library`, `--shared-dest` |
| Meteo di Roma (41.85, 12.49) e `timezone=Europe/Rome` | `app.py` `WEATHER` | `settings.json` → `site` (procedura) o `WEATHER_*`; senza posizione niente meteo; fuso da `TZ` |
| Festività `it_it` | `HOLIDAYS_URL` | `settings.json` → `site.holidays` o `HOLIDAYS_URL`; vuoto = nessuna |
| Immich su `http://192.168.0.100:2283`, mappa `/external=/mnt/user/media/photos` | `IMMICH_URL`, `IMMICH_PATH_MAP` | vuoto (si imposta in Amministrazione); mappa predefinita `/external` → cartella delle foto |
| `TZ=Europe/Rome` predefinito | `Dockerfile`, template, `app.py` | `UTC` se manca (Unraid passa il suo `TZ` a ogni container) |
| Token e chat Telegram obbligatori nel template | `my-icloud-control.xml`, `bot.sh` | facoltativi; dalla procedura in `state/telegram.json`; senza token il bot aspetta |
| Template con i mount di casa e i nomi dei profili nella descrizione | `unraid/my-icloud-control.xml` | template vuoto con mount unico `/mnt/user`, nessun segreto, nessun nome |
| Script 2FA con `/mnt/user/appdata/icloud-dispatcher/config.json` e `TELEGRAM_CHAT_ID_FAMIGLIA` | `unraid/icloud_2fa_autostart.sh` | `ICLOUD_CONTROL_CONFIG`, `TELEGRAM_ENV`, `ICLOUD_2FA_CHAT` (con ripiego sul vecchio nome) |
| «avvisa Simone» nel codice di recupero, nomi negli esempi e nei commenti | `app.py`, template, `i18n_en.py`, `search_index.py` | «avvisa l'amministratore», esempi con «Luca» |
| Cartella della posta per le Spedizioni fissa `/documents` | `shipments.py` `SHIP_ROOT` | `app.py` imposta `SH.ROOT` sulla cartella dei documenti scelta (shipments.py non toccato) |

Restano legati alla casa, ma nei file della sessione Spedizioni (da rendere configurabili lì): `ZoneInfo("Europe/Rome")` in
`gui/bridge/parsers.py` e `gui/bridge/adapters.py`.

Non cambia nulla per l'installazione di casa: ha già profili e utenti (niente procedura), i mount `/appdata`, `/photos`,
`/documents` si traducono come prima, meteo e festività stanno in `settings.json` → `site` dal 30/11/2026.

## Prove (30/11/2026)

- Sul Mac, container locale con appdata vuoto e `/mnt/user` finto: tutti i passi in italiano e in inglese, rifiuti (codice
  sbagliato, password corta, token non valido, cartelle fuori dai mount o mancanti senza «crea»), creazione persona con
  nome accentato («Lúca Test» → `iclouddr-lucatest`), template e `config.yaml`, profilo utente, account collegato con
  ritorno alla procedura, fine; dopo la fine niente rimando, utente normale con 403 sulle pagine della procedura,
  anonimo al login; installazione esistente senza chiave `setup` → nessuna procedura.
- Su Unraid, container di prova `icloud-control-test` (porta 8788, appdata vuoto, mount `/mnt/user`, template scritti in
  una cartella di prova) con l'immagine costruita dal clone e iclouddr 0.2.14 di prova; cartelle dentro l'appdata di
  prova: procedura completa, container `iclouddr-provawizard` con i mount scelti, primo accesso Apple con Apple ID finto
  (password nel portachiavi, rifiuto di Apple mostrato, processo appeso chiuso), seconda persona con le cartelle
  intermedie di 99:100. Tutto tolto a fine prova; produzione non toccata.
- Non provati: un accesso Apple riuscito (serve un Apple ID vero) e la ricerca delle chat con un bot Telegram vero.
