# API dell'app iPhone «iCloud Control» (bridge) — v1

Contratto fra l'app iPhone (repo `icloud-control-ios`) e iCloud Control (`gui/devices.py`). Nasce dalla valutazione
[`apple-kits-valutazione.md`](apple-kits-valutazione.md): stato e 2FA, scheda «Casa» (fotografia di Apple Casa), controllo di
completezza di Foto, Contatti, Calendari e Promemoria contro la copia del NAS, ripristino selettivo dal telefono, notifiche.

## Indirizzi e autenticazione

- Base: `<server>/api/bridge/v1`, dove `<server>` è l'indirizzo di iCloud Control (in casa `http://<ip-nas>:8787`, da fuori l'indirizzo
  pubblico). Questo percorso è servito da un'app Flask separata montata prima della GUI: **niente login della GUI né procedura
  guidata**; si autentica solo con il token del dispositivo. `/v1/*` (senza `/api/bridge`) è di Wallet: mai usarlo qui.
- Ogni richiesta tranne `POST /enroll`: `Authorization: Bearer <token>`. Il token (43 caratteri base64url) lo dà `/enroll`; sul
  server c'è solo il suo SHA-256. Revoca dalla pagina «Dispositivi» di iCloud Control o con `DELETE /device`.
- Dietro Cloudflare Access l'app aggiunge, se configurati, `CF-Access-Client-Id` e `CF-Access-Client-Secret` (service token).
- JSON UTF-8. Corpo grande (inventari, fotografie di Casa): l'app può comprimerlo con `NSData.compressed(using: .zlib)` (DEFLATE
  grezzo, RFC 1951) e mandare `X-Body-Encoding: deflate-raw`. Limite 64 MB dopo la decompressione.
- Errori: stato HTTP 4xx/5xx con `{"error": "<testo italiano>", "code": "<codice>"}`. Codici: `unauthorized` (401, token mancante o
  revocato: l'app torna al collegamento), `bad_code` (401), `forbidden` (403), `not_found` (404), `bad_request` (400),
  `too_large` (413), `busy` (409).
- Tempi in secondi Unix (UTC, numeri anche decimali).

## Collegamento del telefono

Da «Dispositivi» (o dal passo «App iPhone» della procedura guidata) iCloud Control mostra un QR e un codice `ABCD-EFGH` valido
15 minuti, legato al profilo. Il QR contiene:

```
icloudcontrol://enroll?server=<indirizzo codificato>&code=ABCD-EFGH[&lan=<indirizzo in casa codificato>]
```

`POST /enroll`
```json
{"code": "ABCD-EFGH", "name": "iPhone di Simone", "model": "iPhone18,2", "system": "iOS 27.2", "app_version": "1.0 (1)"}
```
→ `200 {"token": "...", "device_id": "d_8f3a...", "profile": "sdimambro", "admin": true}`; codice sbagliato o scaduto → `401 bad_code`.
Il codice vale una volta sola; 10 tentativi sbagliati in 10 minuti per IP → `429`.

## Profilo e stato

`GET /me` → `{"profile", "admin", "device_id", "person": "<nome utente iCloud del profilo o null>", "persons": [{"name", "label"}]}, "accounts": {"events": ["iCloud"], "contacts": ["Gmail", "iCloud"], "reminders": ["iCloud"]}}`
(`accounts` = account che iclouddr copia per la persona: l'app manda solo calendari e liste di questi account, per nome della
sorgente; i calendari di lavoro restano sul telefono.)
(`persons` = quelle che il profilo può vedere: tutte per un amministratore, altrimenti solo la propria).

`GET /status` →
```json
{"time": 1764500000.0,
 "clock": {"offset_ms": 0.4, "server": "time.apple.com", "checked": 1764499900.0, "ok": true},
 "persons": [{"name": "simone", "label": "Simone", "container": "iclouddr-sdimambro", "kind": "iclouddrive",
              "exists": true, "running": true, "days": 57, "auth_running": false, "stalled": false,
              "activity": "3 min fa",
              "cycles": [{"kind": "Drive", "running_min": null, "last_end": "18 min fa"}],
              "pim": {"ok": true, "when": "2 h fa", "error": null},
              "errors": ["Gmail · posta: ..."]}]}
```
`days` = giorni alla scadenza della sessione Apple (null se non si sa). `clock` = scarto dell'orologio del NAS da `time.apple.com`.

## Azioni (anche da Siri e Comandi Rapidi)

Ammesse sulle persone di `persons`.

- `POST /persons/<name>/auth` → avvia il rinnovo della sessione Apple. Risposta dopo 3–30 s: `{"ok": true, "message": "..."}`.
  Se la sessione è ancora valida Apple non manda alcun codice e `message` dice «ancora valido fino al …» (3.35.3); un secondo
  `auth` entro 2 minuti forza un accesso nuovo in `/config/session_new` e Apple manda il codice (3.35.4); la sessione attuale
  resta in uso fino al codice accettato. `ok: false` = accesso rifiutato (`message` dice perché).
- `POST /persons/<name>/password` `{"password": "…"}` → la persona ha cambiato la password dell'Apple ID (3.35.5). La password
  va nel portachiavi del container via stdin e non viene registrata; segue un accesso forzato. Risposta dopo 3–30 s:
  `{"ok": bool, "state": "code" | "valid" | "error" | "running", "message": "..."}` (`code` = password accettata, Apple manda
  il codice: poi `code`; `valid` = aggiornata senza codice; `error` = rifiutata, resta quella di prima, anche «Troppi
  tentativi» dopo 5 in 10 minuti; `running` = Apple non ha ancora risposto). Solo per persone iclouddr.
- `POST /persons/<name>/code` `{"code": "123456"}` → consegna il codice. Risposta dopo al massimo ~25 s:
  `{"ok": true, "state": "renewed" | "delivered" | "pending" | "no_auth" | "bad_code", "message": "..."}`
  (`renewed` = sessione rinnovata e container riavviato; `no_auth` = prima serve `auth`).
- `POST /persons/<name>/sync` `{"restart": false}` → note, promemoria, posta, calendari e contatti ripartono subito; con
  `restart: true` anche Drive e Foto (riavvio del container). `{"ok": true, "message": "..."}`
- `POST /persons/<name>/drive-pausa` `{"key": "icloud" | "<id account>", "on": true | false}` (3.63.0, iclouddr ≥ 0.4.8) →
  mette in pausa o riprende iCloud Drive (`icloud`) o il Drive di un account (Google Drive, OneDrive). Le chiavi ammesse sono
  quelle di `pause.key` nelle righe di `status.groups[].services[]` (`pause: {"key", "paused", "since"}`, solo sulle righe dei
  drive che si possono fermare). `{"ok": bool, "message": "..."}`; 400 se il drive non c'è o iclouddr è più vecchio.
  In `/status` ogni persona ha anche `problem` (3.63.0): `null` se tutto va, altrimenti `{"level": "bad" | "warn", "text":
  il problema più grave, "all": [tutti], "count": n}`, lo stesso pallino della colonna «Vista» della GUI (errori sempre,
  avvisi finché non se ne prende visione). Il livello `pause` delle campanelle è grigio, meno grave di `wait`.

## Notifiche

`POST /push` `{"token": "<hex APNs>", "environment": "sandbox" | "production"}` → `{"ok": true}`.
Il server manda (topic = bundle id dell'app):
- avvisi: `{"aps": {"alert": {"title", "body"}, "sound": "default"}, "kind": "2fa" | "error" | "info", "person": "<nome>"}`;
- aggiornamento silenzioso: `{"aps": {"content-available": 1}, "kind": "refresh"}` (`apns-push-type: background`, priorità 5):
  l'app rilegge `/status` e aggiorna il widget. iOS può non consegnarlo.

## Fotografia di Apple Casa

`POST /casa/snapshot` →  `{"ok": true, "id": "20261130T101500-d_8f3a", "changed": true}` (`changed: false` se uguale all'ultima).
```json
{"schema": 1, "taken": 1764500000.0,
 "homes": [{"id": "<uuid>", "name": "Casa", "primary": true,
   "rooms": [{"id": "<uuid>", "name": "Salone"}],
   "zones": [{"id": "<uuid>", "name": "Zona notte", "rooms": ["<uuid stanza>"]}],
   "accessories": [{"id": "<uuid>", "name": "Presa Salone Lucine", "room": "<uuid stanza>", "category": "Presa",
                    "manufacturer": "Home Assistant", "model": "Switch", "firmware": "2026.11.3", "serial": "switch.0x54ef…",
                    "reachable": true, "bridged": true, "bridge": "<uuid accessorio bridge o null>",
                    "services": [{"name": "Presa", "type": "<uuid HAP>", "type_name": "Outlet", "primary": true,
                                  "characteristics": [{"type": "<uuid>", "name": "Power State", "value": true}]}]}],
   "scenes": [{"id": "<uuid>", "name": "Buonanotte", "type": "HMActionSetTypeSleep",
               "actions": [{"accessory": "<uuid>", "service": "Presa", "characteristic": "Power State", "target": false}]}],
   "automations": [{"id": "<uuid>", "name": "Luci al tramonto", "enabled": true, "kind": "event" | "timer",
                    "fire_date": null, "recurrence": "ogni giorno",
                    "events": [{"type": "characteristic" | "calendar" | "significant_time" | "location" | "presence" | "duration" | "other",
                                "accessory": "<uuid o null>", "characteristic": "Contact Sensor State", "value": 1, "text": "<descrizione>"}],
                    "end_events": [], "conditions": "<predicato come testo o null>", "execute_once": false,
                    "scenes": ["<uuid scena>"],
                    "actions": [{"accessory": "<uuid>", "service": "Faretti", "characteristic": "Power State", "target": true}]}]}]}
```
iCloud Control conserva le fotografie in `/app/state/bridge/casa/` (gzip), una ogni volta che qualcosa cambia, al massimo 400.
`scenes` = scene della casa che l'automazione esegue; `actions` (app ≥ 1.0.0 (4)) = azioni proprie dell'automazione (insieme
«trigger owned» delle automazioni fatte in Casa, che non è fra le scene). Un'azione che non è una scrittura di caratteristica
arriva con `characteristic` = `Comando rapido` o `Altra azione`. La pagina «Casa» traduce valori ed eventi in parole
(«spegne», «apre», «pressione singola su …», «al tramonto + 45 min») e raggruppa le automazioni per tipo.

## Controllo di completezza

`POST /inventory/<kind>`, `kind` = `photos` | `contacts` | `events` | `reminders`. Vale sempre e solo per la **persona del profilo**
(anche per un amministratore). Corpo `{"schema": 1, "taken": <ts>, "complete": true, "items": [...]}` → `{"ok": true, "received": n}`.

| kind | elementi |
|---|---|
| photos | `{"id": "<localIdentifier>", "name": "IMG_1234.HEIC", "created": <ts>, "type": "image"\|"video"\|"audio", "subtypes": ["live", "screenshot", "hdr", "panorama", "depth", "burst"], "w": 4032, "h": 3024, "favorite": false, "hidden": false, "edited": false, "resources": ["photo", "pairedVideo", "fullSizePhoto", "adjustmentData"], "shared_library": false}` |
| contacts | `{"id", "container", "container_type": "local"\|"cardDAV"\|"unassigned", "name", "org", "emails": [], "phones": []}` (gli account Exchange non si mandano) |
| events | `{"id", "uid": "<calendarItemExternalIdentifier>", "calendar", "source", "source_type": "caldav"\|"local"\|"subscribed"\|"birthdays", "title", "start", "end", "all_day"}` — finestra da 2 anni fa a 1 anno avanti |
| reminders | `{"id", "uid", "list", "title", "completed", "due": <ts o null>}` |

`GET /compare/<kind>` →
```json
{"kind": "contacts", "taken": 1764500000.0, "device_count": 412, "nas_count": 420,
 "missing_on_nas":    [{"id": "<id del telefono>", "title": "…", "detail": "…", "date": null}],
 "missing_on_device": [{"ref": "c_1f2e…", "title": "…", "detail": "…", "date": null, "restorable": true}],
 "note": "<come è stato fatto il confronto>"}
```
Al più 500 voci per elenco (`"truncated": true` se sono di più). Le foto non si ripristinano dal telefono (`restorable: false`).

Eventi: il telefono manda una voce per evento (la prima occorrenza di un ricorrente) e niente compleanni né calendari a cui si è
iscritti. Il server confronta per UID solo gli account e i calendari che esistono anche sul NAS; il resto finisce in
`"skipped": [{"what": "account non copiato sul NAS: Lavoro (Exchange)", "count": 1815}]`; `counts.occurrences` = voci ricevute.

## Ripristino selettivo

Il telefono scrive, il server non scrive mai verso Apple. Per ogni `ref` scelto dalla persona:
- `GET /restore/contact?ref=…` → `{"vcard": "BEGIN:VCARD…END:VCARD", "account": "iCloud"}`
- `GET /restore/event?ref=…` → `{"title", "start", "end", "all_day", "tz", "location", "notes", "url", "calendar", "rrule"}`
- `GET /restore/reminder?ref=…` → `{"title", "notes", "list", "due", "priority", "flagged", "completed"}`

L'app mostra l'anteprima, chiede conferma, salva (contatto nel contenitore predefinito o in quello con lo stesso nome
dell'account, evento nel calendario con lo stesso nome o in quello predefinito) e poi riferisce:
`POST /restore/done` `{"kind": "contact", "ok": ["c_1f2e…"], "failed": [{"ref": "…", "error": "…"}]}` → `{"ok": true}` (registro).

## Confronto con iCloud, «Allinea a iCloud», cestino (3.43.0)

Le stesse funzioni della scheda web `/allinea` (motore `gui/allinea.py`, 3.42.0), con le stesse regole: un profilo vede e
muove solo la propria persona, un amministratore tutte. Qui le persone sono le **etichette** di config.json (`"Simone"`), come
nella pagina web, non i nomi di `/me`. Ambiti (`ambito`): `drive`, `foto`, `posta`, `note`, `promemoria`, `calendario`,
`contatti`. Il ripristino scrive solo su Unraid, mai nel cloud. Chiavi e valori in italiano, come l'API della pagina.

- `GET /allinea/confronto[?fresh=1]` → riepilogo (rifatto in background al più ogni 10 minuti; `fresh=1` lo rifà subito):
  ```json
  {"persone": [{"persona": "Simone", "totale": {"solo_cloud": 7, "solo_nas": 12, "entrambi": 221418, "diversi": 0, "pronti": 3},
     "ambiti": [{"key": "drive", "label": "iCloud Drive", "color": "blue", "icon": "folder",
                 "solo_cloud": 7, "solo_nas": 12, "entrambi": 30000, "diversi": 0, "pronti": 3,
                 "completo": true, "motivo": "", "quando": 1764900000.0, "errori": [],
                 "sotto": [{"key": "Documenti", "solo_cloud": 0, "solo_nas": 5, "entrambi": 900, "diversi": 0, "pronti": 2}]}]}],
   "totale": {"solo_cloud": 7, "…": 0}, "quando": 1764900000.0,
   "impostazioni": {"retention_days": 30, "soglia_n": 20, "soglia_pct": 2}, "admin": true}
  ```
  `completo: false` = l'elenco del cloud non è affidabile (`motivo` dice perché): niente diventa «pronto». Dalla 3.64 ogni
  ambito ha anche `condivise: [{"cartella": "Passwords", "sottocartelle": ["Daniela", …], "info": "…"}]`: le cartelle
  condivise che Apple non lascia elencare a chi non è il proprietario (errori 400), tolte da `errori`; l'app mostra una riga
  «Cartella condivisa Passwords» con `info` dietro la (i). `pronti` = elementi
  che il cloud ha cancellato e che «Allinea» può spostare nel cestino. `color` = colore di sistema Apple del badge.
- `GET /allinea/elementi?persona=Simone&ambito=drive&quali=solo_nas|solo_cloud|diversi|pronti[&sotto=<key>][&da=0]` → al più 200
  per volta: `{"elementi": [{"path", "size", "pronto", "giri", "titolo", "da", "cartella", "motivo", "cloud_size", "persona",
  "ambito", "label"}], "totale": n, "per_persona": {"Simone": n}}` (i campi presenti dipendono dall'ambito). Dalla 3.64
  `persona` e `ambito` sono facoltativi: senza, la categoria su tutte le persone visibili e tutti gli ambiti (dal confronto
  già fatto), ordinata per persona e ambito; `pronti` = solo su Unraid e pronti; ogni elemento solo su Unraid non pronto ha
  `motivo` (perché non è ancora pronto).
- `GET /allinea/file?persona=Simone&ambito=foto&path=<path>` oppure `GET /allinea/file?cestino=<id>` (3.55.0) → il file per
  l'anteprima (Quick Look nell'app, build 15): solo un elemento che il Confronto mostra a quella persona (`solo_nas` o
  `diversi`) o che sta nel suo cestino; niente collegamenti simbolici, al più 200 MB (`413 too_large`), `Cache-Control:
  no-store`, nome in `Content-Disposition`. Ambito `posta`: testo semplice (`messaggio.txt`) con intestazioni, testo e nomi
  degli allegati, senza HTML. File non mostrato o sparito → `404 not_found`; persona di un altro profilo → 403. Ogni
  anteprima va nel registro del bridge (`allinea-anteprima`).
- `POST /allinea/prova` `{"persona"?, "ambito"?, "sotto"?, "elementi"?: ["<path>", …]}` → prova a secco, non sposta niente:
  `{"id": "<12 hex>", "n", "oltre": bool, "retention_days", "groups": [{"persona", "ambito", "label", "n", "totale", "soglia",
  "oltre", "in_attesa", "size", "esempi": ["…"]}]}`. Senza `persona` un amministratore prova tutte le persone, gli altri la propria.
  Il piano vale 30 minuti ed è legato al profilo che l'ha fatto. Dalla 3.64 `"anche_non_pronti": true` (solo insieme a
  `elementi`) mette nel piano anche gli elementi solo su Unraid non ancora pronti scelti uno per uno («Rimuovi comunque da
  Unraid»); ogni gruppo ha `non_pronti`.
- `POST /allinea/esegui` `{"id": "…", "forza": false}` → `{"ok": true, "spostati", "saltati", "errori": [], "giorni"}`; oltre la
  soglia anti-strage (max(`soglia_n`, `soglia_pct` % dell'ambito)) e senza `forza`: `{"ok": false, "bloccato": true, "gruppi": [...]}`
  e avviso su Telegram ed email. Piano scaduto, di un altro profilo o mancante → `400` con il motivo in `error`.
- `GET /allinea/cestino[?persona=…][&ambito=…]` → `{"elementi": [{"id", "job", "person", "scope", "sub", "title", "orig", "size",
  "moved", "expires", "state"}], "totale", "giorni"}` (al più 2000).
- `POST /allinea/ripristina` `{"ids": [1, 2]}` oppure `{"persona"?, "ambito"?}` (tutto il cestino visibile) →
  `{"ok": true, "ripristinati", "errori": []}`. File, foto e posta tornano al posto d'origine; note, promemoria, eventi e contatti
  in `Ripristinati/` accanto alla copia di iCloud.
- `POST /allinea/elimina` `{"ids": [1, 2]}` → `{"ok": true, "eliminati"}`: per sempre, subito.
- `GET /allinea/registro` → `{"elementi": [{"id", "when", "who", "kind": "allinea" | "bloccato" | "ripristina" | "elimina" |
  "scadenza", "person", "scope", "n", "detail"}]}` (ultimi 100; chi non è amministratore vede i propri e quelli sulla propria persona).
- `GET /allinea/impostazioni` → `{"ok", "admin", "retention_days", "soglia_n", "soglia_pct"}`; `POST` (solo amministratori)
  `{"retention_days": 1…180, "soglia_n", "soglia_pct"}` → stessa risposta.

Ogni azione va nel registro del bridge (`audit.log`) e in quello del Confronto.

## Viaggi e Cloudflare (3.60.0)

Solo amministratori (altrimenti 403). Il token di Cloudflare non esce mai e non si imposta da qui (solo dalla GUI).

- `GET /viaggi` → `{"ok": true, "synced", "level", "text", "home", "home_name", "margin", "extra", "until", "token",
  "token_source", "zone", "countries", "rules": [{"id", "description", "countries", "enabled", "action"}], "other", "last_ts",
  "error", "trips": [{"id", "start", "end", "countries", "note", "state": "active" | "future" | "past", "open_from",
  "open_until", "names"}]}`. `countries` = paesi che Cloudflare ammette ora (letti dalle regole), `extra` = paesi dei viaggi
  in corso, `level`/`text` come le campanelle.
- `POST /viaggi` `{"start": "AAAA-MM-GG", "end": "AAAA-MM-GG", "countries": ["MY", "CN"], "note": "…"}` → la stessa risposta
  più `trip` e `message`; dati non validi → 400 `{"ok": false, "message"}`.
- `DELETE /viaggi/<id>` → la stessa risposta più `message`; 404 se non c'è.
- `POST /viaggi/allinea` → allinea subito e risponde come `GET`, più `message`.
- `POST /viaggi/richiudi` `{"on": true}` (3.61.0) → «Richiudi subito»: le regole tornano a solo IT anche con un viaggio
  in corso, i viaggi restano; `{"on": false}` → li riapre. Allinea subito e risponde come `GET` (con `paused`, `paused_ts`,
  `trip_countries` = paesi dei viaggi in corso anche se chiusi) più `message`.

Ogni modifica va nel registro del bridge (`audit.log`: `viaggio`, `viaggio_rimosso`, `viaggi_richiusi`, `viaggi_riaperti`).

## Dispositivo

`DELETE /device` → `{"ok": true}`: il token smette di valere subito.
