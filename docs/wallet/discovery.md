# Discovery: stato iniziale (30/11/2026)

Tutto letto in **sola lettura**: nessun container, template, file o rotta Cloudflare modificati. I comandi usati sono
`docker ps/inspect`, `ls`, letture dei repository locali e GET dell'API App Store Connect.

## 1. I due progetti da integrare

La specifica cita «iclouddr» e «icloud home page». Sul Mac e sul NAS esistono esattamente questi progetti collegati
(nessuna altra variante del nome: cercati `icloud*`, `*home*`, `homepage`):

| Nome nella specifica | Progetto reale | Repository | Immagine / container | Funzione |
|---|---|---|---|---|
| iclouddr | **iclouddr** 0.2.13 | `~/Claude/iclouddr/git/iclouddr` → github.com/sidimam/iclouddr | `ghcr.io/sidimam/iclouddr:0.2.13`, un container per persona: `iclouddr-sdimambro`, `-dmanieri`, `-sofdimambro`, `-mdimambro` | mandarons/icloud-drive (Drive e Foto) + modulo PIM: note, promemoria, **posta**, calendari, contatti in sola lettura |
| icloud home page | **iCloud Control** 3.31.0 | `~/Claude/icloud-control/git/icloud-control` → github.com/sidimam/icloud-control | `ghcr.io/sidimam/icloud-control:latest`, container `icloud-control`, porta 8787 | GUI Flask (pagina iniziale «Riepilogo», schede Files/Posta/Calendario/Contatti/Promemoria/Note/Foto/Cerca), bot Telegram, rinnovo 2FA, autoheal |

Il container `homepage` (gethomepage, :3000) è un'altra cosa: il cruscotto dei servizi di casa. Non è il progetto
indicato dalla specifica (non ha utenti, posta né sezioni per persona).

## 2. iclouddr: posta già scaricata (punto di riuso principale)

- Modulo `pim/accounts_sync.py`: per ogni account in `/config/pim-accounts.json` (file 600 scritto da iCloud Control,
  con password per app) gira **mbsync in sola lettura** (`Sync Pull`, `Remove None`, `Expunge None`) verso una Maildir.
- Cadenza: `PIM_MAIL_INTERVAL`, predefinita **900 s** (15 minuti); non impostata nei template, quindi 15 minuti.
- Stato dell'ultimo giro per account in `/config/pim-status.json` (lo legge iCloud Control).
- Percorsi sul NAS (verificati):

| Persona | Container | Account con posta | Maildir sul NAS | Messaggi nell'indice di iCloud Control |
|---|---|---|---|---|
| Simone | iclouddr-sdimambro | `icloud-simone` (iCloud); `gmail-simone` presente ma con **mail=false** | `/mnt/user/documents/Simone/iCloud/Posta` (19 cartelle, 18 GB) | 68.869 |
| Daniela | iclouddr-dmanieri | `icloud-daniela` | `/mnt/user/documents/Daniela/iCloud/Posta` | 3.171 |
| Maria | iclouddr-mdimambro | `icloud-maria` | `/mnt/user/documents/Maria/iCloud/Posta` | 264 |
| Sofia | iclouddr-sofdimambro | `icloud-sofia` | `/mnt/user/documents/Sofia/iCloud/Posta` | 2.699 |

- Gmail di Simone: l'account esiste per calendari/contatti, la posta non è copiata. Outlook.com richiede OAuth
  (nota in `accounts_sync.py`): oggi non è collegato per nessuno.
- Conseguenza: le email di spedizione di iCloud arrivano già sul NAS entro 15 minuti, **senza nuove connessioni IMAP
  e senza nuove credenziali**. Il bridge può leggere le Maildir in sola lettura (file `cur/` e `new/`, nomi stabili).

## 3. iCloud Control: GUI, autenticazione, indice

- Flask in un'immagine `docker:cli` (Alpine, Python 3.14.10), un processo, `bridge`, `--restart=unless-stopped`,
  nessun limite di memoria.
- Mount: `/app` = `/mnt/user/appdata/icloud-control` (stato in `/app/state`), `/appdata` = tutto `/mnt/user/appdata`
  **rw**, `/documents` = `/mnt/user/documents` **rw**, `/photos` rw, `/templates` rw, **`/var/run/docker.sock`**.
- Autenticazione propria: profili in `/app/state/profiles.json` (admin + sdimambro, dmanieri, sofdimambro, mdimambro),
  password werkzeug + TOTP facoltativo, sessione Flask 30 giorni; ruoli `admin` (vede tutto) e `user` (solo il proprio
  container). Endpoint senza login: `login`, `login_2fa`, `recover`, `prefs`, `healthz`, `svc_summary`, `static`.
- Davanti, fuori casa: `icloud.manieridimambro.it` → tunnel «Home Tunnels» → 192.168.0.100:8787, app Access
  «Cloudflare protection 2» (policy Famiglia, 4 indirizzi). WAF della zona: blocca il traffico non italiano.
- Indice di ricerca: SQLite FTS5 `/app/state/iclouddb.db` (777 MB), aggiornato ogni `INDEX_INTERVAL` = 900 s; per la
  posta tiene mittente, destinatari, oggetto, data, testo (max 20.000 caratteri), allegati, cartella e percorso locale
  (`items.kind='mail'`). Tabelle: `items`, `fts`, `runs`.
- Interfaccia: template Jinja per scheda (`templates/mail.html`, `calendar.html`, …), colonna laterale per persona
  (`_sidebar.html`), selettore di vista, i18n italiano/inglese (`ui._`, `i18n_en.py`), tema chiaro/scuro.
- API JSON già presenti: `/api/events`, `/api/photo_geo`, `/api/geocode`, `/api/svc_summary` (pubblica). Nessuna API
  di spedizioni.

## 4. Unraid: container, reti, volumi, proxy

- 40 container attivi; reti Docker: `bridge`, `br0` (ipvlan), più reti dedicate `immich`, `paperless`, `phpipam`,
  `sparkyfitness`. Nessun PostgreSQL condiviso riutilizzabile (quelli presenti sono di Immich e SparkyFitness): per il
  bridge basta SQLite in WAL, come iCloud Control.
- appdata: `/mnt/user/appdata/<nome>` (cache NVMe da 1,9 TB, 6% usato). Template utente in
  `/boot/config/plugins/dockerMan/templates-user/my-<nome>.xml` (con copie `.bak-AAAAMMGG`).
- Porte libere vicine a quelle dei progetti di casa: 8596 (8585 wellness, 8590 spaggiari, 8787 iCloud Control).
- Reverse proxy: nessun proxy locale; Cloudflare Tunnel (container `Cloudflared`, configurazione **gestita dal
  pannello** con `TUNNEL_TOKEN`). Le rotte e le app Access si aggiungono dal pannello Cloudflare (il token API
  dell'assistente è di sola lettura per tunnel e Access: memoria `unraid-setup.md`).
- Precedente utile: SparkyFitness ha callback OAuth pubblici con un'app Access «Bypass» limitata a due percorsi e
  un'eccezione nel WAF «solo Italia». Lezione registrata: una Bypass nella stessa app apre tutte le destinazioni, va
  in un'app separata.

## 5. Apple Developer (team di Simone), letto via API App Store Connect

| Risorsa | Stato |
|---|---|
| Certificati | 8: Development ×2, Apple Distribution ×2, Mac App/Installer Distribution, Developer ID Application (scade 1/2/2027) |
| Pass Type ID (`/v1/passTypeIds`) | **nessuno** |
| Certificati `PASS_TYPE_ID` | **nessuno** |
| Merchant ID (`/v1/merchantIds`) | **nessuno** |
| Order Type ID | **non elencabile via API** (`/v1/orderTypeIds` → 404; `ORDER_TYPE_ID` non è un tipo di certificato dell'API): va guardato nel portale |
| Portachiavi del Mac | solo Apple Distribution e Developer ID; nessun certificato Pass/Order/APNs; intermedio WWDR presente (versione da verificare con `poc.py diag`) |

Quindi oggi **non esiste alcun certificato abilitato a Wallet Orders**: va creato (vedi `apple-wallet-poc.md`).

## 6. Rollback

Nessuna modifica fatta alla produzione in questa fase, quindi nessun rollback necessario. Per le fasi successive il
piano di salvataggio è in `unraid-deploy.md` (copia dei template prima di ogni modifica, container di prova separati,
migrazioni reversibili).
