# Registro delle modifiche — iCloud Control

Una voce per ogni modifica, la più recente in alto, raggruppate per giorno. Serve a ricostruire lo stato del progetto
senza rileggere le conversazioni: ogni commit aggiunge qui la sua voce (cosa, perché, dove, come è stato provato).
Le voci fino al 16/11/2026 sono ricostruite dalla storia git (messaggio del commit e hash).

## 2026-12-18
- **3.66.2: Wallet chiude gli ordini dei negozi con l'email di consegna «has arrived».** Simone dall'iPhone: l'ordine
  «Mimeo Photos» 1558380 (FedEx 386698120622) restava «In consegna oggi» in Wallet anche dopo la consegna, e non arrivavano
  notifiche. Causa: la scansione della posta legge solo le email con parole da spedizione nel mittente o nell'oggetto
  (`bridge/scan.SENDER_HINT`). L'email finale di Mimeo («Your photo project from order … has arrived! 🎉», 17/12 11:34) non
  ne aveva nessuna e veniva scartata prima del parser, che pure l'avrebbe letta come consegna («has been delivered» nel
  testo). Stesso caso per il secondo pacco Mimeo (UPS, ordine 1558379). Aggiunte «delivered» e «has arrived» alle parole
  dell'oggetto. Le push funzionano già: oggi alle 13:13 un cambio GLS ha mandato la push e Wallet ha riletto l'ordine in
  pochi secondi; senza cambi di stato non c'era niente da notificare. L'ordine Amazon 402-1948615-6886720 «Trovati in Mail»
  non è del bridge (Amazon è escluso apposta): lo crea e lo aggiorna Apple da Mail.
  - File: `gui/bridge/scan.py`, `gui/app.py` (versione), prova `tests/test_parsers.py::test_consegna_negozio_366_2`.
  - Prove: scansione con il nuovo filtro sui dati veri in sola lettura (305 email candidate invece di 303, 14 spedizioni):
    FedEx 386698120622 e UPS 1Z0W67E46895059697 risultano «delivered»; suite completa nell'immagine.
- **3.66.1: Controllo di completezza delle foto con i numeri giusti.** Simone: «sull'applicazione dice che è tutto quanto
  allineato, mentre poi se vado dentro il sito mi dice che ci sono le live foto che mancano». Il sito dava, sulle 88372 foto di
  Simone, 1812 «mancano sul NAS», 11 «solo sul NAS» e 6585 «Live Photo senza video»; i numeri veri sono 2, 1 e 0. Causa:
  `devices.compare` abbinava le foto del telefono a quelle del NAS con la data del file (mtime), che spesso è quella del
  download; 8 nomi con accenti arrivavano dal telefono in NFD; il `.MOV` della Live Photo con un altro mtime restava fuori.
  Ora abbina per cartella AAAA/MM di iclouddr (o mtime ±36 ore; vecchio «stesso mese» solo senza cartella AAAA/MM), nomi in
  NFC, conta il video accanto alla foto e dichiara «senza video» solo se il telefono ha il video; nuovo campo
  `live_without_video` con l'elenco (l'app build 22 lo apre toccando l'etichetta), elenco anche in `devices.html`. I due testi
  «scheda «Controllo» dell'app» diventano «Confronto», come nell'app dalla build 21. Il «Tutto allineato» dell'app era un
  altro confronto (Unraid e iCloud) ed era giusto. Patch di `gui/devices.py` e prova preparate dalla sessione dell'app.
  - File: `gui/devices.py`, `gui/templates/devices.html`, `gui/app.py` (versione), `README.md`,
    `tests/test_completezza_foto.py` (nuovo).
  - Prove: sui dati veri in sola lettura, codice vecchio 1812 / 11 / 6585, nuovo 2 / 1 / 0 (IMG_0958.JPG del 13/5/2023,
    IMG_2354.JPG del 20/8/2026; solo sul NAS IMG_0560.PNG) in 3,5 s, contatti/calendari/promemoria invariati; suite completa
    nell'immagine.
- **3.66.0: immagine del profilo, solo Apple Mappe, meteo solo da WeatherKit con ore e allerte.** Richieste di Simone: «Fai in
  modo che su ciascun profilo posso caricare la mia immagine profilo» e «Devo utilizzare le Apple Maps, no quelle di
  OpenStreet, sempre le Apple Map. Sfrutta anche il Weather Kit di Apple».
  - *Immagine del profilo:* nuovo `gui/avatar.py` (controllo del tipo dai primi byte, JPEG/PNG/WebP/HEIC fino a 25 MB,
    `vipsthumbnail` 256×256 con ritaglio sul soggetto, rotazione EXIF, metadati tolti, scrittura atomica in
    `state/avatars`). Caricamento da «Il mio profilo» e, per l'amministratore, dalle righe dei Profili; rotta
    `/avatar/<profilo>.jpg` solo con accesso; immagine in alto accanto al nome, nella colonna delle persone e nelle righe dei
    Profili; eliminata insieme al profilo.
  - *Apple Mappe ovunque:* tolti Leaflet, markercluster e le tessere OpenStreetMap (anche dal `Dockerfile` e da
    `vendor.sha256`, e `tile.openstreetmap.org` dalla CSP); mappe di Calendario, Foto e Spedizioni solo MapKit JS, con un
    messaggio al posto della mappa se manca la chiave o Apple non risponde. Ricerca delle coordinate dei luoghi con la Maps
    Server API di Apple al posto di Nominatim; ricerca della città nella procedura guidata con `applemaps.search` (nuova),
    oppure coordinate scritte a mano; link GPS delle foto verso maps.apple.com.
  - *WeatherKit soltanto:* tolto Open-Meteo. Il Riepilogo mostra UV, le prossime 12 ore (`weatherkit.next_hours`) e le
    allerte meteo ufficiali del paese di casa (`weatherAlerts`, paese preso dalle festività, altrimenti IT; più gravi
    prima). Se Apple non risponde resta l'ultimo meteo buono fino a 6 ore, segnato «non aggiornato»; senza chiave niente
    meteo e l'amministratore vede «Imposta». In Amministrazione «Torna a Open-Meteo» diventa «Rimuovi la chiave».
  - File: `gui/avatar.py` (nuovo), `gui/app.py`, `gui/applemaps.py`, `gui/weatherkit.py`, `gui/setup_wizard.py`,
    `gui/shipments.py`, `gui/ui.py`, `gui/i18n_en.py`, `gui/static/style.css`, `gui/static/base.js`, template `base.html`,
    `_admin_sections.html`, `account.html`, `_sidebar.html`, `home.html`, `calendar.html`, `photos.html`, `shipments.html`,
    `_meta.html`, `setup.html`, `shipments_setup.html`, `Dockerfile`, `vendor.sha256`, `README.md`, prove
    `tests/test_avatar.py` e `tests/test_apple_366.py` (nuove).
  - Prove: suite completa nell'immagine (restano solo gli 8 errori noti di parser e sync dei corrieri); WeatherKit e Maps
    Server API provati in sola lettura dal container di produzione (12 ore, UV, disponibilità di `weatherAlerts` per IT;
    «Växjö» e «Piazza Navona, Roma» trovati); anteprima a dati sintetici: meteo con allerta e ore, HEIC caricato da «Il
    mio profilo» e dall'amministrazione → JPEG 256×256, file non immagine rifiutato, righe dei Profili su iPhone 375 px
    senza scorrimento orizzontale, Calendario senza chiave col messaggio.
- **3.65.3: un avviso preso visione non ricompare più** (Simone: «Quando faccio l'acknowledge di questo avviso, non mi deve
  riapparire»). Caso: «Gmail di Sofia: 1 file troppo grandi da scaricare», preso visione alle 09:53 e riaperto dopo. Causa:
  la presa visione valeva solo per l'impronta esatta dell'avviso (titolo, testo, ogni dettaglio delle righe), e lo stesso
  avviso cambia impronta da un giro all'altro (iclouddr può mandarlo anche come errore di Google senza righe, con lo stesso id;
  i dettagli del file e i parametri del link possono cambiare). Ora `gui/alerts.py` salva con la presa visione anche il livello
  e le righe (`item_key`: link senza parametri, nome e file), e un avviso con righe resta preso visione finché non compare una
  riga nuova o non diventa più grave; un file sparito, i dettagli cambiati o lo stesso avviso senza righe non lo riaprono.
  Le prese visione salvate prima valgono come prima (solo impronta): quella di Sofia va rifatta una volta. Gli avvisi senza
  righe si comportano come prima. File: `gui/alerts.py`, `gui/app.py` (versione), `tests/test_avvisi.py`
  (`test_365_3_presa_visione_che_resta`). Prove nell'immagine: 275, fallite solo le 8 già note (parser e sync).
- **Pubblicata la 3.65.2.** Codice nel commit `f3b461b`, tag v3.65.2; immagine `:latest` di GitHub Actions. Controllo 2FA a 0
  sui 4 iclouddr, container aggiornato alle 10:01, revisione `f3b461b`. Verifiche:
  - `/healthz` 200;
  - riepilogo di sicurezza 3.65.2 = 100;
  - il CSS servito (`/static/style.css?v=3.65.2`) contiene le regole nuove;
  - nei template del container ci sono le righe `.prow` di Profili e Stato dei servizi e il fuso orario `.tzsel`.

  README: paragrafo «iPhone e iPad» aggiornato con le pagine provate a 375 e 768 px.
- **3.65.2 — impaginazione di iPhone e iPad.** Simone ha aperto la 3.65.1 su Safari dell'iPhone: «Tutta questa parte è
  fatta molto male su iPhone, si vede male, impaginato male» (Profilo e amministrazione › Profili). Richiesta girata dalla
  sessione principale, con il controllo di tutte le pagine a 375 px (iPhone) e 768 px (iPad mini), in chiaro e in scuro.

  **Righe dei profili** (`_admin_sections.html`, classi `.prow`, `.ptxt`, `.ptags`): come una cella di Impostazioni di iOS.
  - Icona, nome e sottotitolo in alto; etichette sotto, che vanno a capo a parole intere; freccia a destra.
  - Sul Mac e sull'iPad le etichette restano sulla stessa riga del nome.
  - La causa delle lettere spezzate era `.li .k{flex:none}`: il nome non si restringeva mai e schiacciava la colonna di destra.
    Ora `.li .k{flex:0 1 auto}`; `.tag` ha `white-space:nowrap`.
  - Stessa struttura per le righe di Stato dei servizi (`_svc_status.html`): la freccia non va più a capo da sola.

  **Barra delle schede** (`base.js`, `style.css`): niente più scheda attiva centrata con la prima tagliata a sinistra.
  - La barra parte dalla prima scheda. Scorre solo se quella attiva non si vede tutta, e allora parte dalla prima scheda
    intera da cui la si vede.
  - Sfumatura sul bordo da cui ci sono altre schede (`fade-l`, `fade-r`); aggancio morbido alle schede (`scroll-snap`).

  **Altri difetti trovati controllando tutte le pagine:**
  - Aspetto: «Sistema / Chiaro / Scuro» si spezzavano lettera per lettera (`.seg span` senza a capo).
  - Notifiche e Mappa del calendario: gli interruttori uscivano dal bordo della scheda (`.li .v:has(>input.sw){flex:none}`).
  - Viaggi: l'etichetta «da inserire in Impostazioni generali» era tagliata. Ora va a capo dentro la scheda (`.tag.wrap`).
  - Indice di ricerca: «Reindicizza ora» non va più su due righe.
  - Scheda della persona: «Rimuovi in locale i file cancellati su iCloud» tiene (i) e interruttore sulla stessa riga del testo.
  - Calendario: il fuso orario va su tutta la riga e non è più troncato. Sull'iPhone la barra di FullCalendar mette frecce e
    mese sulla prima riga, e sotto le cinque viste (Anno, Mese, Settimana, Giorno, Elenco) tutte visibili; prima «Settimana»
    era tagliata e le altre fuori schermo.
  - Foto: «Nessuna foto con questi filtri» occupa tutta la riga invece di una colonna stretta.

  File: `gui/app.py` (versione), `gui/static/style.css`, `gui/static/base.js`, `gui/templates/_admin_sections.html`,
  `_svc_status.html`, `_person_manage.html`, `calendar.html`, `photos.html`, `tests/test_iphone_3652.py` (nuovo).

  Prove:
  - anteprima a dati sintetici (`icc-anteprima` sul NAS), screenshot a 375 e 768 px, in chiaro e in scuro, di Home, Home di una
    persona, Profilo e amministrazione con tutte le sezioni aperte, Confronto, Avvisi, Spedizioni, Calendario, Posta, Note,
    Contatti, Files, Foto, scheda di un elemento, Cerca, Promemoria;
  - audit automatico delle stesse 15 pagine nelle 4 combinazioni: nessuna pagina più larga dello schermo, nessun elemento
    tagliato o fuori dalla scheda; restano solo i titoli «Avvisi» e «Files», falsi positivi della misura (negli screenshot
    stanno su una riga);
  - screenshot prima e dopo della pagina Profili sull'iPhone mandati a Simone;
  - prove automatiche: `tests/test_iphone_3652.py` più la suite intera.
- **Pubblicata la 3.65.1.** Codice nel commit `cfa1406`, tag v3.65.1; immagine `:latest` di GitHub Actions. Controllo 2FA a 0,
  container aggiornato alle 09:32, revisione `cfa1406`. Verifiche:
  - `/healthz` 200; `/static/manifest.json` 200 (`application/json`);
  - riepilogo di sicurezza 3.65.1 = 100;
  - le 13 pagine principali mostrano «3.65.1 · iclouddr 0.4.10», letto dai 4 container veri; il percorso c'è su
    `/mail?person=Simone` e nella scheda di un messaggio (Posta › Simone › …).

  I gesti si provano solo dall'app aggiunta alla schermata Home dell'iPhone o dell'iPad.
- **3.65.1 — versioni accanto al titolo, percorso a briciole e gesti di iPhone e iPad.** Due richieste di Simone, girate
  dalla sessione principale:
  - «Accanto alla scritta iCloud Control metti la versione della build di iCloud Control e la versione della build di iCloud
    DR, che sia visibile sia su iPhone sia su iPad, scritto ovviamente molto piccolo»;
  - «segui le gesture di Apple in modo tale che se faccio swipe […] mi torna indietro esattamente nella pagina che volevo, nel
    percorso briciole di pane».

  **Versioni** (`build_label()`): accanto al titolo, in piccolo e grigio, «3.65.1 · iclouddr 0.4.10». Solo dopo l'accesso.
  - La versione di iclouddr si legge dai container veri: tag dell'immagine o etichetta OCI
    `org.opencontainers.image.version`.
  - Si usa lo stesso `docker inspect` già in uso (nessuna chiamata nuova al proxy), una volta ogni 10 minuti.
  - Con versioni diverse si vedono tutte, in ordine: «iclouddr 0.4.9/0.4.10».

  **Percorso a briciole** (`make_trail`, `auto_trail`, `nav.trail`): scheda › persona › elemento. Per esempio
  Posta › Anna › Oggetto nella scheda di un elemento, oppure Note › Luca quando è scelta una persona. Si vede solo con
  almeno due livelli. Il livello di sopra porta `data-up`; Files ha già il suo percorso di cartelle, con `data-up` sulla
  cartella di sopra. Nella scheda di un elemento il percorso prende il posto di «← Indietro». Correzione trovata
  provando: su iPhone le due colonne della scheda si sovrapponevano, perché la regola in linea batteva quella dei 700 px
  (ora c'è la classe `item-split`).

  **Gesti** (`static/base.js`, nessuna libreria, ascoltatori passivi, niente `preventDefault`):
  - nell'app aperta dalla schermata Home (`display-mode: standalone`):
    - dal bordo sinistro verso destra = indietro di un livello del percorso (senza percorso, la pagina di prima);
    - dal bordo destro verso sinistra = avanti, cioè di nuovo nel livello da cui si è tornati col gesto (pila in
      `sessionStorage`, che un clic normale azzera come in Safari);
    - la pagina segue il dito con l'ombra e sotto si vede «‹ livello»; va oltre il 35% della larghezza o con un colpo
      veloce, altrimenti torna al suo posto;
    - giù dalla cima della pagina = aggiorna, con l'indicatore che gira;
  - in Safari il gesto dal bordo resta al browser, per non tornare indietro due volte;
  - ovunque, le finestre Pulizia e Confronto trascinate giù si chiudono;
  - linguette e tabelle che scorrono di lato tengono il loro scorrimento;
  - `prefers-reduced-motion` toglie le animazioni.

  Per l'app dalla schermata Home: `static/manifest.json` (`display: standalone`), `apple-mobile-web-app-capable` e
  `apple-touch-icon`. Icone nuove `chev-l` e `refresh`.

  File: `gui/app.py`, `gui/ui.py`, `gui/static/{base.js,style.css,manifest.json}`, `gui/templates/{base,item,files}.html`,
  `tests/test_versione_gesti_3651.py` (11 prove).

  Prove:
  - suite completa: 263 prove, falliscono solo le 8 già note di parser e sync. Durante le prove ho trovato e corretto due
    nomi già usati: `tr`, che copriva la traduzione della pagina Avvisi, e `KIND_TAB`, che era già definito;
  - anteprima con dati finti, con iclouddr 0.4.9 e 0.4.10 sui due container:
    - iPhone 375×812 chiaro e scuro, iPad 768×1024 scuro: la versione si vede, su una riga, senza scorrimento laterale;
    - gesti simulati con eventi touch:
      - indietro dal messaggio ad Anna, e avanti di nuovo al messaggio;
      - un trascinamento corto torna a posto;
      - in Safari normale nessun gesto;
      - la finestra trascinata giù si chiude, con un tocco corto resta aperta;
      - «aggiorna» si annulla se si toglie il dito prima;
    - nessun errore in console.

  API del bridge e chiamate Docker invariate.
- **Pubblicata la 3.65.0** (Simone: «Sì, pubblica»). Codice nel commit `8ca98b4`, tag v3.65.0; immagine `:latest` di GitHub
  Actions. Controllo 2FA a 0, container aggiornato con `update_container` alle 08:59, revisione `8ca98b4`. Verifiche:
  - `/healthz` 200;
  - `/icons.svg`, `/static/style.css` e `/static/base.js` con `Cache-Control: public, max-age=31536000, immutable`;
  - le 16 pagine principali rispondono come in prova (Contatti 136 KB, 187/119 ms; Confronto 1,7 s alla prima apertura);
  - riepilogo di sicurezza: iCloud Control 3.65.0 = 100, iclouddr 0.4.10 = 100.

  Insieme a iclouddr 0.4.10 (posta: secondo giro 1-2 s senza novità, 10 s per Simone). README: paragrafo «Pagine leggere
  (dalla 3.65)».
- **3.65.0 — pagine più leggere e veloci, codice più snello.** Simone: «ottimizza le query all'interno di icloud control e
  iclouddr snellendo il codice e ottimizzando anche l'aspetto grafico di icloud control». Piano approvato («Approva tutto»)
  dopo le misure in produzione (sola lettura, client di prova in un processo separato).

  Query e cache:
  - lingua e tema calcolati una volta per richiesta (`ui._lang_theme`, in `flask.g` con la generazione di `accounts.GEN`):
    prima `accounts._read` (os.stat) girava 14.930 volte per i contatti, 0,4 s;
  - un solo caricatore degli elenchi di iCloud (`elenco()`, cache per mtime) per icone del cloud e Confronto: prima due
    copie separate (`_load_elenco` e `_ALEL`). `host_mapper` con prefissi pre-calcolati, insiemi del cloud calcolati una
    volta per elenco (`_cloud_sets`);
  - Confronto (`allinea._files_scope`): tuple di prefissi e `in_package` con memoria al posto di `_ancestors`. Risultati
    identici al vecchio sui dati veri (solo l'ordine degli insiemi cambia);
  - pagina Account e Riepilogo: le viste delle persone in parallelo (`user_views`);
  - Contatti: le prime 200 schede, poi «Mostra tutti (N)» (`?tutti=1`).

  Grafica e codice:
  - CSS e JS comuni in `static/style.css`, `static/base.js` e `static/cleanup.js`, con `?v=versione` e cache immutabile:
    prima 19 KB di CSS e 18 KB di JS in ogni pagina;
  - icone SVG in un solo `/icons.svg` (simboli) richiamato con `<use>`, comprese le icone di stato del cloud:
    gli svg dei contatti passano da 1.366 a 23 KB;
  - emoji usate come icone sostituite da icone a tratto: meteo (sole, nuvole, pioggia…), 🧹 🗑 ✕ della Pulizia, 📎 degli
    allegati, cartelle e foto;
  - stili in linea ripetuti sostituiti da classi (`li plain top`, `v side`, `k grow`, `b5`): in Posta da 131 a 11;
  - su iPhone le linguette stanno su una riga che scorre, con la linguetta attiva in vista;
  - testi: «Rimuovilo da Mail», «rimuoverebbe», «rimuovila prima manualmente».

  API del bridge (`/api/bridge/v1/*`) invariata; nessuna chiamata Docker nuova (socket proxy e punteggio di sicurezza
  invariati).

  File: `gui/ui.py`, `gui/app.py`, `gui/accounts.py`, `gui/allinea.py`, `gui/shipments.py`, `gui/i18n_en.py`,
  `gui/static/{style.css,base.js,cleanup.js}`, `gui/templates/{base,_cleanup,_sidebar,allinea,contacts,files,fm,home,item,mail,notes,photos,reminders,search,shipments}.html`,
  `tests/test_csp.py`, `tests/test_ottimizzazione_365.py` (11 prove nuove).

  Prove:
  - suite completa nell'immagine `latest`: 253 prove, solo le 8 già note di parser e sync;
  - vecchio (3.64.0) e nuovo a confronto dentro il container in produzione, in sola lettura;
  - anteprima con dati finti su :18788 (Riepilogo col meteo, Contatti con 620 schede, Note, Posta, Cerca, Pulizia, tema scuro,
    iPhone), nessun errore nella console, poi rimossa.

  Misure (vecchio → nuovo, prima apertura / aperture successive):

  | Pagina | Peso | Tempo |
  |---|---|---|
  | Contatti | 3.815 → 136 KB | 487 → 188 ms / 423 → 117 ms |
  | Riepilogo | 201 → 138 KB | 2.881 → 2.775 ms / 20 → 15 ms |
  | Confronto (API) | – | 2.143 → 1.713 ms |
  | Foto | 172 → 105 KB | 1.305 → 652 ms / 19 → 10 ms |
  | Posta | 367 → 224 KB | 119 → 78 ms / 43 → 26 ms |
  | Note | 350 → 181 KB | 68 → 45 ms / 48 → 26 ms |
  | Cerca | 433 → 237 KB | 281 → 259 ms / 87 → 68 ms |
  | Account | 282 → 218 KB | 503 → 344 ms / 195 → 107 ms |
  | Avvisi | 55 → 17 KB | – |
  | Calendario | 72 → 34 KB | – |
  | Spedizioni | 66 → 27 KB | – |
  | Files | 93 → 57 KB | – |
  | Confronto (pagina) | 84 → 44 KB | – |

  Il CSS (19 KB) e il JS comune si scaricano una volta sola.
- **3.64.0 — Confronto più chiaro e toccabile** (8 problemi annotati da Simone in `~/Claude/icloud-control/da-fare.md`,
  «Ok, procedi con la build»; la parte grafica dell'app è nella build 21). Server:
  - errori 400 delle cartelle condivise (`Passwords/<persona>`, Apple non lascia elencare le sottocartelle a chi non è il
    proprietario) tolti da `errori` e raccolti in `condivise` con il testo per la (i) (`allinea.split_errors`). Prima l'app
    mostrava quattro righe arancioni con i nomi degli altri nel Drive di Sofia, Daniela e Maria;
  - ogni elemento solo su Unraid non pronto ha `motivo` (`_why_waiting`); `track()` riconosce le cartelle illeggibili da
    `illeggibile` invece che dalla presenza di `motivo`;
  - `compare()` tiene gli elenchi (`_elementi`, mai in JSON) e `Engine.items_all()` dà una categoria su tutte le persone
    visibili e tutti gli ambiti, con persona, ambito ed etichetta: `GET /api/bridge/v1/allinea/elementi` e
    `/allinea/api/elementi` con `persona`/`ambito` facoltativi; `quali=pronti`;
  - `dry_run(..., anche_non_pronti=True)` solo con `elementi` scelti: «Rimuovi comunque da Unraid» anche per gli arancioni
    (mai in blocco); ogni gruppo ha `non_pronti`;
  - testi: «soglia di sicurezza» al posto di «soglia/anti-strage» (Telegram, pagina, impostazioni) con la spiegazione;
    avvisi del cestino «Non sono più in iCloud: quella nel cestino di Unraid è l'unica copia».
  Pagina web: riquadri dei Totali e capsule della persona toccabili (elenco su tutta la famiglia con persona e ambito),
  arancioni selezionabili con conferma, «Rimuovi da Unraid (N)», riga «Cartella condivisa Passwords» con la (i), Registro
  con la (i) della soglia e «Sposta comunque nel cestino», linguetta «Persone». File: `gui/allinea.py`, `gui/app.py`,
  `gui/devices.py`, `gui/templates/allinea.html`, `gui/i18n_en.py`, `tests/test_confronto_364.py`, `docs/bridge-api.md`,
  `README.md`. Prove: suite completa (solo le 8 note di parser e sync), motore nuovo sui dati veri dentro il container in
  produzione (sola lettura): condivise per Daniela, Sofia e Maria, 305 solo su Unraid divisi per persona.

## 2026-12-17
- **3.63.1 — messaggio della pausa con il nome del drive**. Nella prova in produzione la pausa del Google Drive di Simone
  diceva «Gmail - Simone di Simone in pausa» (nome dell'account); ora «Google Drive di Simone in pausa» (OneDrive per gli
  account Outlook). Ripresa di Google Drive e OneDrive: «riparte nei prossimi minuti, dopo gli altri giri della persona»
  invece di «entro un minuto» (la richiesta fa ripartire il PIM, che rifà prima note e posta: visto nella prova). Prova vera
  della 3.63.0 sul container di Simone (iclouddr 0.4.8): iCloud Drive «Drive in pausa da iCloud Control (dal 17/12 20:21):
  giro saltato» con le foto che continuano; Google Drive «drive in pausa da iCloud Control, giro saltato» con contatti e
  calendari che continuano; pause tolte, `pausa.json` di nuovo vuoto. File: `gui/app.py`, `gui/i18n_en.py`,
  `tests/test_pausa_drive.py`.
- **3.63.0 — pausa dei drive; problema della persona anche per l'app**. Simone: «metti un selettore per mettere in pausa
  la sync dei drive (icloud file, gdrive, onedrive, ecc...)» e «allinea anche l'app iPhone». Nella scheda della persona le
  righe iCloud Drive, Google Drive e OneDrive hanno l'interruttore «In pausa»: iCloud Control scrive `/config/pausa.json`
  (`{"icloud": <da quando>, "accounts": {"<id>": <da quando>}}`, 644) e iclouddr ≥ 0.4.8 salta quei giri (foto, posta,
  calendari, contatti, note e OneNote continuano). La riga in pausa ha la campanella grigia «In pausa dal …» (nuovo livello
  `pause`, meno grave di «in attesa»: non è un problema) e non segnala più il blocco. Ripresa: Google Drive e OneDrive
  entro un minuto (giro chiesto subito), iCloud Drive al prossimo giro. L'interruttore c'è solo con iclouddr 0.4.8 o
  successivo (o `latest`). Profilo «Utente»: solo i propri drive. API: in `/v1/status` le righe dei drive hanno
  `pause: {key, paused, since}` e ogni persona ha `problem` (`level`, `text`, `all`, `count`: lo stesso pallino della
  colonna «Vista», 3.62.0); `POST /v1/persons/<nome>/drive-pausa {"key": "icloud"|id, "on": true|false}`. File:
  `gui/app.py`, `gui/devices.py`, `gui/ui.py`, `gui/templates/_user_card.html`, `gui/templates/base.html`, `gui/i18n_en.py`,
  `tests/test_pausa_drive.py`, `README.md`, `docs/bridge-api.md`.
- **3.62.0 — problemi segnalati subito sul nome della persona**. Simone: «se c'è un problema segnalalo subito sul nome
  account» (colonna «Vista» a sinistra). Ogni persona con un problema ha un pallino rosso (errore) o arancione (avviso)
  sull'iniziale e, sul computer, il problema più grave sotto il nome (con «+n» se ce ne sono altri; l'elenco completo
  passando sopra il nome). Sono gli stessi avvisi della campanella in alto: gli errori restano finché il problema c'è,
  anche dopo la presa visione; gli avvisi arancioni spariscono con la presa visione. Nuovi avvisi: «Apple rifiuta
  l'accesso di …» (iclouddr scrive `accesso-apple.json` quando Apple risponde 503) e «Apple non accetta più la sessione di …»
  (sessione rifiutata dal modulo PIM, solo se non c'è già il 503): prima Sofia non risultava nella campanella per questo.
  File: `gui/app.py` (`collect_alerts`, `side_state`), `gui/templates/_sidebar.html`, `gui/templates/base.html` (stile),
  `gui/i18n_en.py`, `tests/test_nome_persona.py`.
- **3.61.1 — token di Cloudflare di nuovo modificabile**. Simone: «Token Api non è piu modificabile una volta impostato…
  rendilo reimpostabile qualora cambio api token». Il campo «Sostituisci il token» c'era, ma «Impostazioni generali» si
  apre da sola solo senza token, e la riga «Token API Cloudflare» di Viaggi portava a `#impostazioni` lasciando la sezione
  chiusa: non si vedeva niente. Ora la riga dice «impostato · Modifica» e porta al campo (`#cf-t`); un piccolo script in
  `base.html` apre le sezioni ripiegate che contengono il bersaglio di un'ancora (anche al caricamento dopo un salvataggio
  e cliccando di nuovo lo stesso collegamento) e mette il cursore nel campo. File: `gui/templates/_admin_sections.html`,
  `gui/templates/base.html`, `gui/i18n_en.py`, `gui/app.py`, `tests/test_viaggi.py`.
- **3.61.0 — «Richiudi subito»**. Simone: «metti un tasto per eliminare velocemente la regola impostata». Con un viaggio in
  corso compare il pulsante rosso «Richiudi subito» (con conferma): le regole del WAF tornano subito a solo IT, i viaggi
  restano; «Riapri i viaggi» le riapre. Stato `paused` in `state/viaggi.json`, allineamento immediato e avviso Telegram di
  chiusura come sempre. API per l'app `POST /api/bridge/v1/viaggi/richiudi` `{"on": true|false}`; nella risposta di
  `/viaggi` anche `paused`, `paused_ts`, `trip_countries`. Serve alla sezione Viaggi dell'app iPhone (chiesta insieme). File:
  `gui/viaggi.py`, `gui/app.py`, `gui/devices.py`, `gui/templates/_admin_sections.html`, `gui/i18n_en.py`,
  `tests/test_viaggi.py`, `README.md`, `docs/bridge-api.md`. Prove: nuove su chiusura e riapertura (espressione originale
  durante la pausa, viaggio conservato) e sull'API; suite intera 224, restano le 8 note di date.
- **3.60.3 — bandiere in tutti i messaggi Telegram dei Viaggi**. Simone: «anche su telegram aggiungi le emoji con le
  bandiere». Apertura e chiusura le avevano già dalla 3.60.2 (la prova delle 15:08 era ancora sulla 3.60.1, senza); ora
  anche gli avvisi «manca il token» ed «errore di Cloudflare» elencano i paesi con la bandiera (e iniziano con ⚠️). File:
  `gui/viaggi.py`, `gui/app.py`, `tests/test_viaggi.py`. Prove: suite intera, restano le 8 note di date.
- **3.60.2 — Viaggi: bandiere, parti comprimibili, avviso Telegram più chiaro; prova su Cloudflare vero riuscita**.
  Simone: «aggiungi le bandiere vicino al nome del paese. rendi la sezione collassabile» e «manda telegram bot quando viene
  attivata la regola WAF». Bandiere emoji accanto a ogni codice (paesi ammessi, regole, viaggi, suggerimenti del campo);
  «Regole del WAF (n)» e «Nuovo viaggio» ora si aprono e chiudono; la sezione Viaggi non si apre più da sola quando ci sono
  viaggi (solo per errori o avvisi) e ricorda com'era. L'avviso, che già partiva all'apertura e alla chiusura, ora dice
  «🌍 Viaggio «nota»: regole WAF di Cloudflare attivate, ammessi anche 🇨🇳 CN, 🇲🇾 MY fino al 5/1 (regole: …)» e
  «🏠 Regole WAF di Cloudflare richiuse: di nuovo solo 🇮🇹 Italia»; l'ID della zona si mostra abbreviato.
  **Prove su Cloudflare vero (17/12, token di Simone con ID zona)**: 2 regole gestite («Home Services solo Italia», «Solo
  Pocket ID da fuori»), nessuna «non gestita». (1) VA aperto e richiuso: espressioni lette via API prima/durante/dopo, dopo
  IDENTICHE a prima. (2) 15:08 CN+MY aperti per un minuto con gli avvisi Telegram veri, regole lette da Cloudflare IT, CN, MY,
  poi di nuovo solo IT. (3) HK+SG aperti senza avvisi e servizi provati con le sonde check-host.net: da Hong Kong e Singapore
  icloud, id, mealie, paperless, sure, dawarich, sparkyfitness rispondono come dall'Italia (302 verso l'accesso, 200 Pocket
  ID) dopo circa 2 minuti di propagazione (nei primi secondi risposte miste), dagli USA sempre 403; richiuso, dopo 100 s da HK
  e SG di nuovo tutto 403. Il giorno di margine copre ampiamente la propagazione. File: `gui/viaggi.py`, `gui/app.py`,
  `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `tests/test_viaggi.py`.
- **3.60.1 — token di Cloudflare: motivo del rifiuto accanto al campo, «ID zona» facoltativo**. Simone: «ho inserito la
  chiave api di cloudflare ma è come se non la salvasse». La prova del token falliva (due POST alle 14:33, nessun file
  salvato) ma il motivo usciva solo nel messaggio in cima alla pagina, mentre la pagina si riapriva su #impostazioni. Ora
  l'esito negativo resta scritto in rosso sotto il campo e nel log (`viaggi: token non salvato (…)`, mai il token). Causa
  più probabile: un token con il solo permesso WAF non può elencare le zone (`GET /zones`); ora c'è il campo facoltativo
  «ID zona» (32 caratteri esadecimali, Panoramica della zona) che basta al permesso WAF, e il messaggio lo suggerisce
  insieme all'alternativa Zona › Zona › Lettura. Per un valore incollato male dice quanti caratteri ha e se contiene spazi.
  File: `gui/viaggi.py`, `gui/app.py`, `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `tests/test_viaggi.py`.
  Prove: 19 di Viaggi (nuove: token che non elenca le zone → errore con suggerimento, salvataggio con ID zona; token con
  spazi); suite intera 222, restano le 8 note di date.
- **3.60.0 in produzione** dalle 13:39 (revisione `91871b8`, sicurezza 100, nessun errore nei log). Inserito il viaggio vero
  dal 23/12 al 4/1 con MY, CN, SG e HK (Cloudflare si apre il 22/12 e si richiude dopo il 5/1). Manca ancora il token di
  Cloudflare: lo incolla Simone in Impostazioni generali (il primo, finito in chat, non va usato).
- **3.60.0 — token di Cloudflare nelle «Impostazioni generali»**. Simone (tramite Smart Home): «La sezione token API di
  Cloudflare ovviamente aggiungila in una sezione impostazioni generali via Cloud Control, nelle sezioni generali dove fare
  inserire l'API». Nuova sezione «Impostazioni generali» in Profilo e amministrazione (prima di Profili) con il campo «Token
  API Cloudflare»: non mostra mai il valore, solo «impostato» e l'esito della verifica (zona, regole che filtrano per paese,
  lettura e modifica); spiegazione dei permessi dietro la (i); pulsanti Verifica e Rimuovi il token; niente interruttore.
  Il salvataggio ora prova anche la modifica riscrivendo IDENTICA una regola gestita; un token che non passa la prova non si
  salva. In Viaggi resta solo una riga che rimanda lì. Rotta `POST /admin/impostazioni`, `viaggi.verify_token()`. File:
  `gui/viaggi.py`, `gui/app.py`, `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `tests/test_viaggi.py`, `README.md`.
  Prove: 16 di Viaggi (nuove: prova di modifica identica, token non valido non salvato, verifica fallita registrata, rimozione
  azzera l'esito); suite intera 220, restano le 8 note di date. Anteprima a dati sintetici nel browser.
- **3.60.0 — Viaggi: il WAF di Cloudflare si apre ai paesi di un viaggio e si richiude alla fine**. Chiesto da Simone (tramite
  la sessione Smart Home) prima della partenza del 23/12 per la Malesia con scalo in Cina: «io inserisco il periodo, la
  destinazione e lui in automatico, magari con un'API di Cloudflare, va a leggersi Cloudflare e imposta direttamente la
  regola della regione, lasciando ovviamente anche Italia inclusa… da iCloud Control, magari anche da iPhone». Nuovo modulo
  `gui/viaggi.py`: viaggi (date, paesi ISO, nota) in `state/viaggi.json`; ogni 10 minuti e subito dopo una modifica calcola i
  paesi ammessi (IT + paesi dei viaggi in corso, un giorno di margine prima e dopo) e riscrive solo la parte sul paese delle
  regole custom del WAF che escludono i paesi diversi da IT (`ne "IT"` → `not … in {"IT" …}`), con PATCH della singola
  regola (azione, descrizione, ordine invariati); idempotente; copia degli originali prima della prima modifica; alla fine
  rimette il testo originale identico. Token Cloudflare apposito (Zona › WAF › Modifica sulla sola zona) dalla GUI
  (`/app/cloudflare/waf.token`, 600, provato prima di salvarlo) o da `CLOUDFLARE_WAF_TOKEN`. Telegram solo quando cambiano i
  paesi o per un errore dell'API. Sezione «Viaggi» in Profilo e amministrazione (campanella, paesi ammessi per regola, ultimo
  allineamento, elenco e modulo dei viaggi, token; consiglio eSIM SG/HK dietro la (i)); API per l'app iPhone
  `/api/bridge/v1/viaggi` (solo admin). File: `gui/viaggi.py`, `gui/app.py`, `gui/devices.py`,
  `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `tests/test_viaggi.py`, `README.md`, `docs/bridge-api.md`.
  Prove: 15 nuove con un Cloudflare finto (apertura il giorno prima, nessuna scrittura durante, chiusura identica
  all'originale, base originale con più paesi, più parti nella stessa espressione, errore annunciato una volta, token
  mancante, token mai in vista né nello stato, API solo admin); suite intera 219 prove, restano le 8 note di date
  (`test_parsers`/`test_sync`). Anteprima a dati sintetici nel browser, anche a larghezza iPhone. Non ancora provata contro
  Cloudflare vero: serve il token che crea Simone.
- **3.59.2 — motivo della campanella mai vuoto** (in produzione dalle 11:03, revisione `b0129e3`, sicurezza 100; Foto di Simone ora «ultimo giro …»). Segnalato dalla sessione dell'app iPhone
  (build 16): il servizio Foto di Simone arrivava in `/v1/status` con `text` vuoto (nessuna info né ultimo giro), così
  toccando la campanella si vedeva solo il titolo. Ora «Attivo» o «Non attivo» quando non c'è altro. File: `gui/app.py`,
  `gui/i18n_en.py`, `tests/test_campanelle.py`.
- **3.59.1 — un'email senza stato preciso non abbassa lo stato già noto**. Dopo la 3.59.0 in produzione Snapmaker (DPD
  0265…) è passata da «etichetta creata» (Parcel) a «rilevata»: l'email di Snapmaker, ora unita alla spedizione di Parcel,
  non dice a che punto è e ne sovrascriveva lo stato. In `import_scan` uno stato «detected/unknown» dell'email lascia quello
  già salvato. File: `gui/bridge/sync.py`, `tests/test_sync.py` (`test_stesso_tracking_altro_corriere` esteso). La 3.59.0 in
  produzione: revisione `12188d6`, sicurezza 100, chiave Parcel passata a `parcel/Simone.key`, Parcel di Simone letto
  (8 consegne), Mimeo FedEx 386698… e UPS 1Z0W… «in consegna» entrate in Spedizioni con l'email per Wallet.
- **3.59.0 — spedizioni dei negozi che nominano il corriere solo nel testo**. Segnalazione di Simone (17/12): l'ordine Mimeo
  Photos 1558380 (FedEx 386698120622, «out for delivery» alle 10:05) non era mai entrato in Spedizioni né in Wallet. Tre cause:
  il filtro su mittente e oggetto scartava l'email (nessun nome di corriere o negozio noto), il parser accettava i negozi solo
  se erano inoltri noti (Vinted, Shopify…), e l'etichetta del tracking FedEx distingueva le maiuscole («Tracking number» non
  passava). Ora: parole tipiche delle spedizioni nell'oggetto («out for delivery», «shipped», «spedito», «in consegna»…)
  bastano per leggere l'email; un negozio qualsiasi che cita un corriere per nome e dà un numero nel formato di quel corriere
  produce la spedizione (via «shop»), col nome del mittente senza «Support/Service/Team»; etichetta FedEx senza distinzione di
  maiuscole. File: `gui/bridge/scan.py`, `gui/bridge/parsers.py`, `gui/bridge/carriers.py`, `tests/test_parsers.py`
  (`test_corriere_solo_nel_testo`, email inventata della stessa forma). Prova sulle 3 email Mimeo vere già copiate (14, 15 e
  16/12, sola lettura): tutte danno FedEx 386698120622, negozio Mimeo Photos. Confronto codice vecchio/nuovo sugli ultimi
  30 giorni della posta vera dei quattro (sola lettura): in più Mimeo FedEx e un altro ordine Mimeo con UPS 1Z0W… in
  consegna; il filtro più largo faceva leggere anche le email che manda iCloud Control stesso («Spedizioni di casa», doppione
  DPD di Snapmaker), ora escluse dal parser (mittente «Spedizioni di casa» o firma «Spedizioni di casa (iCloud Control)»).
  Snapmaker (DPD 0265…) era già in archivio da Parcel col codice `dpdpcode` (DPD Germania) e l'email lo leggeva come
  `dpditpcode`: `import_scan` ora aggiorna la spedizione esistente della stessa persona con lo stesso numero normalizzato
  (almeno 8 caratteri) anche se il codice del corriere è diverso (`_same_tracking` in `gui/bridge/sync.py`, prova
  `test_stesso_tracking_altro_corriere`). Prove: 203, falliscono solo le 8 di sempre sulle date dei corrieri.
- **3.59.0 — una chiave di Parcel per persona** (in locale). Richiesta di Simone: «integrare nella gui l'accesso a parcel per
  ciascun utente con la rispettiva chiave API. se un domani ciascuno volesse integrarsi». Le chiavi stanno in
  `wallet-orders/parcel/<Persona>.key` (0600), ognuna col suo limite di 20 letture all'ora (`state/parcel-budget-<Persona>.json`);
  le consegne nuove vanno alla persona della chiave. La chiave unica di prima (`parcel.key` + «parcel_person») passa da sola al
  suo titolare al primo uso, insieme al conteggio delle letture. Dove: Profilo e amministrazione › persona › «Spedizioni di
  Parcel» (campanella, Salva, Rimuovi la chiave; chi non è amministratore cambia solo la sua), pagina di configurazione
  Spedizioni con una riga per persona, API dell'app `POST /api/bridge/v1/persons/<nome>/parcel` (`{"key"}` o `{"remove": true}`,
  la chiave non torna mai indietro). L'API `/v1/status` dà anche `status` di ogni persona: livello e motivo di sessione Apple,
  gruppi di account con i servizi, account collegati e Parcel (le campanelle della 3.58.0), senza percorsi né segreti. File:
  `gui/shipments.py`, `gui/app.py` (`parcel_people`, `parcel_view`, `u_parcel`), `gui/devices.py` (`status_levels`, `p_parcel`),
  `_person_manage.html`, `shipments_setup.html`, `gui/i18n_en.py`, `tests/test_parcel_persone.py` (nuovo).
- **3.58.0 — termini standard**. Richiesta di Simone: «usa sempre termini standard (togli ad esempio non va bene, metti
  rimuovi al suo posto)». «Togli», «Togli account», «Togliere…?» → «Rimuovi», «Rimuovi account», «Rimuovere…?»; «tolto/tolta»
  nei messaggi → «rimosso/rimossa»; «a mano» → «manualmente» (Aggiungi manualmente, inserisci manualmente…); nella scheda Casa
  il cambio «tolto» si legge «rimosso» (il valore interno resta per l'app). Chiavi inglesi aggiornate in `i18n_en.py`. File:
  template (`_cleanup`, `account`, `account_form`, `alerts`, `casa`, `new`, `privacy`, `shipments`, `_person_manage`,
  `_user_card`), `gui/app.py`, `gui/posture.py`. Parcel per persona: non aggiunto, oggi solo Simone ha Parcel Premium e la
  chiave unica ha già un titolare scelto in configurazione. Prove: 195, falliscono solo le 8 di sempre sulle date dei corrieri;
  anteprima a dati sintetici delle campanelle nel browser (colori, popup col motivo, la sezione non si apre al tocco).
- **3.58.0 — campanelle di stato** (solo in locale, non pubblicata). Richiesta di Simone: «metti un'icona campanella che si
  colora per ogni account che segnala l'alert e rispettivo errore … verde/arancio/rosso/grigio (servizio disabilitato)». Al posto
  delle etichette «attivo / avviso / errore / spento» ogni servizio della scheda, ogni gruppo di account, ogni account collegato e
  la sessione Apple hanno una campanella: verde a posto, arancio avviso, rosso errore, blu giro in corso, grigia in attesa,
  grigia sbiadita spento. Toccandola si apre (come la «i») lo stato col motivo; per gruppi e account l'elenco dei servizi con
  problemi. La sessione Apple è rossa anche quando i giorni del cookie sono tanti ma Apple non accetta più la sessione
  (`sessione_scaduta` del modulo PIM con la stessa impronta del trust token, calcolata come `session_mark` di iclouddr): Sofia
  segnava «sessione: 53 giorni» con la sessione già rifiutata, ora «sessione Apple non valida». Con la sessione non valida o
  Apple che rifiuta l'accesso diventano rossi anche iCloud Drive, Foto, Note e Promemoria. File: `gui/app.py` (`session_mark`,
  `session_expired`, `lv_*`, livelli in `drive_view`), `gui/ui.py` (`stato()`), `gui/templates/base.html` (stile),
  `_user_card.html`, `_person_manage.html`, `gui/i18n_en.py`, `tests/test_campanelle.py` (nuovo).
- **3.57.1 in produzione** (immagine di `c32fae6`, stesso codice di v3.57.1; prima la 3.57.0 alle 09:28), con iclouddr 0.4.7
  sui 4 container; controllo 2FA a 0 prima. Verifica: `running` sulla revisione `c32fae6`, `/healthz` ok, riepilogo
  `{3.57.1, 100, alto, 19 ok}`, nessun traceback; 187 prove, falliscono solo le 8 di sempre sulle date dei corrieri. Prova sul
  container di Sofia con le funzioni del pulsante: primo avvio sì, secondo subito dopo no («già in corso»), esito «password»
  con il messaggio di «Aggiorna password», comando chiuso, nessun `/tmp/2fa.lock` o FIFO rimasti, portachiavi invariato
  (38 byte). README: rinnovo senza codice e un accesso alla volta (`dccd2a9`).
- **3.57.1: la guardia «un accesso alla volta» non vede più sé stessa.** Nella prova sul container di Sofia, subito dopo il
  deploy della 3.57.0, anche il primo «Rinnova» rispondeva «c'è già un accesso in corso»: la guardia stava nello stesso `sh -c`
  del lancio, che contiene il testo `icloud --username`, e `pgrep -f "[i]cloud --username"` trovava quella shell. Ora la
  guardia è un comando a sé (`D_AUTH_GUARD`, senza quel testo); il blocco `/tmp/2fa.lock` si crea con `mkdir` (atomico: di due
  avvii insieme ne passa uno), vale 1 minuto e il comando lo toglie quando finisce. File: `gui/app.py` (`d_start_auth`,
  `APP_VERSION`), `tests/test_accesso_apple.py` (la guardia non contiene il testo cercato; in sh: primo sì, secondo no, blocco
  vecchio di oltre 1 minuto superato). `tests/test_sicurezza.py` aggiornata nel commit successivo: ora le chiamate sono due,
  guardia e lancio, e l'Apple ID non sta in nessuna delle due righe di comando.
- **3.57.0: accesso Apple senza codice spiegato, un accesso alla volta, «Apple rifiuta l'accesso» nella scheda.** Simone: «sto
  rinnovando il codice icloud di Sofia ma non arriva il codice», «sistema iclouddr e icloud control». Dal 16/12 07:45 Apple
  risponde 503 («Service Temporarily Unavailable») all'avvio dell'accesso SRP di Sofia (gli altri tre entrano dallo stesso IP).
  Il «Rinnova» delle 09:12 (premuto due volte) ha avviato due `icloud --username`: la CLI di icloudpy ha preso il 503 per una
  password sbagliata, l'ha cancellata dal portachiavi del container ed è rimasta ferma su «Enter iCloud password», quindi
  Apple non ha mandato nessun codice. Ora:
  - `d_auth_state`/`d_auth_outcome`: due esiti nuovi. «password» se il comando chiede «Enter iCloud password» (manca la
    password: la GUI, l'app e il bot dicono di inserirla con «Aggiorna password», cioè `d_set_password`, invece di annunciare
    un codice); «unavailable» con il messaggio di iclouddr ≥ 0.4.7 (uscita 75), «Failed to initiate srp», un 5xx o «Service
    Unavailable»: «Apple al momento rifiuta l'accesso, riprova più tardi», nessun codice. In tutti e due i casi il comando
    viene chiuso (altrimenti resterebbe fermo sul prompt) e nessun messaggio Telegram «Apple invia il codice».
  - `d_start_auth` non avvia un secondo accesso se `icloud --username` gira già o se ne è partito uno da meno di 1 minuto
    (`/tmp/2fa.lock` nel container; lo usa anche il bot): ritorna False e GUI/app rispondono «c'è già un accesso in corso».
  - `d_set_password`: se Apple rifiuta il servizio la nuova password resta salvata (non ancora verificata) e il messaggio lo
    dice; prima sarebbe tornata quella di prima.
  - App iPhone: `POST /api/bridge/v1/persons/<nome>/auth` restituisce anche `state` (password, unavailable, running, valid,
    code, error), così l'app può chiedere la password.
  - Scheda della persona: «Apple rifiuta l'accesso dal …» (rosso) con la (i) che spiega tentativi, ultimo e prossimo, da
    `/config/accesso-apple.json` di iclouddr ≥ 0.4.7 (`apple_ko`).
  - Immagine dei container nuovi e versione attesa nel livello di sicurezza: iclouddr 0.4.7 (era rimasta 0.4.5).
  File: `gui/app.py`, `gui/devices.py`, `gui/templates/_user_card.html`, `gui/i18n_en.py`, `bot.sh`,
  `tests/test_accesso_apple.py` (nuovo: stati dai log sintetici vecchi e nuovi, chiusura del comando, guardia in sh, stato per
  l'app, scheda, `d_outcome` del bot con un docker finto).

## 2026-12-16
- **3.56.2 in produzione** (tag v3.56.2, `59939c0`, alle 11:40, immagine di GitHub Actions e `update_container icloud-control`,
  controllo 2FA a 0 prima). Verifica: `running` sulla revisione `59939c0`, `/healthz` ok, riepilogo `{3.56.2, 100, alto, 19 ok}`,
  nessun traceback. Contatori del giro Drive di Simone ogni 2 min dalle 11:41 alle 13:25: in ogni finestra di 10 min 4-6 MB
  inviati (soglia 100 KB), quindi mai «fermo». Il giro (iniziato alle 10:34) non era ancora finito alle 13:25: sta scaricando
  migliaia di file piccoli da `Documents/Codex/2026-12-16/*/work/*-env/lib/python3.9/site-packages` (sympy, torch: ambienti
  Python creati dentro iCloud Drive), 3.410 file in 4 ore; anche `Documents/Codex/2026-12-14` c'è. Proposta a Simone: aggiungere
  `Documents/Codex` alle cartelle ignorate, come `Documents/Claude`.
- **3.56.2: l'autoheal non riavvia più un giro lento ma vivo.** Simone: «devi controllare bene iCloud DR, soprattutto quello
  di Simone, perché vedo che fa parecchi riavvii, si ferma». La regola «giro fermo» (meno di 1 s di CPU e meno di 5 MB ricevuti
  in 10 min) ha riavviato iclouddr-sdimambro il 14/12 alle 16:39, 17:00 e 17:35 e il 16/12 alle 09:57, 10:13 e 10:33, poi
  alle 11:02 si è sospesa per 6 ore. Il giro non era appeso: elencava le cartelle di Drive, una richiesta ogni 1-2 s con Apple
  lenta (connessione verso Apple viva, ultimi invii e ricezioni di 1-3 s prima; alle 11:35, in 60 s, +56 KB ricevuti e +97 KB
  inviati), con 0,6-1,0 s di CPU e 0,2-3,8 MB ricevuti in 10 min. Ogni riavvio rifaceva l'elenco da zero: l'ultimo «Drive
  synced» era delle 08:06. Ora `ah_counters` legge anche i byte inviati da eth0 e il giro è «fermo» solo se, oltre a CPU e
  ricezione, ha inviato meno di 100 KB in 10 min (`AH_IDLE_TX`): un giro appeso su una connessione morta manda solo qualche ACK
  (il caso del 5/11, ~1 KB/s di keep-alive in arrivo, resta coperto), uno che elenca manda ~1 MB. Il motivo del riavvio ora dice
  anche i KB inviati. Limite delle 4 ore invariato. File: `gui/app.py` (`ah_counters`, `ah_check`, `APP_VERSION`),
  `tests/test_autoheal.py` (nuovo: lettura di /proc/net/dev e cinque giri sintetici), `README.md`.
- **3.56.1 in produzione** (Simone: «Sì, pubblica»): prima la 3.56.0 (tag v3.56.0, `5387ada`, alle 07:50), poi la 3.56.1 (tag
  v3.56.1, `2721aa9`, alle 07:57), entrambe con l'immagine di GitHub Actions e `update_container icloud-control`, controllo 2FA a
  0 prima; iclouddr 0.4.6 già sui 4 container. Verifica: `running` sulla revisione `2721aa9`, `/healthz` ok, riepilogo
  `{3.56.1, 100, alto, 19 ok}`, nessun traceback. Dati veri nella scheda: iCloud di Simone, Maria e Daniela 74% di 2 TB (piano
  di famiglia), Gmail di Simone 0%, Gmail di Sofia 100% (rosso), Outlook di Sofia 0%, iCloud di Sofia «non letto: serve la
  sessione Apple valida». Campanella: un solo avviso di spazio, «Spazio Gmail di Sofia pieno» (rosso). README: sezione «Spazio
  nel cloud (dalla 3.56)».
- **3.56.1: un ID Apple in più della stessa persona non sembra più un doppione.** Con i dati veri, nella (i) di iCloud
  «Daniela» compariva due volte: Daniela ha nel piano di famiglia il suo ID Apple e uno di lavoro (73,9 e 90,3 GB), e Apple
  manda per entrambi lo stesso nome. Ora un nome già visto (anche quello della persona della scheda) diventa «Daniela (altro ID
  Apple)». «Famiglia» è l'ID Apple di famiglia (0,9 GB). File: `gui/app.py` (`cloud_rows`, `APP_VERSION`), `gui/i18n_en.py`,
  `tests/test_spazio_cloud.py` (nuova prova con due nomi ripetuti).
- **3.56.0: spazio nel cloud nella scheda della persona.** Simone: «integra in icloud control
  lo stato di occupazione dei vari servizi icloud drive, gdrive, onedrive» (Google aveva scritto a Sofia «Spazio di
  archiviazione di Gmail in uso: 78%»). Nella scheda, sotto «Spazio sul NAS», la sezione «Spazio nel cloud»: una barra per
  servizio con percentuale (verde, gialla dall'85% o se il servizio dice «quasi pieno», rossa dal 95% o se è pieno), segmenti per
  tipo e legenda; dietro la (i) usato/totale/libero, la ripartizione e l'ora della lettura. iCloud: Foto e video, iCloud Drive e
  documenti, Backup, Posta, Messaggi della persona più «Altri della famiglia» se il piano è condiviso, con l'uso di ogni
  familiare nella (i); se non è ancora letto, la riga dice perché (sessione Apple scaduta o in attesa del giro). Google: spazio
  unico per Gmail, Drive e Foto (Drive, Cestino, Gmail e Google Foto). OneDrive: OneDrive e Cestino. Posta IMAP con quota.
  Avviso nella campanella (stessa logica: c'è da fare qualcosa, liberare o cambiare piano) dal 90% o con «quasi pieno», rosso
  dal 98% o pieno; il piano iCloud condiviso dà un solo avviso «iCloud della famiglia» invece di uno per persona; la
  percentuale sta nella nota, così la presa visione non si riapre a ogni lettura. I dati li scrive iclouddr 0.4.6 in
  `pim-status.json` (`spazio` e `accounts[id].spazio`): con iclouddr 0.4.5 la sezione mostra solo «iCloud: si legge al prossimo
  giro». File: `gui/app.py` (`SPACE_*`, `space_level`, `space_items`, `cloud_rows`, `drive_view`, `collect_alerts`,
  `APP_VERSION` 3.56.0), `gui/templates/_user_card.html`, `gui/i18n_en.py`, `tests/test_spazio_cloud.py` (nuovo, 6 prove su
  dati sintetici: righe e ripartizione, soglie, iCloud non letto, errore di lettura nella (i), HTML della scheda, avvisi con il
  piano di famiglia una volta sola). Prove nell'immagine: 171, restano solo gli 8 errori di sempre di `test_parsers` e
  `test_sync` (date). Anteprima statica della scheda (dati sintetici, italiano e inglese, larghezza telefono) nel browser
  integrato: barre, percentuali e legende a posto. Dati veri letti in sola lettura dai container con il modulo nuovo: Gmail di
  Sofia 15,0 GB su 15,0 GB (Google: 16.106.355.372 byte usati su 16.106.127.360, pieno), Outlook di Sofia 4,6 GB su 1,1 TB,
  Gmail di Simone 0,4 GB su 431 GB, iCloud di Simone 74% di 2 TB (famiglia compresa).

## 2026-12-14
- **3.55.0 in produzione** (Simone: «Sì, pubblica»): tag v3.55.0 (`5e3bbf8`), immagine di GitHub Actions, `update_container
  icloud-control` con il controllo 2FA a 0 prima. Verifica alle 09:06: `running` sulla revisione `5e3bbf8`, `/healthz` ok,
  riepilogo `{3.55.0, 100, alto, 19 ok}`, nessun traceback. Anteprima provata con curl e un dispositivo di prova (poi
  revocato): una foto di Simone «solo su Unraid» → 200 `image/png`, `/etc/passwd` → 404, senza token → 401, un messaggio di
  posta → 200 testo con From e Subject; tutte nel registro del bridge (`allinea-anteprima`). Da sistemare alla prossima
  versione: la posta esce con `charset=utf-8` ripetuto nel Content-Type (innocuo). README › Confronto e
  `docs/bridge-api.md` (`GET /allinea/file`) aggiornati. App iPhone build 15 caricata su TestFlight.
- **3.55.0, ritocco della posta in anteprima** (dopo la prova nel simulatore: «il pacco arriva domani .»): i tag in linea
  (`<b>`, `<a>`, `<span>`…) si tolgono senza lasciare spazi e le righe non iniziano più con uno spazio. Prova aggiornata in
  `tests/test_allinea_anteprima.py`; prove nell'immagine: 165, ok tranne le 8 già note. Commit locale, non pubblicata.
- **3.55.0 — anteprima degli elementi del Confronto e indice ripulito dopo lo spostamento** (Simone, 14/12/2026, dalla
  schermata «Solo su Unraid» dell'app: «manca un visualizzatore anteprima veloce per capire ad esempio di che foto si tratta»).
  - Nuovo `GET /api/bridge/v1/allinea/file?persona=&ambito=&path=` (o `?cestino=<id>`) per Quick Look nell'app: legge
    solo un file che il Confronto mostra a quella persona (solo su Unraid o diverso, `Engine.preview_path`) o che sta nel
    suo cestino (`preview_trash`); niente collegamenti simbolici, al massimo 200 MB, `Cache-Control: no-store`, ogni
    anteprima nel registro del bridge (`allinea-anteprima`). La posta arriva come testo semplice (`mail_preview`:
    intestazioni, testo, nomi degli allegati; l'HTML diventa testo, così niente immagini remote né pixel di tracciamento).
  - Dopo «Sposta nel cestino» i file spostati escono subito dall'indice di ricerca (`AllineaCtx.forget`). Prima restavano
    fino alla scansione successiva e il Confronto li rimostrava come «solo su Unraid, manca da 0 giri su 2»: è quello che
    mostrava la schermata delle 08:33, con le 707 foto `__original__` che Simone aveva già spostato alle 08:00.
  - File: `gui/allinea.py`, `gui/app.py` (3.55.0, `forget`), `gui/devices.py` (endpoint), nuovo
    `tests/test_allinea_anteprima.py` (elementi mostrati e non, `/etc/passwd` e `..`, link simbolico, cestino e ripristino,
    indice ripulito e indice bloccato che non ferma lo spostamento, posta HTML → testo, endpoint: persona di altri 403,
    ambito sbagliato 400, file non mostrato 404, cestino solo delle proprie persone, posta in text/plain). Prove
    nell'immagine: 165, ok tranne le 8 già note di `test_parsers`/`test_sync` (date delle spedizioni). Commit locale, non
    pubblicata.
- **3.54.3 e 3.54.4 in produzione** (Simone: «Sì, pubblica»): tag v3.54.3 (`5c05b59`) e v3.54.4 (`fe9a8b0`), immagine di
  GitHub Actions, `update_container icloud-control` con il controllo 2FA a 0 prima. Verifica alle 07:27: `running` su
  `icc-docker`, revisione `fe9a8b0`, `/healthz` ok, niente socket, nessun traceback né blocco inatteso nel proxy, riepilogo
  `{3.54.4, 100, alto, 19 ok}`; `al_compare_after()` nel container: 3,1 s.
- **3.54.4: «Sposta nel cestino» dall'app non finisce più in «Server non raggiungibile».** Simone il 14/12 alle 07:13 ha
  spostato 865 file di iCloud Drive (registro del bridge: «865 spostati»), ma il server ha risposto solo alle 07:14:30 perché
  dopo l'azione rifaceva tutto il confronto (di solito 2-3 s, quella volta ~48 s); l'app, che aspetta 60 s e poi riprova
  sull'indirizzo di casa, ha mostrato l'errore e il Confronto vecchio («Pronti per il cestino 865»), così sembrava che non
  cestinasse. Ora `al_compare_after()` rifà il confronto in un thread e la risposta lo aspetta al più 10 s (poi finisce in
  background), per l'app (`/v1/allinea/esegui`, `/ripristina`) e per il web (`/allinea/api/esegui`, `/ripristina`). File:
  `gui/app.py`, `gui/devices.py`, `tests/test_allinea_attesa.py` (nuovo: confronto lento di 1,5 s con attesa 0,2 s → risposta
  sotto il secondo e cache aggiornata dopo; confronto veloce → aggiornato subito). Gli 865 (449 `Documents/Home`, 394
  `Procreate Brushes`, 6 `iFarmaci/backup`, 16 sparsi) sono nel cestino di Allinea per 30 giorni.
- **3.54.3: tolto l'avviso «✅ il collegamento Google funziona ancora dopo 8 giorni»** (Simone, sull'email per Sofia: «questo
  tipo di avviso non mi serve»). Era una conferma una tantum per ogni account Google collegato con OAuth (serviva a vedere
  che l'app «In produzione» non scade a 7 giorni come in «Test»). Restano gli avvisi su cui fare qualcosa: account da
  ricollegare, sincronizzazione ferma da 6 ore, segreto Microsoft in scadenza. File: `gui/app.py` (`oauth_check`,
  `APP_VERSION`), `tests/test_oauth_link.py` (ora si aspetta 0 avvisi «8 giorni»), README (sezione Avvisi).

## 2026-12-11
- **3.54.1 e 3.54.2 in produzione** (Simone: «Sì, pubblica»): tag v3.54.1 (`00f8309`) e v3.54.2 (`aa2c726`), immagini di
  GitHub Actions, `update_container icloud-control` con il controllo 2FA a 0 prima. Verifica alle 16:37: container `running`
  su `icc-docker`, revisione `aa2c726`, `/healthz` ok, niente socket nel container, nessun traceback, nessun blocco inatteso
  nel proxy; riepilogo per Homepage `{versione 3.54.2, punteggio 100, alto, 19 ok, 0 attenzione, 0 problemi}` e carta
  iclouddr `{0.4.5, 100, alto, 5 ok}` (con la 3.54.1 era 97: vedi la voce della 3.54.2). Il rinnovo di Maria fatto con la
  3.54.0 era riuscito nonostante il 500: sessione sostituita, container ripartito alle 16:26, nessun accesso fallito dopo.
- **3.54.2: livello di sicurezza di nuovo 100 con iclouddr 0.4.5.** Dopo la 0.4.5 il riepilogo dava 97 (18 ok, 1 attenzione):
  il controllo «Immagine aggiornata» segnava come vecchio ogni container diverso dall'immagine attesa, anche se più nuovo, e
  l'attesa era fissata a `iclouddr:0.4.4`. Ora conta solo chi è indietro (confronto di versione con `_ver`; un tag mancante
  resta da aggiornare) e `ICLOUDDR_DEFAULT_IMAGE` (immagine dei container nuovi e versione attesa) è `iclouddr:0.4.5`. File:
  `gui/posture.py`, `gui/app.py` (`ICLOUDDR_DEFAULT_IMAGE`, `APP_VERSION`), `tests/test_posture.py`
  (`test_iclouddr_piu_nuovo_va_bene`: 0.4.10 ok, 0.4.3 e senza tag attenzione).
- **3.54.1: il codice 2FA di un container Drive non dà più «Internal Server Error».** Rinnovando la sessione Apple di Maria
  (Simone: «Sì, rinnovala»), il codice è stato accettato, la sessione sostituita e il container riavviato, ma la pagina ha
  risposto 500: in `u_code` la riga `rc, out, _ = dexec(...)` rendeva `_` (la traduzione) una variabile locale di tutta la
  funzione, quindi ogni messaggio dopo l'invio del codice andava in errore (`TypeError: 'str' object is not callable`; con
  un codice di lunghezza sbagliata o senza accesso in corso sarebbe stato `UnboundLocalError`). Ora `_e`. File:
  `gui/app.py` (riga in `u_code`, `APP_VERSION`), `tests/test_traduzioni.py` (nuovo: nessuna funzione di `gui/` che assegna
  `_` e chiama `_()`, controllo sull'albero sintattico; `u_code` con codice accettato → `d_finish`, riavvio, «rinnovata»;
  esito non confermato → nessun riavvio). Prove nell'immagine 3.54.0 con il codice nuovo montato: 3/3 nuove OK, e le stesse
  fanno fallire l'`app.py` di prima (2 TypeError + 1 «app.py:u_code»); suite completa 153 prove, restano gli 8 fallimenti già
  presenti prima (`test_parsers`/`test_sync` delle spedizioni, legati alle date).

## 2026-12-07
- **3.54.0 in produzione con i passi 2 e 3 (dalle 10:10): Docker solo dal proxy, mount per persona, limiti; livello di sicurezza
  100/100 «alto»** (prima 95 «medio»). Sul NAS (backup `my-icloud-control.xml.bak-20261207-passo2` e `-passo3`): al posto di
  `/mnt/user/appdata` → `/appdata` quattro mount `/mnt/user/appdata/iclouddr-<persona>` → `/appdata/iclouddr-<persona>`;
  `--memory=1g --pids-limit=512 --security-opt=no-new-privileges:true --cap-drop=ALL --cap-add=CHOWN --cap-add=DAC_OVERRIDE
  --cap-add=FOWNER`; rete `icc-docker` (172.23.0.0/16, dentro `TRUSTED_PROXIES`), porta 8787 sempre pubblicata, niente socket,
  `DOCKER_HOST=tcp://icloud-control-socket-proxy:2375`; container `icloud-control-socket-proxy` dal modello del repo, nella
  lista di avvio prima di icloud-control. Correzione del modello del proxy: `docker logs` legge il container per nome e poi
  chiede i log **per ID**, che erano rifiutati (403 nel log del proxy, log vuoti nell'app): nuova regola
  `GET containers/<ID a 64 cifre>/logs` (gli ID non si possono elencare dal proxy). Prove in produzione, dall'interno di
  icloud-control: version, inspect di iclouddr e di sé, log (2434 righe come dall'host), exec, exec `-i` con stdin su iclouddr
  e su Immich_PostgreSQL (`psql`), exec su Immich, start; rifiutati con 403 `docker run`, exec e inspect di Vaultwarden,
  `docker ps`, `docker image ls`, stop di un altro container. Lettura di `pim-accounts.json` dei 4 container, scrittura e chown
  99:100 in `/documents` e `/photos`; healthz 200; 2FA 0 prima di ogni riavvio. File: `unraid/my-icloud-control-socket-proxy.xml`,
  `README.md` (installazione irrobustita).
- **3.54.0: Docker solo attraverso un proxy del socket, mount stretti e limiti nel livello di sicurezza, persona nuova senza
  «docker run» quando c'è il proxy** (passi 2 e 3 del piano RepoCasa `docs/sicurezza/sessioni/icloud-control-socket-root.md`;
  Simone: «procedi con tutto»). Nuovo modello `unraid/my-icloud-control-socket-proxy.xml`: `wollomatic/socket-proxy:1.14.0`
  sulla rete `icc-docker` senza porte, socket in sola lettura, utente 65534:281, file system in sola lettura, nessuna
  capability; lascia passare solo exec, log, inspect e riavvio dei container `iclouddr-*`, exec su Immich e Immich_PostgreSQL,
  `_ping` e `version`, e accetta connessioni solo dal container `icloud-control`. Con `DOCKER_HOST=tcp://…` iCloud Control
  non crea più container: «Aggiungi persona» scrive il modello Unraid (ora con `APPLE_ID`, `PERSONA` e `ICLOUD_IGNORE`, così
  iclouddr genera `config.yaml` da solo) e dice di creare il container da Unraid e di aggiungere il suo mount appdata; senza
  proxy resta il `docker run` di prima, con le stesse tre variabili. I modelli si scrivono solo per nomi `iclouddr-…` e chiavi
  valide (`tpl_path`, `tpl_set`). Le destinazioni deducono l'appdata dai mount `/config` dei container quando iCloud Control
  ne vede solo le sottocartelle. Livello di sicurezza, «Privilegi del container»: rischio con il socket montato o con un proxy
  che non filtra (`docker image ls` deve rispondere 403), attenzione con mount larghi (`/mnt/user`, `/mnt/user/appdata`, `/boot`
  …), senza limite di memoria, senza `no-new-privileges` o senza `--cap-drop=ALL`, ok con tutto a posto. File: `gui/app.py`,
  `gui/posture.py`, `gui/i18n_en.py`, `tests/test_posture.py`, `tests/test_proxy.py` (nuovo),
  `unraid/my-icloud-control-socket-proxy.xml` (nuovo). Prove: 150 nell'immagine, fallite solo le 8 di sempre (fusi orari).
- **3.53.0: gunicorn, Content Security Policy con nonce, IP del client solo dai proxy di casa, cookie Secure in HTTPS**
  (passo 1 del piano RepoCasa `docs/sicurezza/sessioni/icloud-control-socket-root.md`; Simone: «procedi con tutto»).
  Server: `gunicorn -c gui/gunicorn.conf.py app:app` (pacchetto `py3-gunicorn` di Alpine, un processo `gthread` con 32 thread:
  cache e stato restano in un solo processo); i 10 lavori in background stanno in `start_background()`, avviata una volta
  dall'hook `post_worker_init` (con `python3 app.py` dal blocco `__main__`); `GUI_DEV_SERVER=1` torna al server di Flask.
  CSP sulle pagine HTML: `script-src 'self' 'nonce-…'` (più MapKit JS di Apple), niente `unsafe-inline` per gli script,
  `object-src 'none'`, `base-uri 'self'`, `report-uri /csp-report` (le violazioni finiscono nel log come «csp: bloccato …»).
  I 36 handler negli attributi (onsubmit/onclick confirm, onchange submit, onerror delle miniature, oninput) sono diventati
  attributi `data-*` gestiti da `static/ui.js`; nonce su tutti gli `<script>` dei template. `_ip()` crede a CF-Connecting-IP
  solo da `TRUSTED_PROXIES` (predefinito 172.16.0.0/12 e 127.0.0.1: cloudflared è un container); il login conta i tentativi
  falliti anche per nome utente (10 in 10 minuti da qualunque indirizzo). Cookie di sessione, tema e lingua `Secure` quando la
  richiesta arriva in HTTPS (gunicorn crede a X-Forwarded-Proto solo dai proxy di casa). Livello di sicurezza: «header»
  controlla anche la CSP. File: `Dockerfile`, `entrypoint.sh`, `gui/gunicorn.conf.py` (nuovo), `gui/static/ui.js` (nuovo),
  `gui/app.py`, `gui/devices.py`, `gui/posture.py`, 20 template, `tests/test_csp.py` (nuovo). Prove: 144 nell'immagine, fallite
  solo le 8 di sempre; anteprima sotto gunicorn con dati sintetici (Docker sul Mac): 23 pagine senza violazioni della CSP né
  errori 500, FullCalendar e Leaflet caricati, conferme, invio automatico, mostra/nascondi, ripiego delle miniature e cambio di
  tipo dell'account provati nel browser; uno script e un onerror iniettati apposta vengono bloccati e segnalati nel log.
- **3.52.0 (in produzione dalle 09:35, tag v3.52.0, insieme a iclouddr 0.4.4): i punti 4, 5 e 7 della verifica del 7/12 nel livello di sicurezza, e il punto 4 corretto** (Simone dalla sessione
  Smart Home: «implementare security posture in icloud control + iclouddr»). Punto 4: i permessi di un profilo «Utente»
  seguono l'etichetta della sua persona, e prima poteva rinominarla come un'altra e vederne posta, file e foto. Ora
  `_new_label()` in `u_settings` lascia cambiare l'etichetta solo a un amministratore e rifiuta un nome già usato da un'altra
  persona; il campo è in sola lettura per gli altri. Nuovo controllo «Ogni profilo vede solo la propria persona» (peso 3). Punto
  5: «Privilegi del container» passa da attenzione a **rischio** (root con il socket Docker in scrittura), con le cartelle in
  scrittura e il limite di memoria letti dal `docker inspect` di sé; il proxy del socket resta da decidere con Simone (container
  nuovo). Punto 7: nuovo controllo «Nomi di file che restano nella cartella» per iclouddr, ok da iclouddr 0.4.4; immagine
  attesa 0.4.4. Il riepilogo per Homepage accetta `?ambito=iclouddr` (stesso contratto, solo i controlli dei container
  iclouddr; `versione` = la più vecchia fra i container); `posture.riassunto()` calcola punteggio e livello di un sottoinsieme.
  File: `gui/posture.py`, `gui/app.py`, `gui/templates/_person_manage.html`, `gui/i18n_en.py`, `tests/test_posture.py`,
  `tests/test_riepilogo.py`. Prove: 136 nell'immagine, fallite solo le 8 di sempre (fusi orari in test_parsers e test_sync); nuove `test_punti_4_5_7_della_verifica`, `test_riassunto_per_area`, `test_ambito_iclouddr`, `test_etichetta_solo_admin`.
- **3.50.0–3.51.1 in produzione** (ok di Simone: «Sì, pubblica»). Template Unraid con
  `--env-file=/boot/config/secrets/posture-icloudcontrol.env` (copia `my-icloud-control.xml.bak-20261207-posture` e
  `templates-backup-20261207`); revisione `50cf0eb`, `/healthz` 200; `curl` col token → `{"app":"iCloud Control",
  "attenzione":2,"livello":"alto","ok":15,"problemi":0,"punteggio":96,…,"versione":"3.51.1"}`, senza token e con token
  sbagliato 401. Pagina Avvisi vera (client di prova come `sdimambro`): campanella gialla, «Gmail di Sofia: 1 file troppo
  grandi da scaricare» con nome, «Il mio Drive», 12/03/2021 07:59 e dimensione «non indicata». Prima della 0.4.3 l'avviso
  vecchio (senza dettagli) era già stato preso in visione da Simone alle 09:06 dalla GUI. README: sezioni «Campanella e
  avvisi» e riepilogo per Homepage.
- **3.51.1: numero dei file nel titolo dell'avviso e dimensione «non indicata».** Prima prova in produzione della 3.51.0
  (Drive di Sofia con iclouddr 0.4.3, giro delle 09:17: 71 file, 1 avviso): il titolo diceva «Gmail di Sofia:  file troppo
  grandi da scaricare» perché `tr()` scartava i parametri numerici; e la dimensione era «—», perché Google non dà `size` (né
  `quotaBytesUsed`) per i suoi documenti nativi, qui una Presentazione. Ora `tr()` converte anche i numeri e, senza dimensione,
  la colonna dice «non indicata» con la spiegazione dietro la (i). File: `gui/app.py`, `gui/templates/alerts.html`,
  `gui/i18n_en.py`, `tests/test_avvisi.py` (controlla anche il titolo con il numero). Nota di pubblicazione: con due tag spinti
  insieme (v3.50.0 e v3.51.0) la build del tag più vecchio è finita per ultima e ha riportato `:latest` alla 3.50.0; rilanciata
  la build di `main`. D'ora in poi si spinge solo il tag dell'ultima versione.
- **3.51.0: `GET /api/sicurezza/riepilogo` per la sezione «Sicurezza» di Homepage** (richiesta di Simone dalla sessione
  Smart Home: «fai una sezione che raccoglie le security posture di vari servizi (icloud control, unraid, wellness. ecc...) in
  basso per rendermi conto della situazione»; contratto in RepoCasa `docs/sicurezza/riepilogo-homepage.md`). Token dedicato
  `POSTURE_TOKEN` nell'header `Authorization: Bearer`, letto da `--env-file=/boot/config/secrets/posture-icloudcontrol.env`:
  variabile vuota → 404, token sbagliato o assente → 401 con confronto a tempo costante, e conta come tentativo fallito nello
  stesso limitatore del login (10 in 10 minuti → 429). Risposta `{app, versione, punteggio, livello, ok, attenzione, problemi,
  quando}` con `Cache-Control: no-store`, dallo stesso `posture()` di `/admin/sicurezza.json` nella stessa richiesta: solo
  numeri, nessun titolo o dettaglio. Il token apre solo questo endpoint. Nuova costante `APP_VERSION`, controllata da una prova
  contro la prima voce di questo changelog. File: `gui/app.py`, `tests/test_riepilogo.py` (nuovo). Prove: 4 nuove OK (404 senza
  token; 401 senza header, con token sbagliato e senza «Bearer», tre tentativi contati, nessun cookie; risposta con le sole otto
  chiavi e stessi punteggio, livello e conteggi di `posture()`; `/admin/sicurezza.json` resta chiuso col token; versione).
  Pubblicata il 7/12/2026 con la 3.51.1.
- **3.50.0: campanella dello stato di salute e avvisi con presa visione** (Simone: «fai in modo che ci sia in alto vicino
  all'icona "Esci" lo stato di salute icona a forma di campanella: verde se tutto ok, giallo se ci sono dei warning, rosso per
  problemi seri. e dammi modo di gestire gli alerts facendo acknoledge degli stessi»). Accanto a «Esci» una campanella verde,
  gialla o rossa con il numero degli avvisi aperti; porta alla pagina `/avvisi`. Ogni avviso ha «Presa visione» (e «Presa
  visione di tutti»); chi l'ha presa e quando resta in fondo, sotto «Presi visione», con «Riapri». Un avviso preso in visione
  torna aperto da solo se cambia (un file in più, un errore diverso, da giallo a rosso); la presa visione di un avviso sparito
  si cancella dopo un giorno. Avvisi raccolti al massimo una volta al minuto da ciò che iCloud Control già legge: container
  mancante o fermo (rosso), controllo di salute Docker fallito (giallo), sessione Apple a 3 giorni (giallo) o scaduta (rosso),
  note e promemoria non aggiornati (rosso), account da ricollegare (rosso), servizio di un account che non si sincronizza
  (rosso), file di Google Drive troppo grandi da esportare (giallo, con nome, percorso nel Drive, data di creazione, dimensione,
  link a Google e data di modifica dietro la (i)), segreto Microsoft a 30 giorni (giallo) o scaduto (rosso). L'errore
  «too large to be exported» di iclouddr ≤ 0.4.2 diventa già giallo; i dettagli dei file arrivano con iclouddr 0.4.3. I testi
  si traducono quando si mostrano (lingua di chi guarda). Gli amministratori vedono tutto, gli altri profili solo la propria
  persona. Bollino giallo «avviso» anche sulla scheda dell'account e nel riepilogo della persona. Immagine attesa iclouddr
  0.4.3. File: `gui/alerts.py` (nuovo: impronta, presa visione, colore), `gui/app.py` (`collect_alerts`, `/avvisi`,
  `/avvisi/presa-visione`, `/avvisi/riapri`, `bell` nel contesto, campo `warn` degli account), `gui/templates/alerts.html`
  (nuovo), `base.html` (campanella), `_person_manage.html`, `_user_card.html`, `gui/ui.py` (icona `external`),
  `gui/i18n_en.py`, `tests/test_avvisi.py` (nuovo). Prove: 128 nell'immagine, le 3 nuove OK (colore e presa visione, scadenza
  dopo un giorno, raccolta da un `pim-status.json` sintetico, pagina, presa visione e riapertura con il client di prova); restano
  gli 8 errori di `test_parsers`/`test_sync` già presenti sulla 3.49.0. Anteprima nel browser integrato con dati sintetici
  (rosso → giallo → verde con le prese visione, italiano e inglese, telefono in tema scuro con la tabella a schede).
  Pubblicata il 7/12/2026 con la 3.51.1.

## 2026-12-06
- **3.49.0: si può eliminare il profilo `admin`** (Simone: «admin lo devo eliminare da icloud control … ti sei dimenticato di
  mettere l'opzione per eliminare gli utenti»). Il pulsante «Elimina profilo» c'era per tutti tranne `admin`, che il codice
  proteggeva e ricreava a ogni avvio. Ora si elimina ogni profilo tranne quello con cui si è entrati e l'ultimo amministratore;
  `bootstrap` ricrea `admin` solo se non resta nessun amministratore, e `GUI_RESET_PASSWORD` lo ricrea come accesso d'emergenza.
  File: `gui/accounts.py` (`remove`, `bootstrap`), `gui/app.py` (azione `delete`, campo `deletable` delle righe),
  `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `tests/test_sicurezza.py` (`test_elimina_admin_se_resta_un_amministratore`),
  README. Prova: test nell'immagine `latest` su Unraid, 124 test, nuovo test OK; gli 8 falliti (parser e sincronizzazione delle
  spedizioni) falliscono uguali sul codice della 3.48.0.

## 2026-12-05
- **3.48.0: protezione CSRF e header di sicurezza** (Simone: «CSRF non è corretto come anche gli header di sicurezza anti
  incorniciamento nosniff», proposta approvata con «Sì, procedi»). Punti dell'audit del 5/12 rimasti aperti.
  - `gui/app.py`: `csrf_origine()` (before_request) rifiuta con 403 ogni POST/PUT/PATCH/DELETE il cui `Origin` (o, se manca,
    `Referer`) non ha lo stesso host:porta della richiesta, e `Origin: null`; senza né Origin né Referer passa (non è un
    browser e non ha il cookie di nessuno). Scelto il controllo dell'origine invece di un token nei 105 moduli e nei fetch:
    copre tutto senza toccare le pagine. `CSRF_PROTEZIONE=True` per il livello di sicurezza.
  - `header_sicurezza()` (after_request): `X-Frame-Options: SAMEORIGIN` e `frame-ancestors 'self'` (aggiunto anche alle CSP
    già presenti delle anteprime), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`.
    SAMEORIGIN e non DENY: le anteprime di PDF e mail sono cornici di iCloud Control stesso.
  - `gui/posture.py`: testo del controllo CSRF; `gui/i18n_en.py`: messaggio del 403.
  - App iPhone (`/api/bridge`) e Wallet (`/v1`) sono app WSGI montate davanti a Flask: non passano dal controllo.
  - Prove: `test_csrf_origine_e_header` (altro sito, `null`, Referer esterno, host simile, porta diversa → 403; stesso
    indirizzo pubblico, IP di casa con porta, nessuna intestazione → OK; header presenti); suite nell'immagine OK tranne
    `test_sync` (già noto); prova end-to-end su Unraid con copia dello stato: controlli «header» e «csrf» ok (91, alto),
    POST da altro sito 403, moduli e fetch JSON dallo stesso indirizzo OK, tutte le pagine 200.
- **3.47.4: iclouddr 0.4.2 come immagine attesa.** `ICLOUDDR_DEFAULT_IMAGE` (container nuovi e controllo «Immagine
  aggiornata» del livello di sicurezza) passa a `ghcr.io/sidimam/iclouddr:0.4.2`, la versione che legge calendari e contatti
  di Gmail con le API in sola lettura (CalDAV/CardDAV di Google vogliono la scrittura). I 4 container iclouddr sono già su
  0.4.2. File: `gui/app.py`, `tests/test_posture.py`. Prova: `test_posture.py` nell'immagine.
- **3.47.3: conferma del collegamento iPhone, «Rinnova accesso Apple», niente errori vecchi dopo un nuovo collegamento,
  controllo degli ID client.** Proposta approvata da Simone («Sì, procedi»).
  - `gui/devices.py`: `ENROLL_CONFIRM = True`. L'app iPhone dalla build 13 chiede sempre conferma prima di usare un link o un
    QR di collegamento e mostra il server: il controllo «Collegamento di un iPhone confermato» del livello di sicurezza passa
    a «ok» (`gui/posture.py`, testo con «app dalla build 13»).
  - «Riautentica» → **«Rinnova accesso Apple»** come nell'app iPhone: pulsante e (i) in `_person_manage.html`, messaggi di
    `app.py`, traduzioni in `i18n_en.py` («Renew Apple access»), README.
  - Errori di un giro finito prima dell'ultimo collegamento OAuth: `oauth_link.fresh_status()` confronta `error_when` di
    iclouddr con `connected_at`; la scheda dell'account mostra «in attesa» e «Collegato di nuovo: in attesa del primo giro»
    invece di «errore», e gli avvisi delle 6 ore (`oauth_check`) non contano quegli errori. Caso del 5/12: Gmail e Outlook di
    Sofia restavano «errore» dopo il consenso.
  - `oauth_link.check_client()` in `/admin/oauth`: rifiuta un ID di Google nel blocco Microsoft e viceversa, un ID Microsoft
    che non è un GUID, un ID Google senza `.apps.googleusercontent.com`, un segreto `GOCSPX-` nei campi Microsoft e il
    «Secret ID» al posto del «Value» (caso del 5/12: ID e segreto di Google incollati nel blocco Microsoft).
  - `docs/oauth-registrazione.md`: intoppi della registrazione Microsoft del 5/12 (ospite nella directory di un'azienda, 53003,
    AADSTS50020/50058, Chrome in incognito, carte prepagate rifiutate, signup.azure.com).
  - Prove: `tests/test_oauth_link.py` con ID finti nella forma vera, `test_id_e_segreti_del_fornitore_giusto`,
    `test_errori_prima_del_collegamento_non_contano`, `test_niente_avviso_per_errori_di_prima_del_collegamento`; suite
    nell'immagine tutta OK tranne `test_sync` (fallimento già noto); prova end-to-end su Unraid con copia dello stato:
    collegamento confermato «ok», pulsante nuovo, ID Google nel blocco Microsoft rifiutato, pagine 200, inglese.
- **3.47.2: `/privacy` senza il menu per chi non è entrato.** In produzione la 3.47.1 mostrava a un visitatore anonimo la
  barra con Riepilogo, Files… (i link portavano al login, nessun dato) e caricava `_cleanup.html`. `base.html`: `privacy`
  come `login`/`recover`. Prova: `test_privacy_pubblica` controlla anche che il menu non ci sia; suite nell'immagine.
- **3.47.1: informativa sulla privacy pubblica in `/privacy`** (Simone: «si aggiungi la pagina di privacy»). Google non
  lascia pubblicare l'app OAuth «In produzione» senza home page e link alle norme sulla privacy, su un dominio autorizzato.
  Nuovo `gui/templates/privacy.html` e route `privacy` in `LOGIN_FREE`: testo fisso, nessun dato dell'installazione (né
  nomi, né indirizzi, né account). Dice che cosa si legge (solo in lettura, solo account collegati dalla persona), dove va
  (copia sul server di casa, token leggibili solo dal servizio, niente terzi, pubblicità o addestramento di IA), la frase
  di Uso limitato delle norme di Google, come revocare (Scollega, Google, Microsoft). Italiano e inglese, scelta con `/prefs`.
  Guida `docs/oauth-registrazione.md`: Branding (home page, privacy, dominio autorizzato `manieridimambro.it`, niente logo),
  ambiti Gmail/Drive da aggiungere a mano se non compaiono, URI di ritorno sotto «reindirizzamento» e senza barra finale,
  registrazione una volta sola per la famiglia. README aggiornato.
  - **Prove**: `test_sicurezza.TestProfili.test_privacy_pubblica` (200 senza login, inglese col cookie della lingua,
    `/account` resta 302); suite intera nell'immagine: tutto a posto salvo `test_sync`, che falliva già prima.
- **3.47.0: livello di sicurezza, riepilogo degli avvisi del Confronto, passi OAuth dietro la (i), One Drive e Google Drive
  separati** (richieste di Simone del 5/12).
  - **Livello di sicurezza** («nelle impostazioni introduci un indicatore di livello di posture security dell'impianto»).
    - Nuovo `gui/posture.py`. Da controlli sullo stato vero calcola punteggio 0–100, livello (alto da 90, medio da 65,
      basso con un rischio grave) e punteggio per area: iCloud Control, iclouddr, app iPhone.
    - Fatti raccolti da `posture_facts()` in `gui/app.py`, mai scritti a mano:
      - profili, secondo fattore degli admin, Pocket ID;
      - prova che `sh()` rifiuta le stringhe;
      - cookie;
      - header di una risposta passata dagli `after_request`;
      - CSRF, server di sviluppo, root + socket Docker;
      - permessi di `oauth-clients.json` e giorni al segreto Microsoft;
      - `docker inspect` dei container iclouddr (porte, immagine, accesi) e permessi di `pim-accounts.json`;
      - account Gmail/Outlook con password per app;
      - dispositivi non visti da 60 giorni, conferma del collegamento, permessi della chiave APNs.
    - Sezione «Livello di sicurezza» in Amministrazione (`_admin_sections.html`), con barra, conteggi e una (i) per
      controllo con dettaglio e «Cosa fare». JSON in `/admin/sicurezza.json` e `/api/bridge/v1/sicurezza` (solo admin) per
      l'app iPhone.
    - Immagine attesa e predefinita per i container nuovi in `ICLOUDDR_DEFAULT_IMAGE` (`iclouddr:0.4.1`).
  - **Avvisi del Confronto come riepilogo** («troppi messaggi su telegram per il confronto. arrivano con troppa frequenza»).
    - Prima `allinea_loop` mandava un messaggio ogni volta che i «pronti» salivano rispetto a 10 minuti prima. Un elenco
      incompleto li faceva scendere e risalire, e gli stessi elementi venivano annunciati di nuovo.
    - Ora `AL.Engine.digest()` manda al più un riepilogo al giorno (o alla settimana, o mai: «Avvisi delle novità» in
      Confronto › Impostazioni, anche dal bridge), dalle 9 in poi. Contiene solo elementi mai annunciati negli ultimi 60
      giorni (tabelle `annunci` e `meta` in `allinea.db`).
    - Al primo avvio i pronti di adesso si segnano senza avvisare.
    - `compare()` torna anche `_pronti` (mai nelle API).
  - **OAuth**: la (i) del blocco OAuth spiega passo per passo come si collega, diversa per Microsoft e Google («Google non
    ha verificato questa app» → Avanzate › Vai a…), cosa può fare l'accesso e come si revoca.
  - **One Drive e Google Drive**: il selettore dice «One Drive» per Outlook e «Google Drive» per Gmail, ognuno con la sua
    (i), invece di «Drive (One Drive o Google Drive)».
  - 43 traduzioni inglesi nuove, 3 superate tolte.
  - **Prove**:
    - `tests/test_posture.py` (9);
    - `tests/test_allinea.py` + classe `Riepilogo` (5: prima volta muta, uno al giorno dalle 9, mai riannunciato anche se
      sparisce e ricompare, mai/settimana, `_pronti` fuori dal JSON).
    - Nell'immagine 3.47.0 tutte le prove ok tranne il fallimento già presente di `test_sync`.
    - End-to-end su Unraid con l'immagine nuova, una copia dello stato e i montaggi di produzione in sola lettura, senza
      Telegram né SMTP: 38 controlli ok.
      - Livello di sicurezza sui dati veri: 78, medio. Da fare: secondo fattore di `admin`; header, CSRF, server, privilegi
        (punti dell'audit); iclouddr non su 0.4.1; password per app di Gmail di Simone e Sofia e di Outlook di Sofia;
        conferma del collegamento dell'iPhone.
      - Passi OAuth e One Drive/Google Drive nella pagina, «Avvisi delle novità» salvati e valore non valido ignorato,
        pagine principali a 200, traduzioni inglesi.
- **3.46.0: Outlook e Gmail con OAuth in sola lettura (passo 4 del piano, ok di Simone), con iclouddr 0.4.0.** Nuovo
  `gui/oauth_link.py` (clienti in `state/oauth-clients.json` 600, consenso con PKCE S256 e `state` monouso di 10 minuti legato
  al profilo, cambio del codice, indirizzo dell'account dal fornitore, permessi mancanti, revoca Google, giorni alla scadenza
  del segreto Microsoft). `gui/app.py`: rotte `/u/<persona>/accounts/<id>/oauth/start` e `/disconnect` (controllo della persona
  come le altre `u_`), `/oauth/<fornitore>/callback`, `/admin/oauth` (indirizzo pubblico solo `https://nome`, ID client
  controllati, segreto nuovo propagato agli account collegati), stato del collegamento nella vista dell'account, righe Drive e
  OneNote nella scheda, CalDAV/CardDAV nel modulo (salvati solo se diversi da quelli standard), password per app non salvata
  per Outlook o con OAuth, collegamento tolto se cambia il tipo; `oauth_check`/`oauth_loop` (ogni 15 minuti) per gli avvisi.
  Modelli: `account_form.html` (blocco OAuth con Collega/Ricollega/Scollega, Drive, OneNote, server CalDAV/CardDAV, password
  solo dove serve), `_admin_sections.html` (sezione «Account collegati con OAuth»). Traduzioni in `gui/i18n_en.py`; guida
  `docs/oauth-registrazione.md` (nuova); README. Immagine predefinita per «Nuovo utente» (`ICLOUDDR_IMAGE` non impostato nel
  template) portata da `iclouddr:0.2.15`, rimasta indietro, a `iclouddr:0.4.0`.
  - **Prove**: `tests/test_oauth_link.py` (14 prove, dati sintetici, Microsoft e Google finti): collegamento Gmail completo
    (PKCE, ritorno pubblico, token salvati, password tolta, giro avviato), stesso `state` riusato, `state` di un altro profilo
    o inventato, utente sulla persona di un altro (403), indirizzo diverso → revoca, avvio da un indirizzo di casa rifiutato,
    app non registrata, permessi tolti, Scollega con il token ruotato, clienti 600 e mai nella pagina, http rifiutato, segreto
    propagato, CalDAV standard non salvati, avvisi una volta sola (ricollega, 6 ore, 8 giorni, segreto in scadenza). Le prove
    hanno trovato un errore del modello (espressione non ammessa da Jinja) che avrebbe rotto la pagina di amministrazione:
    corretto. Tutte le prove nell'immagine 3.45.0 con `TZ=Europe/Rome`: 104, 103 ok, 1 fallimento già presente
    (`test_sync.test_carrier_updates_status_with_cadence_and_errors`). Prova end-to-end sulla copia dello stato (127.0.0.1:8789,
    montaggi di produzione in sola lettura): pagine a 200, blocco OAuth negli account Gmail e Outlook di Sofia, CalDAV iCloud
    compilato, app salvate senza segreti nella pagina, da 127.0.0.1 il rimando all'indirizzo pubblico, dall'indirizzo pubblico
    «Collega» → pagina del consenso Microsoft con PKCE, ritorno con `state` inventato rifiutato. Copia cancellata dopo la prova.
    Il consenso vero si prova dopo la registrazione delle app di Simone.
- **3.45.0: correzioni C1, A2 e M5 dell'audit di sicurezza del 5/12/2026 (passo 3 del piano, ok di Simone).**
  - **C1, Apple ID → comandi sull'host**: l'Apple ID entrava nel testo di `docker exec … sh -c "…"` e i comandi passavano da
    una shell; chi poteva scrivere l'Apple ID (impostazioni della persona, procedura guidata, `#nome auth` del bot) poteva
    eseguire comandi con il socket Docker, cioè da root sul NAS. Ora `sh()` accetta solo liste (una stringa → TypeError),
    `dexec()` passa i valori come `$1…`, `sh_grep()` sostituisce le pipe con `grep`; `valid_apple()` (email o telefono, ≤254)
    in GUI, procedura guidata, bridge dell'iPhone e `bot.sh`, controllata anche prima di usare l'Apple ID già salvato.
    `telegram()` e il bot passano il token a curl con `-K -`. File: `gui/app.py`, `gui/devices.py`, `gui/setup_wizard.py`, `bot.sh`.
  - **A2, nessuna password = tutto aperto**: un `profiles.json` illeggibile valeva «nessun profilo» e la GUI si apriva a
    chiunque, e all'avvio `bootstrap()` lo riscriveva con profili vuoti (password e 2FA persi). Ora file illeggibile → 503 su
    tutto tranne `/healthz` e il file non si riscrive; nessuna password → solo la procedura guidata di un'installazione nuova,
    altrimenti 503; `bootstrap()` scrive solo se qualcosa cambia. File: `gui/accounts.py`, `gui/app.py`.
  - **M5**: un profilo nuovo è «Utente» se non si sceglie (prima amministratore); scelta del ruolo in «Nuovo profilo».
    I profili esistenti non cambiano (in produzione sono tutti amministratori). File: `gui/accounts.py`,
    `gui/templates/_admin_sections.html`. Traduzioni inglesi in `gui/i18n_en.py`; README › Sicurezza.
  - **Prove**: `tests/test_sicurezza.py` (nuovo, 13 test con dati sintetici: Apple ID buoni e malevoli in Python e in `bot.sh`,
    niente esecuzione di `$(…)`, backtick, `;`, a capo e nomi di container malevoli con un finto `docker`, 503 con file rovinato
    e senza password, avvio che non riscrive il file, procedura guidata, ruolo del profilo nuovo); tutte le prove
    nell'immagine 3.44.0 con `TZ=Europe/Rome`: 90, 89 ok, 1 fallimento già presente
    (`test_sync.test_carrier_updates_status_with_cadence_and_errors`). Controllo in sola lettura della produzione: tutti i
    profili hanno una password, i 4 Apple ID salvati passano la nuova regola. Prova end-to-end della GUI nuova su una copia
    dello stato (senza miniature) su 127.0.0.1:8789: login, 11 pagine a 200, Apple ID malevolo salvato non eseguito e
    segnalato, profilo nuovo «Utente», utente 403 sull'amministrazione, 503 con file rovinato anche a sessione aperta e
    senza password, ritorno a 200; `curl -K -` con il token vero (solo `getMe`). Copia dello stato cancellata dopo la prova.
- **3.44.0: immagine aggiornata (passo 2 del piano di sicurezza del 5/12/2026, ok di Simone).** Base
  `alpine:3.25.0` fissata per digest al posto di `docker:cli` senza versione; CLI docker 29.10.1 dal pacchetto di Alpine
  (spariscono i plugin buildx e compose, mai usati, con le loro CVE); `apk upgrade` a ogni build. Librerie Python: pyotp
  2.12.4, qrcode 8.2, icalendar 7.3.2, recurring-ical-events 3.8.2 (le funzioni usate non cambiano; `decoded()` di
  icalendar 7 non è usato). Script: FullCalendar 6.1.22 e Luxon 3.7.2; Leaflet 1.9.4 e markercluster 1.5.3 restano (la
  2.0 di markercluster è un modulo ES per Leaflet 2; FullCalendar 7 è riscritto); ogni script è controllato con lo sha256
  di `vendor.sha256` durante la build. Nessuna modifica al codice. File: `Dockerfile`, `vendor.sha256` (nuovo), README.
  - **Prove**: immagine costruita su Unraid; 78 test con `TZ=Europe/Rome` come in produzione: 77 ok, 1 fallimento già
    presente anche nella 3.43.0 (`test_sync.test_carrier_updates_status_with_cadence_and_errors`); GUI della nuova immagine
    sui dati veri senza bot né cicli (porta 8789 solo su 127.0.0.1): 13 pagine a 200, miniature HEIC/JPG/video/PDF con
    vips 8.19 e ffmpeg 9.1, QR del 2FA, ricorrenze del calendario, Calendario disegnato nel browser senza errori in console.
    Trivy HIGH/CRITICAL: da 7 (busybox, buildx, compose) a 0.
- **3.43.0: il Confronto con iCloud anche nell'app iPhone (bridge).** Richiesta di Simone del 5/12/2026: portare nell'app
  icloud-control-ios (build 11 e 12) il confronto della 3.42. `gui/devices.py`: endpoint `/api/bridge/v1/allinea/`
  `confronto`, `elementi`, `prova`, `esegui`, `cestino`, `ripristina`, `elimina`, `registro`, `impostazioni` sopra lo stesso
  `AL_ENGINE`, con le regole della pagina web (un utente solo la persona del suo profilo, 403 sulle altre; un amministratore
  tutte; le impostazioni si cambiano solo da amministratore; il piano della prova a secco è legato al profilo del
  dispositivo); ogni azione va nel registro del bridge. Contratto in `docs/bridge-api.md`, paragrafo nel README. Nessuna
  modifica a `gui/app.py` né a `gui/allinea.py`.
  **Prove** su un container usa e getta con dati finti (`/documents` su una cartella finta, gui_secret nuova): ruoli (utente
  403 su un'altra persona e sulle impostazioni), ambito sbagliato 400, prova a secco → esecuzione (2 spostati), piano di un
  altro profilo rifiutato, soglia con 30 file (fermato, poi «forza»: 30 spostati), elimina 5, ripristina 25, nota rimessa in
  `Ripristinati/`, registro filtrato per l'utente; poi dall'app nel simulatore tutti i flussi, anche col motore della 3.42.1
  (elementi sotto `incomplete_paths` mostrati «da verificare» e non sceglibili). Sui dati veri in sola lettura: confronto
  completo 9,6 s (poi 2 ms dalla memoria), prova a secco della posta 0,5 s, fermata dalla soglia come atteso.
- **3.42.1: le cartelle dell'elenco non sono pacchetti; percorsi non letti da verificare.** Dopo il primo giro di iclouddr 0.3.0
  in produzione. (1) L'elenco vero del Drive contiene anche le cartelle (Simone: 2.423 su 22.360): il controllo «dentro un
  pacchetto .pages» le prendeva per pacchetti, quindi un file cancellato da iCloud dentro una cartella ancora esistente
  contava «in entrambi» e non sarebbe mai diventato pronto (errore dalla parte sicura, ma le cancellazioni del Drive non si
  vedevano). Ora i pacchetti si cercano solo fra i file (`meta`). Le prove unitarie usavano elenchi senza cartelle: aggiunte
  le prove con le cartelle e con un pacchetto vero. (2) `load_elenco` legge `incomplete_paths` di iclouddr 0.3.1: ciò che sta
  sotto non è mai pronto, non conta i giri e porta il motivo «cartella che iCloud non ha lasciato leggere».
  - **Prove**: 17 prove in `tests/test_allinea.py`; confronto sui dati veri in sola lettura (motore a parte con database
    temporaneo dentro il container): Drive Simone 20.069 in entrambi, 0 solo su Unraid; Sofia 1; Daniela e Maria 0.
- **3.42.0 in produzione** alle 09:33 (`update_container icloud-control` dopo `docker pull`; nessun rinnovo 2FA in corso):
  pagina `/allinea` presente, il ciclo del confronto parte (`state/allinea.db`), nessun errore nel log.
- **3.42.0: Confronto con iCloud, «Allinea a iCloud», cestino con retention e ripristino.** Richiesta di Simone del
  5/12/2026: confronto granulare per persona e ambito fra ciò che iclouddr ha scaricato e ciò che c'è nel cloud, allineamento
  con un cestino (retention da 1 giorno a 6 mesi), ripristino al posto d'origine, notifiche. Scelte di Simone: ripristino
  **solo su Unraid** (mai scrivere nel cloud); allineamento **solo quando lo chiede** (il confronto si aggiorna e avvisa).
  - `gui/allinea.py` (nuovo): `Engine` con confronto per drive/foto (elenco 2 di iclouddr, file pronti dopo 2 elenchi
    completi di fila, calo > 30% = elenco sospetto, pacchetti .pages ecc., cartelle escluse, cartelle e file col punto fuori
    dal confronto), posta (conteggi IMAP del server contro il Maildir, flag `T`, cartelle sparite dopo 2 conteggi, oggetto e
    mittente nel dettaglio), note/promemoria/calendario/contatti (lotti `.cancellati-da-icloud` di iclouddr 0.3.0); prova a
    secco con piano di 30 minuti legato a chi l'ha fatto; esecuzione che ricontrolla ogni elemento; soglia anti-strage
    max(20, 2%) per persona e ambito con blocco, avviso e conferma esplicita; cestino `.cestino-icloud/<persona>/<ambito>/`
    nella stessa share; ripristino (PIM in `Ripristinati/`, il resto al posto d'origine e segnato «da tenere»); scadenze con
    avvisi a 7 giorni e a 1 giorno; registro dei lavori. Cartelle nuove col proprietario di quella sopra (nobody:users), mai
    chown ricorsivi. Stato in `state/allinea.db`.
  - `gui/app.py`: `AllineaCtx` (container, mount, elenchi, indice, account, notifiche), `allinea_loop` ogni 10 minuti
    (traccia gli elenchi, scadenze, avviso dei nuovi pronti), pagina `/allinea` e API JSON (`confronto`, `elementi`, `prova`,
    `esegui`, `cestino`, `ripristina`, `elimina`, `registro`, `impostazioni` solo admin; le POST vogliono JSON). La retention
    vale anche per il cestino della scheda Files (`fm.CESTINO_GIORNI`).
  - Stile come il Raccoglitore (richiesta di Simone): palette `--sys-*` di Apple con le varianti scure in `base.html`,
    badge colorati per argomento (File/Posta/Promemoria blu, Note giallo, Calendario rosso, Contatti grigio, Foto arancione),
    icone a tratto nuove in `ui.py` (note, calendar, contacts, server, undo, archive, mail, sync) anche nel menu; pagina
    `templates/allinea.html` con segmenti, liste in stile Impostazioni, spiegazioni dietro le (i), adatta a Safari su Mac,
    iPad e iPhone, tema chiaro e scuro. Testi inglesi in `i18n_en.py`.
  - **Prove**: `tests/test_allinea.py` (15 prove: conteggi, elenco incompleto, calo brusco, due giri, ritorno su iCloud,
    prova a secco/esegui/ripristina, soglia, piano di altri o scaduto, ricontrollo, note in Ripristinati, posta, avvisi e
    scadenza, retention 1–180, cartelle e file col punto); suite completa nell'immagine: 75 prove, 1 fallita già prima
    (`test_sync.test_carrier_updates_status_with_cadence_and_errors`, fallisce anche sul commit precedente). Container usa e
    getta `icc-prova-ui` (8788) con stato copiato, `gui_secret` nuova e i dati veri montati **in sola lettura**: confronto dei
    4 profili in 2 s (Simone 221.418 elementi in entrambi), prova a secco della posta di Simone fermata dalla soglia (1.726 su
    69.274, soglia 1.386); corretto qui il conteggio «solo nel cloud» (11.688 → 7: erano cartelle e file `.localized`).
    Container `icc-prova-e2e` (8789) con una cartella documenti finta: due giri, prova a secco, 3 elementi nel cestino,
    ripristino di file e nota (anche dalla pagina), avvisi a 7 giorni e domani, cancellazione alla scadenza, blocco della
    soglia con 30 file; notifiche vere su Telegram ed email. Pagina provata a 1440, 768 e 375 px, chiaro e scuro.

## 2026-12-04
- **3.41.0: avvisi anche per email** (Simone: «implementa smtp in icloud control», dopo la configurazione dell'SMTP di iCloud
  nelle altre app di casa).
  - `gui/mailer.py` (nuovo): invio con smtplib (starttls/ssl/none) dalle variabili `SMTP_HOST/PORT/SECURITY/USER/PASSWORD/FROM`;
    `parse_recipients`, `subject_for` (prima riga dell'avviso, senza «ICLOUD:»), intestazione `Auto-Submitted`, `send_bg` in un
    thread per gli avvisi con l'errore nel log (mai la password).
  - `gui/app.py`: `nset()["email"]` (da `NOTIFY_EMAIL` o dalla GUI), `notify_mail` chiamata da `notify` (riavvii e blocchi) e da
    `svc_check` (stato dei servizi), subito anche nelle ore silenziose; `/admin/notify` salva i destinatari (rifiuta indirizzi non
    validi); nuovo `POST /admin/notify/test-email` (solo admin).
  - `gui/templates/_admin_sections.html`: gruppo «Notifiche» (prima «Notifiche Telegram») con il campo email, la spiegazione dietro la
    (i) e il pulsante «Invia un'email di prova» quando server e destinatari ci sono. `gui/i18n_en.py`: testi inglesi.
  - `unraid/my-icloud-control.xml`: variabili facoltative `NOTIFY_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_FROM`
    (utente e password in un `--env-file`). `README.md`: sezione «Avvisi anche per email».
  - Prove: `tests/test_mail.py` (9: destinatari, oggetto, invio starttls con server finto, spento senza server, errore nel log
    senza password, avviso anche per email, niente email senza server o destinatari, salvataggio dalla scheda e pagina,
    email di prova); tutte le 61 prove nell'immagine attuale con `TZ=Europe/Rome`.
  - **In produzione** (`0d1ff51`, tag v3.41.0; questa nota nel commit successivo): sul NAS `/boot/config/secrets/icloud-control-smtp.env`
    (600: smtp.mail.me.com, 587, starttls, utente simone.dimambro@me.com, mittente `iCloud Control <icloud@manieridimambro.it>`,
    `NOTIFY_EMAIL=simone.dimambro@me.com`; la password specifica per le app copiata da `mealie-smtp.env`, mai in chiaro) con
    `--env-file` nel template (copia `.bak-20261204-smtp`). Prima dell'aggiornamento nessun rinnovo 2FA nei 4 iclouddr (il primo
    controllo con `pgrep -f "icloud --username"` dentro `sh -c` trovava se stesso: si controlla con `ps -eo args | grep -c "[i]cloud
    --username"`). `update_container icloud-control`, etichetta di revisione `0d1ff51`, nessun traceback; email di prova con
    `mailer.send` dentro il container (codice in `/opt/dispatcher/gui`) → 1 inviata, mittente accettato da iCloud.

## 2026-12-03
- **3.40.0: più linee sulla mappa dei viaggi** (Simone, nel Raccoglitore: «la mappa deve indicare una linea tra i vari
  passaggi in aereo non dei semplici punti 1-2 e 3»). Nuovo parametro `lines` di `/api/ext/v1/map`:
  `RRGGBB[,spessore][,d]:lat,lon|lat,lon…` separate da `;` (`,d` = tratteggiata), così il Raccoglitore disegna i voli ad arco
  in blu, treni e traghetti nel loro colore e gli spostamenti via terra grigi tratteggiati. `gui/applemaps.py`:
  `parse_lines` (al più 10 linee e 80 punti in tutto, almeno 2 punti per linea), `snapshot_url(..., lines=)` con
  `lineDash [6, 4]`, coordinate a tre decimali (due se l'URL viene troppo lungo) e rifiuto sopra i 4.900 caratteri;
  `gui/app.py` (`rf_map`) passa `lines`. Limiti di Apple misurati prima del rilascio con richieste vere: due linee di colore
  diverso e una tratteggiata → PNG; 10 linee sì, 15 → 400; URL di 4.992 caratteri sì, 5.232 → 414. Test:
  `tests/test_applemaps.py::test_linee` (formato, limiti, tratteggio, caso peggiore sotto il limite), 52 test passati con
  `TZ=Europe/Rome`.
- **3.39.1: mappe dei viaggi lunghi** (verifica in produzione della 3.39.0 con il Raccoglitore 0.2.37: i viaggi con più di 10
  tappe avevano «Mappa non disponibile»). Apple Maps Snapshots risponde 400 con più di 10 segnaposti o con un glifo di due
  caratteri; la linea accetta molti più punti (provati 60). `applemaps.parse_points` ora rifiuta subito più di 10 segnaposti e
  glifi più lunghi di un carattere (400 al Raccoglitore invece di 503); nuovo parametro `path` di `/api/ext/v1/map` (fino a
  100 punti) per la linea dell'itinerario, indipendente dai segnaposti. Provato contro Apple prima del rilascio (10 segnaposti
  + linea di 14 punti, e 1 segnaposto + linea: PNG). Test: `tests/test_applemaps.py` aggiornato (glifo e limite, linea di 30
  punti), 51 test passati con `TZ=Europe/Rome`.
  - **In produzione** (3.39.0 `f2ef801` e 3.39.1 `e56b426`, tag; questa nota nel commit successivo): prima di ogni
    aggiornamento nessun rinnovo 2FA in corso nei 4 iclouddr (niente `/tmp/2fa.fifo` né `icloud --username`); `update_container
    icloud-control`, etichetta di revisione uguale al commit, nessun traceback. Dal Raccoglitore: coordinate di un aeroporto e
    mappa di 2 punti (PNG 157 KB) con la 3.39.0; con la 3.39.1 le 56 mappe dei 28 viaggi (riquadri e pagine) sono PNG.
- **3.39.0: Apple Mappe per i viaggi del Raccoglitore** (Simone, nel Raccoglitore: «integra le mappe di Apple per capire dove è
  il viaggio ed il suo itinerario»).
  - `gui/applemaps.py` (nuovo): Maps Server API dal lato server con la chiave MapKit già usata da Spedizioni, Foto e Calendario
    (`wallet-orders/mapkit.p8`, Key ID e Team ID nelle impostazioni): JWT ES256 firmato con openssl → gettone d'accesso di 30
    minuti (`/v1/token`, tenuto in memoria) → `/v1/search` (con `poiFilter=Airport` per gli aeroporti) e, se non trova,
    `/v1/geocode`. Risultati, anche vuoti (riprovati dopo 30 giorni), in `state/applemaps.db` (600). Immagini con Maps Web
    Snapshots: URL firmato con la stessa chiave (ES256 su percorso e query), segnaposti numerati, linea dell'itinerario,
    tema chiaro o scuro, al più 40 punti e 640×640.
  - `gui/app.py`: `GET /api/ext/v1/geocode` (JSON) e `GET /api/ext/v1/map` (PNG) per il Raccoglitore, con la stessa firma di
    `/api/ext/v1/weather` (`X-Raccoglitore-Firma`, chiave in `state/raccoglitore.key`); 404 senza chiave o senza MapKit, 403
    con firma sbagliata, 400 per punti non validi. Fuori da `require_login` come il meteo.
  - Prove: `tests/test_applemaps.py` (3 nuovi, risposte di Apple finte: punti, URL firmato, copia delle coordinate anche per i
    vuoti e filtro aeroporti) più la suite esistente.
- **3.38.0: accesso con Pocket ID per tutti i profili** (Simone: «implementa anche su icloud.manieridimambro.it OIDC Pocket
  ID per tutti gli utenti. mappa in icloud.manieridimambro.it gli utenti con Pocket ID»).
  - `gui/oidc.py` (nuovo): OpenID Connect con PKCE, stato e nonce nel cookie firmato, codice scambiato con il segreto del
    client, ID token verificato (RS256 in Python puro, senza librerie nuove nell'immagine; emittente, destinatario, scadenza,
    nonce; chiavi rilette se il provider le ruota). Stesso schema del Raccoglitore (crm/oidc.py).
  - `gui/app.py`: `/login/pocket-id` e `/login/pocket-id/callback` (fuori dal login); da fuori casa (intestazioni di
    Cloudflare o nome pubblico) solo Pocket ID: password rifiutata con 403, `/login/2fa` e `/recover` rimandano all'accesso;
    ritorno in https sul nome pubblico, in http sull'indirizzo di rete. «Il mio profilo» ha la sezione Pocket ID (Collega,
    Scollega); un utente del provider si collega a un solo profilo.
  - `gui/accounts.py`: `by_oidc_sub`, `link_oidc`, `unlink_oidc` (campi `oidc_sub`, `oidc_name`, `oidc_linked`).
  - `gui/templates/login.html`: pulsante «Accedi con Pocket ID» sopra la password, un solo «Ricordami» per i due modi di entrare
    (un piccolo script lo copia nel modulo di Pocket ID); da fuori solo il pulsante, con il suo «Ricordami».
  - `gui/templates/account.html`, `gui/i18n_en.py` (testi in inglese), `README.md` (nuova sezione), `tests/test_oidc.py` (nuovo).
  - Pocket ID: client «iCloud Control» creato via API (confidenziale, PKCE, gruppo `famiglia` con limite attivo, nuova passkey a
    ogni accesso), chiave API accesa e rispenta; segreto in `/boot/config/secrets/icloud-control-oidc.env` (600), mai stampato.
  - Prove: `tests/test_oidc.py` 5 (firma vera, falsificata, di un'altra chiave, `alg` none/HS256; claim sbagliate; collega ed
    entra; un utente di Pocket ID su un solo profilo; non collegato 403; state inventato 400; scollega; da fuori niente password,
    POST 403, ritorno https); tutte le 48 prove nell'immagine attuale con `TZ=Europe/Rome`. Copia locale nel browser: pagina
    d'accesso con un solo «Ricordami» che vale anche per Pocket ID, sezione del profilo collegato.
  - **In produzione** (commit `160838b`, tag v3.38.0, revisione dell'immagine uguale; questa riga nel commit successivo): nessun rinnovo 2FA in corso nei 4 iclouddr, copia `state/profiles.json.bak-3.38.0`, `--env-file` nel modello (copia `.bak-3.38.0`), `update_container`; `/healthz` 200, tre variabili OIDC nel container, nessun errore nel log. Profili `sdimambro`, `dmanieri`, `sofdimambro`, `mdimambro` collegati per `sub` agli utenti di Pocket ID con lo stesso nome (`admin` resta senza, accesso di emergenza da casa). `/login` da casa con Pocket ID e password; `/login/pocket-id` porta a id.manieridimambro.it con PKCE S256 e ritorno `http://192.168.0.100:8787/…`, con le intestazioni di Cloudflare `https://icloud.manieridimambro.it/…` (entrambi registrati nel client); da fuori niente password e POST 403. Dal Raccoglitore il gettone `/sso` entra ancora (302 a Spedizioni con il cookie). L'accesso con la passkey lo prova Simone.
- **3.37.0: collegamento con il Raccoglitore di famiglia** (Simone: «una sezione che riporta con lo stesso utente (passa
  l'identità) a icloud-control» e «un'icona piccola con il servizio weatherkit di apple … luogo in cui mi trovo»).
  - `GET /sso?t=…`: il Raccoglitore firma con HMAC-SHA256 un gettone monouso {u, exp, n, to}; qui si controllano firma,
    scadenza (al massimo 2 minuti), che non sia già usato (file SQLite `state/raccoglitore-nonces.db`, vale fra i processi) e
    che il profilo esista, poi si entra come quel profilo (senza «Ricordami») e si va a `to`. Rifiuti e accessi nel log.
  - `GET /api/ext/v1/weather?lat=&lon=`: il meteo (WeatherKit se configurato, altrimenti Open-Meteo) di un punto qualsiasi o,
    senza coordinate, del luogo del Riepilogo, per la barra della Home del Raccoglitore. Richiesta firmata con
    l'intestazione `X-Raccoglitore-Firma` (2 minuti). `weather_at()` tiene una copia di 15 minuti per zona; `weather()`
    diviso in `_weather_for()` senza cambiare il Riepilogo.
  - Chiave condivisa in `/app/state/raccoglitore.key` (600) o `RACCOGLITORE_KEY`; senza chiave le due pagine danno 404.
    Le due pagine sono fuori dal login (`require_login`), perché si difendono da sole con la firma.
  - File: `gui/raccoglitore.py` (nuovo), `gui/app.py`, `tests/test_raccoglitore.py` (nuovo), `README.md`.
  - Prove: `tests/test_raccoglitore.py` 3 (gettone valido una volta sola, firma, scadenza, chiave sbagliata o mancante,
    firma delle richieste). Prova locale con l'immagine di prima e i file nuovi: accesso, gettone riusato e profilo inesistente
    rifiutati, meteo solo con la firma (trovato e corretto `jsonify` mancante). In produzione (commit `38341a0`, revisione
    dell'immagine uguale; questa riga nel commit successivo): `/healthz` 200, `/sso` senza gettone → login, meteo senza
    firma 403; dal Raccoglitore 0.2.28 accesso come lo stesso profilo → Spedizioni 200, gettone riusato → login, meteo
    WeatherKit con 5 giorni. Nessun rinnovo 2FA in corso prima dell'aggiornamento.

## 2026-12-02
- **3.36.4: Apple Mappe anche nel Calendario** (Simone: «Sì, anche lì», dopo aver chiesto delle mappe Apple nel
  Calendario). La «Mappa degli appuntamenti» usa MapKit JS con la stessa chiave di Spedizioni e Foto; senza chiave, se lo
  script di Apple non arriva o se il gettone è rifiutato (evento `error` di mapkit) torna Leaflet con OpenStreetMap.
  - `gui/templates/calendar.html`: disegnatore unico `M` (Leaflet o Apple) con `clear/add/fit`; segnaposti col colore del
    calendario, fumetto con titolo, luogo e «Dettagli»; un solo luogo → zoom di quartiere; gli eventi arrivati prima che
    la mappa sia pronta si ridisegnano. `gui/app.py`: `mapkit=SH.mapkit_ready()` alla pagina.
  - Prova: pagina generata nel container con i dati veri (MAPKIT attivo, JavaScript valido con `node --check`), poi
    anteprima locale con gli appuntamenti veri e due luoghi finti: Apple Mappe su Roma con i due segnaposti e il fumetto;
    con un gettone rifiutato la mappa torna OpenStreetMap con gli stessi segnaposti.
- **3.36.3: la mappa delle spedizioni torna anche per quelle di Parcel** (Simone: «ha fatto regressione? mancano le mappe
  apple, anche in spedizioni sono sparite»). Apple Mappe funzionava (chiave e gettone accettati da Apple per l'indirizzo
  pubblico e per quello della LAN): le spedizioni in viaggio arrivano ora da Parcel, che scrive i luoghi come sigle di
  deposito («DPD-GE-SPAGNA, Italy», «CHR-FR NORD, Italy», col paese di destinazione e non del deposito) e senza
  destinazione; Nominatim non trovava niente e senza luoghi la mappa resta nascosta. Il Calendario non ha mai avuto
  Apple Mappe (sempre OpenStreetMap): non è una regressione.
  - `gui/shipments.py`: `place_alternatives()` (sigla del corriere tolta, sigle e nomi dei paesi → «Nord, Francia»,
    «Spagna»), `route_queries()` le passa come `alts`.
  - `gui/app.py` (`/api/shipments/<id>/route`): prova `q` e poi le alternative; punti uguali consecutivi una volta sola;
    se mancano destinazione e ritiro, l'arrivo è casa (posizione del sito della procedura guidata).
  - Prova nel container con le spedizioni vere: 7 → Spagna, Nord (Francia), Roma; 6 → Spagna, Roma; GLS consegnate come
    prima; il Vinted smarrito (nessun luogo) resta senza mappa. `tests/test_parsers.py`: `DepotPlaces`; 40 prove ok.
- README: durata della sessione e sicurezza con il nome nuovo del cookie (3.36.2, codice nel commit `a2fd654`).
- **3.36.2: la sessione non cade più da sola** (Simone: «se spunto ricordami per 30 giorni deve funzionare e non terminare
  la sessione dopo tot minuti»). La scadenza lato server era giusta (prova con un profilo temporaneo: con «Ricordami» la
  sessione resta dopo 30 minuti, 2 ore, 26 ore e 29 giorni d'uso; senza, si chiude dopo un'ora). Causa vera: il cookie si
  chiamava «session», il nome predefinito di Flask, e i cookie non distinguono la porta. Il Raccoglitore (crm-famiglia,
  :8592 sullo stesso 192.168.0.100, avviato alle 10:56) usa lo stesso nome per i suoi messaggi e sovrascriveva la sessione
  di iCloud Control (:8787): alle 10:58 la scheda Spedizioni aperta ha chiesto il gettone MapKit ed era già fuori.
  - `gui/app.py`: `SESSION_COOKIE_NAME="icloudcontrol_session"`; cookie di tema e lingua `icloudcontrol_theme` e
    `icloudcontrol_lang` (`gui/ui.py` legge ancora i vecchi `theme`/`lang`). Con il nome nuovo serve un ultimo accesso.
  - Prove nel container: con la versione precedente un cookie «session» di un'altra app → 302 al login; con la nuova → 200;
    `/prefs` scrive solo cookie `icloudcontrol_*`; la lingua scelta con il vecchio cookie resta.
  - Segnalato alla sessione del Raccoglitore (anche lì serve un nome proprio per il cookie dei messaggi).
- **3.36.1: Parcel, date dei corrieri, consegne ferme e pacchi smarriti** (Simone: «Fatto, controlla», dopo aver
  inserito la chiave). Prima lettura vera (14 consegne, 0 già note: corretto, nessun doppione con la posta; 5 nuove):
  - Parcel passa la data come la scrive ogni corriere («30.11.2026 21.00», «October 28 2026 15:15», «lunedì 30 novembre
    12:02» senza anno, «mercoledì 2 dicembre » senza ora, «--//--»); `_parcel_time` capiva solo l'ISO, quindi BRT e DHL
    entravano senza eventi. Ora li riconosce tutti (anno dedotto: l'ultima data passata).
  - Due DHL ferme al 28/10 entravano «in viaggio»: le nuove ferme da più di 21 giorni non entrano più (`PARCEL_STALE`,
    come per la posta). Le due già importate sono state tolte dal database (nessun iPhone registrato).
  - Un Vinted con ultimo evento «Pacco smarrito» Parcel lo dà «in transito»: con un evento di smarrimento o danno lo
    stato diventa `exception`.
  - Per le spedizioni entrate da Parcel il confronto «notizia più vecchia» usa solo l'ora del corriere, non l'ora
    d'importazione (altrimenti non si aggiornerebbero più).
  - File: `gui/bridge/sync.py`, `tests/test_sync.py` (formati veri con date inventate, ferme, smarrite, aggiornamento di
    una consegna da Parcel), `docs/wallet/ingestion.md`. Prove: 3 suite ok; prova a secco nel container con i dati veri di
    Parcel su una copia del database: 3 nuove (2 BRT, Vinted «exception»), DHL di ottobre escluse, eventi con le date.
- **3.36.0: spedizioni di Parcel nella scheda e in Wallet, senza doppioni** (Simone: «integra anche le spedizioni di
  parcel app (verifica i duplicati) parcel app sembra gestirle meglio»).
  - `bridge/sync.py`: `parcel_match` (tracking normalizzato, uguale o suffisso di almeno 8 caratteri, anche con
    `ref_tracking` e numero d'ordine), `_parcel_time` (date degli eventi in più formati), `merge_parcel`: le consegne già
    note prendono eventi e stato da Parcel solo se più recenti della posta e senza riaprire una consegna conclusa né
    toccare uno stato messo a mano; le nuove in arrivo (non Amazon, non concluse) entrano per la persona scelta.
  - `shipments.py`: chiave in `KIT/parcel.key` (600), `parcel_once` nel giro (al massimo ogni 10 minuti, budget 20/h),
    persona titolare `parcel_person` (default: chi configura; elenco solo delle persone con la posta, non le altre
    cartelle di /documents), stato dell'ultima lettura nella configurazione e nello stato del giro.
  - `app.py`, `templates/shipments_setup.html`: sezione «Facoltativo · Spedizioni di Parcel» con chiave (password, mai
    riletta), persona, «Rimuovi la chiave»; spiegazione dietro la (i). `shipments.html`: la (i) della scheda cita Parcel.
    `i18n_en.py`: testi in inglese.
  - README e `docs/wallet/ingestion.md` aggiornati.
  - Prove: `tests/test_sync.py` (nuova `TestParcel`: GLS abbinato per suffisso, UPS nuova con finestra PT4H0M, consegnata
    e Amazon non importate, seconda lettura identica senza cambi, notizia più vecchia della posta ignorata, consegnata
    che resta tale), `test_parsers` e `test_wallet_orders` ok; Flask test client nel container su una copia del codice:
    pagina 200, chiave corta rifiutata, chiave valida salvata 600 e mai mostrata, persona estranea → 400, un giro con
    client finto, rimozione della chiave.
- **3.35.7: ordini dell'Apple Store in Wallet** (Simone: «le spedizioni continuano a non apparire su iphone, solo quelle
  di amazon si integrano perfettamente con wallet… stamattina e ieri ho comprato altre cose su apple store ma non appaiono»).
  Causa: il bridge crea un ordine Wallet solo con corriere e numero di tracking; la conferma dell'Apple Store («Stiamo
  elaborando il tuo ordine W…») non li ha ancora, e le email di `orders.apple.com` passavano dal riconoscimento generico
  degli inoltri, che non trovava nulla. Di un ordine del 1/12 non c'è nessuna email in nessuna casella copiata da iclouddr.
  - `bridge/parsers.py`: `parse_apple` per i mittenti `@orders.apple.com` (mai più come inoltro generico, che avrebbe
    creato un secondo ordine per il corriere). Stato dall'oggetto: conferma → nuovo stato `ordered`, spedito → in viaggio,
    in consegna oggi, pronto per il ritiro, consegnato. Dall'email: numero W…, pagina dell'ordine (`vieworder`), articoli
    (riga prima del prezzo, quantità), consegna prevista «Consegna: Ven 4 Dic» (anche «Ven 4 Dic - Lun 7 Dic») come finestra
    09–19; dall'email di spedizione il corriere (nome o link ufficiale) e il suo tracking (`ref_carrier`, `ref_tracking`).
  - `bridge/carriers.py`: pseudo-corriere `applestore` (nessun dominio né nome), `APPLE_STORE_FROM`, sito dell'elenco ordini.
  - `wallet_orders/model.py`: stato `ordered` = spedizione Wallet `processing` «Ordine ricevuto, in preparazione» (resta
    proposta 30 giorni); niente `carrier`/`trackingNumber` finché non c'è il corriere vero; `orderManagementURL` = pagina
    dell'ordine del negozio; gli articoli vanno nelle note della spedizione (`lineItems` vorrebbe un'immagine per articolo,
    mai provata sull'iPhone). `store.py`: chiavi `ref_carrier`, `ref_tracking`, `ref_carrier_name`. `scan.py`/`sync.py`:
    passano i campi nuovi; `refresh_carriers` segue il corriere vero di un ordine del negozio. Scheda: stato «Ordinato».
  - **Prove:** `tests/test_parsers.py` 12 (nuova `TestAppleStore`, dati inventati: conferma → spedito con UPS → consegnato
    nello stesso orderIdentifier e fulfillmentIdentifier, ordine valido per `validate`, un'email TestFlight ignorata),
    `test_sync.py` 5, `test_wallet_orders.py` 18 ok. Email vera di stamattina: W…, «HomePod mini 2 (RED) - Rosso», consegna
    4/12 09–19. Scansione dentro `icloud-control` (indice, 30 giorni, sola lettura) con il codice nuovo e con quello in
    produzione: 27 spedizioni identiche, l'unica differenza è l'ordine Apple Store nuovo.
  - File: `gui/bridge/{parsers,carriers,scan,sync}.py`, `gui/wallet_orders/{model,store}.py`, `gui/shipments.py`,
    `tests/test_parsers.py`, `README.md`.
  - **In produzione** (`6f997fa`, tag v3.35.7, `update_container`, healthz 200): al primo giro «5 da consegnare, 1
    cambiate», ordine W… di Simone in `shipments.db` come «Ordinato» con articolo e consegna prevista, email con il `.order`
    inviata a Simone. Pacchetto firmato (4.750 byte): spedizione `processing` «Ordine ricevuto, in preparazione», consegna
    4/12 09:00 + PT10H, senza corriere né tracking, «Gestisci» sulla pagina dell'ordine.
- **Immagine predefinita delle persone nuove: iclouddr 0.2.15** (container che si ferma subito: prima ogni `docker stop`
  finiva in SIGKILL dopo 10 s e stanotte Appdata Backup non è riuscito a fermare `iclouddr-sofdimambro`). Cambia solo il
  valore predefinito di `ICLOUDDR_IMAGE` in `gui/app.py` e la riga del README; i container di casa si aggiornano dai loro
  template. Nessuna nuova versione di iCloud Control. File: `gui/app.py`, `README.md`.

## 2026-11-30
- **3.35.6: rinnovo con 14 giorni o meno e script del giorno prima** (Simone: «quindi il rinnova accesso apple funziona solo 14
  giorni prima della sua scadenza? se cosi fosse meglio mettere una icona i con il dettaglio»). Il rinnovo funziona sempre; i
  14 giorni sono il rinnovo automatico senza codice di iclouddr (`trust_refresh_days`, che Apple può rifiutare). Controllando
  è emerso un difetto: `unraid/icloud_2fa_autostart.sh` il giorno prima della scadenza faceva un accesso normale, che con la
  sessione ancora valida entra senza codice, quindi la sessione sarebbe scaduta lo stesso. Ora:
  - `d_force()` in `gui/app.py` (`FORCE_DAYS = 14`, `d_days()`): con 14 giorni o meno il primo «Rinnova accesso Apple» /
    «Riautentica» chiede subito il codice (accesso in `session_new`), come il secondo tocco; così anche l'avviso «scade fra 3
    giorni: tocca Rinnova» porta al codice. Stessa regola nel bot (`#nome auth`).
  - Lo script del giorno prima usa l'accesso forzato in `/config/session_new`; dopo `#nome 123456` il bot sostituisce la
    sessione (`d_finish`) e riavvia il container. I suoi messaggi hanno di nuovo il prefisso `UNRAID: ` (`TELEGRAM_PREFIX`,
    come nella copia sul NAS, regola del mittente); il promemoria cita anche l'app.
  - Spiegazione dietro la (i) della Sessione Apple nella pagina web riscritta (90 giorni, 14 giorni, avvisi da 3 giorni,
    rinnovo automatico il giorno prima alle 09:30) e in inglese. La (i) accanto a «Rinnova accesso Apple» nell'app la fa la
    sessione Apple Kits.
  Prove nel container usa e getta, con l'avvio dell'accesso simulato (niente codici da Apple): 77 e 15 giorni → accesso
  normale; 14 e 3 giorni → forzato; 77 giorni + secondo tocco → forzato; pagina web a 5 giorni → forzato; `/account` 200 con
  la (i) nuova e il campo password. `bash -n` su bot e script ok. Script copiato in User Scripts sul NAS.
- **docs/bridge-api.md**: aggiunti `POST /persons/<name>/password` (3.35.5) e il comportamento di `auth` con sessione valida e
  secondo tocco (3.35.3–3.35.4). Solo documentazione. L'app iPhone lo usa dalla build 9 (`icloud-control-ios` a69cf52, su
  TestFlight dalle 21:15).
- **3.35.5: campo per la password dell'Apple ID cambiata** (Simone: «oltre a rinnova codice, ci dovrebbe essere un campo sia in
  icloud-control che sull'app iphone ios nel caso in cui un utente cambi la password di icloud»). `d_set_password()` in
  `gui/app.py`: copia il portachiavi del container (`/config/python_keyring/keyring_pass.cfg` → `.prev`), scrive la password
  nuova con `keyring.set_password` passandola da stdin (`docker exec -i`, mai sulla riga di comando, nei file o nei log di
  iCloud Control), poi avvia l'accesso forzato in `session_new` (3.35.4). Se Apple chiede il codice la password è giusta
  (`.prev` tolto, si continua con «Invia codice»); se la rifiuta torna la vecchia e `session_new` sparisce. Al massimo 5
  tentativi in 10 minuti per container. Pagina web: riga «Password dell'Apple ID cambiata» con la (i) e campo password nella
  sezione Sessione Apple (`/u/<nome>/password`, solo per iclouddr). App iPhone: `POST /api/bridge/v1/persons/<nome>/password`
  `{"password"}` → `{ok, state: code|valid|error|running, message}` (`gui/devices.py`, registro senza password); la schermata
  dell'app la fa la sessione Apple Kits nel repository `icloud-control-ios`. Inglese in `gui/i18n_en.py`; README. Prove nel
  container usa e getta (Telegram spento): password sbagliata → «Apple non ha accettato la password: resta quella di prima»
  in 2,6 s, impronta del portachiavi identica, niente `session_new` né `.prev`; password attuale (letta dal portachiavi del
  container, mai stampata) dalla pagina web → «Password accettata da Apple: ora arriva il codice» in 4,7 s, `icloud` in attesa
  del codice; tentativo chiuso e pulito.
- **3.35.4: rinnovare l'accesso Apple prima della scadenza** (Simone: «e se volessi riautenticarmi in modo da rinnovare la
  sessione prima?»). Provato prima il rinnovo della fiducia senza codice (`api.trust_session()` di icloudpy sulla sessione
  valida di Simone, lo stesso che iclouddr fa da solo a 14 giorni): Apple risponde 403 «Session trust failed», scadenza
  invariata. Serve quindi un accesso nuovo con codice. Con la sessione ancora valida, un secondo «Rinnova accesso Apple»
  (app) o «Riautentica» (pagina web) entro 2 minuti, o `#nome auth forza` sul bot, avvia `icloud --username` in una cartella
  vuota `/config/session_new`: Apple chiede sempre il codice e la sessione buona resta in uso. Dopo il codice accettato
  `d_finish()` (`gui/app.py`, `D_FINISH`; `d_finish` in `bot.sh`) copia `session_data` in `session_data.bak`, mette i file
  nuovi in `session_data` (`chown abc:users`), toglie `session_new` e riavvia il container. Un tentativo abbandonato non
  tocca niente: il prossimo avvio cancella `session_new`. `validate_2fa_code` di icloudpy chiama già `trust_session`, quindi
  la fiducia riparte da quel giorno. Testi: messaggio «ancora valido» con l'invito a ripetere entro 2 minuti; spiegazione
  dietro la (i) e conferma di «Riautentica» corrette (non invalida più la sessione attuale); `#aiuto`; inglese in
  `gui/i18n_en.py`; README. Prove: container usa e getta (`telegram` spento): primo POST → «ancora valido… premi di nuovo
  «Riautentica» entro 2 minuti» (6,4 s); secondo POST → «Riautenticazione avviata» (3,2 s), log «Two-step authentication
  required», `session_new` con i file nuovi e `session_data` intatta; tentativo chiuso e pulito. `D_FINISH` provato
  nell'immagine iclouddr su cartelle finte (nuovi in `session_data`, vecchi in `.bak`, esce subito senza `session_new`);
  `bash -n bot.sh` ok. Non provato con un codice vero: lo inserisce Simone.
- **3.35.3: «Rinnova accesso Apple» con la sessione ancora valida** (Simone: «ho provato a riautenticare tramite app iphone
  icloud control l'account di iclouddr simone ma non arriva nulla da apple»). Causa: la sessione di Simone è fidata fino al
  15/02/2027, quindi `icloud --username` entra in ~8 s, esce con `EXIT=0` senza chiedere il codice e Apple non manda niente.
  App, pagina web e bot dicevano comunque «Apple invia il codice a 6 cifre» e mandavano il messaggio Telegram. Ora
  `d_auth_outcome()` (`gui/app.py`) legge `/tmp/2fa.log` per al massimo 30 s: «valid» (uscito con 0 senza chiedere nulla),
  «code» (prompt `-->` o «Two-step/factor authentication required»), «error» (password rifiutata, uscita diversa da 0).
  Con «valid» la risposta è «Accesso Apple ancora valido fino al <data> (<n> giorni): Apple non chiede il codice, non serve
  fare nulla» (`d_valid_msg()`, giorni dal cookie `X-APPLE-WEBAUTH-HSA-TRUST`) e non parte nessun messaggio Telegram. Vale per
  l'app iPhone (`act_auth` in `gui/devices.py`; l'app mostra il `message` del server, nessuna modifica all'app), la pagina
  web (`/u/<nome>/auth`) e il bot (`d_outcome` in `bot.sh`, `#nome auth`); testi inglesi in `gui/i18n_en.py`; README.
  Prove: login vero su `iclouddr-sdimambro` → «valid» in 7,4 s; container usa e getta `icc-prova` (stato copiato, segreto di
  sessione nuovo, codice nuovo montato in sola lettura): POST `/u/simone-drive/auth` → messaggio «ancora valido fino al
  15/02/2027 (77 giorni)» in 7,4 s, `act_auth` per l'app → stesso testo in 3,2 s; `bash -n bot.sh` ok. Il caso «code» (sessione
  scaduta) non è provabile oggi senza buttare via una sessione valida: usa le stesse frasi della procedura guidata.
- **Changelog senza dati veri** (il repository è pubblico): nelle voci della 3.35.2 qui e in `docs/wallet/changelog-bridge.md`
  i codici di ritiro Amazon veri e il nome del prodotto sono sostituiti da descrizioni generiche. Erano pacchi già
  ritirati; i commit precedenti restano nella storia git, che non viene riscritta.
- **Wallet Shipment Bridge unito in iCloud Control** (Simone: «ma lo shipment bridge non è dentro icloud control? perche hai
  fatto una repo a parte?» → «unisci»). Finora `gui/bridge/` e `gui/wallet_orders/` erano una copia del repository privato
  `sidimam/wallet-shipment-bridge` (script di sincronizzazione; due copie, e la 3.34.3 ne aveva annullata una correzione).
  Ora il codice si modifica qui; dal repository separato arrivano: `tests/test_parsers.py`, `test_sync.py`,
  `test_wallet_orders.py` (percorsi su `gui/` e `tools/wallet-poc/poc.py`), `tools/wallet-poc/` (`poc.py`, `remote_scan.py`,
  `show_scan.py`, `config.example.json`), `docs/wallet/` (README, discovery, PoC Wallet, Parcel, ingestion, scheda
  Spedizioni, architettura, decisioni, piano Unraid e `changelog-bridge.md` con la cronologia), `.gitignore` nuovo (segreti,
  `data/`, `*.order`, `tools/wallet-poc/config.json`). Tolti i due `FONTE.txt`; aggiornati `README.md`, la docstring di
  `gui/shipments.py` e i percorsi dei documenti. Storia git NON copiata (questo repository è pubblico); prima di copiarli,
  controllati i file per dati personali: dati di prova tutti inventati; sostituiti il Team ID Apple (→ `TEAMTEST01`/
  `TEAMOTHER1` nelle prove, «team di Simone» nei documenti), un numero UPS di esempio vero e un nome di dominio non pubblico.
  Codice in `gui/` identico a quello del repository separato (7e8e11a): l'immagine non cambia. Prove: `test_parsers` 11 ok,
  `test_sync` 5 ok, `test_wallet_orders` 18 ok. Il repository privato è archiviato (sola lettura, con un avviso nel README).
- **3.35.2 in produzione** (codice nel commit `a7d0449`): build Actions ok, container aggiornato, etichetta di revisione
  `a7d0449`, `/healthz` ok.
  - Primo giro: «4 da consegnare, 1 cambiate, email 1». Il pacco Amazon da ritirare è entrato e il `.order` è
    stato mandato a Simone.
  - Ordine Wallet costruito e validato: ritiro al punto PuntoPoste, `barcode` code128 col codice di ritiro, note con termine e
    orari.
  - Pagina Spedizioni (client di prova nel container, da amministratore): codice a barre, codice di ritiro, punto e «Ritiro
    entro 14/12».
  - L'SVG di `/shipments/4/qr`, rasterizzato, è letto da libzbar come CODE128 con il codice di ritiro.
- **3.35.2: Amazon, pacchi da ritirare con codice e codice a barre** (Simone: «poi avevo detto che amazon non va monitorato ma
  invece ci sono delle spedizioni che hanno bisogno di un QR code o pin per essere ritirate e wallet non lo presenta»).
  - **Bridge 0.6.0 (`7e8e11a`)**, copiato con `sync_to_icloud_control.sh` in `gui/bridge` e `gui/wallet_orders`:
    - le email di `pickup-point@amazon.*` «Pacco pronto per il ritiro» creano il pacco con codice di ritiro, Code 128
      dell'email, punto, orari e termine;
    - «Ritirato» lo chiude; le altre email Amazon restano escluse.
  - **Scheda Spedizioni** (`gui/shipments.py`, `gui/templates/shipments.html`, `gui/i18n_en.py`):
    - per Amazon il codice a barre si disegna in Code 128 (`bridge/code128.py`, SVG) al posto del QR, con il testo «Mostra il
      codice a barre…»;
    - la mappa geocodifica solo l'indirizzo del punto, senza gli orari;
    - testo informativo aggiornato (consegnate in vista una settimana, eccezione Amazon); README.
  - **Provato:**
    - prove del bridge ok;
    - scansione vera dei 30 giorni: 1 pacco Amazon da ritirare (codice di ritiro = Code 128 dell'email) e 7 già
      ritirati non importati;
    - Code 128 disegnati letti da libzbar nel container;
    - template compilato da Jinja nel container;
    - in produzione dopo il deploy: vedi la voce successiva.
- **3.35.1: pagine più veloci + nome della spedizione con doppio clic** (Simone: «icloud control … è estremamente lento a
  cambiare pagina a caricare i dati ecc... verifica come puoi rendere il tutto piu veloce»; sulla card delle Spedizioni:
  etichetta modificabile col doppio clic, corriere subito dopo il tracking, riquadro «Rinomina» da eliminare).
  - **Misura prima** (produzione, seconda apertura): Riepilogo 2,8 s, Foto 3,6 s, Contatti 4,3 s (3,6 MB), Account 3,0 s,
    Cerca 2,2 s, Posta 1,9 s, Note 1,0 s; le altre schede sotto 0,4 s. Profilo con cProfile e tempi di ogni query
    (script in un container usa e getta con una copia dello stato).
  - **Cause:** (1) `_()` chiedeva la lingua al profilo e `accounts.load()` rileggeva `profiles.json` dal disco a ogni testo
    (Contatti: 14.243 letture = 4 s; Note 3.355); (2) query aggregate su 340.000 righe ripetute a ogni pagina, alcune più
    volte (`shared_albums` 0,5 s, fino a 3 volte in Foto; la query del Riepilogo 1,8 s); (3) `SI.connect()` rifaceva schema
    e migrazioni a ogni connessione (~30 ms); (4) Account: 4 `docker inspect` per container, `docker exec pgrep` e
    `docker logs --since 72h` (~250 ms) per persona; (5) `/app` montato da `/mnt/user/appdata` (FUSE shfs): lo stesso codice
    su una copia in `/mnt/cache` va già 2–3 volte più veloce.
  - **Correzioni:** `gui/accounts.py` legge il file una volta e solo se cambia (inode, mtime, dimensione), `peek()` in sola
    lettura per lingua e tema (`gui/ui.py`), `get()`/`load()` restituiscono copie; `gui/search_index.py`: schema una volta
    per processo, indici `items_kap(kind, account, person, date)`, `items_ext(kind, ext)`,
    `items_mailf(kind, person, account, json_extract(extra,'$.folder'))` (1,6 s a crearli sulla copia), cache `agg()` dei
    conteggi con `agg_loop` (ricalcolo in background ogni 5 min finché usati da meno di un'ora), `agg_stale()` dopo ogni
    giro dell'indice, `agg_clear()` dopo ogni POST della GUI; `gui/app.py`: le query aggregate di Riepilogo, Foto, Posta,
    Cerca e del selettore degli account passano da `SI.agg`, `inspect()` tenuto 3 s (svuotato da ogni
    `docker start/stop/restart/…`), `d_auth_running` 10 s, `drive_log_lines` legge solo le righe nuove (`--since <ultima
    lettura>`, tiene 72 ore).
  - **Spedizioni** (`gui/templates/shipments.html`, `gui/i18n_en.py`): doppio clic sul titolo → campo sul posto (Invio o
    uscita salva con la stessa azione `rename`, Esc annulla, vuoto = nome predefinito), corriere accanto al tracking,
    riquadro «Rinomina» tolto.
  - **Prova** (container usa e getta `icc-prova` su `/mnt/cache`, con una chiave di sessione propria): seconda apertura
    Riepilogo 15 ms, Foto 15 ms, Posta 34 ms, Note 42 ms, Contatti 315 ms, Cerca 57 ms, Account 146 ms (prima apertura con
    cache vuota: Riepilogo 1,7 s, Foto 1,4 s). Testo delle pagine Riepilogo (tutti e Simone), Foto, Posta, Cerca e Account
    confrontato con la produzione: identico salvo «min fa», due formati con lo stesso numero in ordine diverso e la
    dimensione di un log. Nel browser: doppio clic → «Scarpe Sofia» salvato nel titolo e nell'elenco; Esc annulla.
  - **Template Unraid** (`unraid/my-icloud-control.xml` e quello del NAS): consiglio di montare `/app` da
    `/mnt/cache/appdata/icloud-control`; sul NAS la share appdata è «solo cache», quindi stessi file.
  - **In produzione** (235bfa7, tag v3.35.1, template del NAS con `/app` su `/mnt/cache`, copia `my-icloud-control.xml.bak-3.35.1`):
    seconda apertura Riepilogo 29 ms (era 2,8 s), Foto 15 ms (3,6 s), Contatti 331 ms (4,3 s), Account 136 ms (3,0 s), Cerca
    56 ms (2,2 s), Posta 37 ms (1,9 s), Note 80 ms (1,0 s), Riepilogo di Simone 34 ms; dopo il primo giro dell'indice
    (141 s) restano 17–380 ms. Prima apertura dopo il riavvio: Riepilogo 3,4 s (indici creati in quel momento), Foto 1,6 s.
    Nessun errore nel log; pagina Spedizioni con `shRename` e senza «Rinomina». iclouddr non cambia: non serve pagine, e la
    lentezza veniva dalla GUI.
- **Meteo con Apple WeatherKit attivo** (Simone: «Sì, creala tu»). Nel portale Apple: Services ID
  `com.sdimambro.icloudcontrol.weather` («iCloud Control Meteo») e chiave «iCloud Control WeatherKit» (Key ID `F2NLMD9NL5`,
  servizio WeatherKit). Il `.p8` sta nel kit RestoreMac (`wallet-orders/`, mai in git) e nel container in
  `/app/wallet-orders/weatherkit.p8` (600), Key ID e Services ID in `/app/state/weatherkit.json` (600); nessuna modifica
  al codice della 3.35.0. Verificato: WeatherKit risponde con un Services ID come «sub» (meteo attuale di Roma e 5 giorni);
  dopo il riavvio del container il Riepilogo ha fonte «apple» con il link alle fonti e Amministrazione mostra «Apple
  WeatherKit»; `/healthz` 200.
- **3.35.0: Apple Mappe in Foto e meteo con Apple WeatherKit** (richieste di Simone: «Anche su Foto la mappa deve usare
  apple maps» e, sul meteo del Riepilogo, «anche questo usa il weatherkit»).
  - **Foto** (`gui/templates/photos.html`, `photos()` passa `mapkit`): con la chiave MapKit JS delle Spedizioni la mappa è
    Apple Mappe; i gruppi li calcola la pagina (celle di ~70 px sulla vista attuale, unite se si toccano, partendo dalle
    più grandi) perché la vista unica ha 100.866 foto con posizione, troppe per un'annotazione ciascuna. Clic su un gruppo →
    avvicina e mostra sotto le foto della zona; foto singola o tutte nello stesso punto → visore. Senza chiave, o se lo
    script di Apple non si carica, resta Leaflet + markercluster (caricati solo in quel caso). Corretto anche il pulsante ⤢:
    lo stile `position:relative` scritto sull'elemento batteva `#mapwrap.big{position:fixed}` e la mappa non andava a tutto
    schermo (errore anche prima, con Leaflet).
  - **`_photo_scope`**: segnaposto `''` invece di `null` per l'elenco vuoto delle librerie condivise, come nel Riepilogo
    3.34.0 (`not in (null)` scartava tutto); a casa non cambia niente perché Famiglia c'è.
  - **Meteo** (`gui/weatherkit.py` nuovo, `weather()` in `gui/app.py`, `templates/_admin_sections.html`, `templates/home.html`,
    `gui/i18n_en.py`): se in Amministrazione → «Meteo del Riepilogo» ci sono chiave `.p8` WeatherKit, Key ID e identificativo,
    il meteo viene dall'API REST di WeatherKit (gettone JWT ES256 firmato nel container con openssl, Team ID delle
    Spedizioni), con i codici delle condizioni tradotti e « Meteo» con il link alle fonti dei dati come chiede Apple; in
    errore torna da solo a Open-Meteo. **Non ancora attivo**: manca la chiave WeatherKit nel portale Apple.
  - Provato: container usa e getta (copia dello stato, porta 8799, senza login) nel browser integrato: Apple Mappe in Foto
    per Simone con 4 gruppi (1.272 Europa, 421 New York, 36 Thailandia, 7 California, come Leaflet), clic sull'Europa →
    7 gruppi e «In questa zona: 1272 foto», miniature caricate, ⤢ a tutto schermo (1024×768) ed Esc; vista unica 100.866
    foto in 6 gruppi, sull'Italia 23. Meteo con il client di test: senza chiave Open-Meteo come prima; con WeatherKit
    simulato testi, icone, umidità, alba/tramonto locali e attribuzione; WeatherKit in errore → Open-Meteo; sezione in
    Amministrazione presente, Key ID non valido → messaggio.
  - **In produzione** (`130ced4`, tag v3.35.0, `update_container`): /photos con Apple Mappe, Riepilogo con Open-Meteo
    (WeatherKit non configurato), sezione «Meteo del Riepilogo» in Amministrazione, `/healthz` 200, nessun errore nel log.
- 3.34.9: web service Wallet (bridge 0.5.3).
  - **Cornice chunked:** il corpo chunked che arriva dal tunnel perde la cornice dei blocchi.
  - **Verifica periodica:** `{"logs": []}` non scrive più righe nel log.
  - **Diagnosi del 30/11, dalle statistiche Cloudflare:**
    - Wallet (`financed`) ha seguito il push solo alle 09:59: lista degli ordini cambiati, poi scaricamento con risposta 304.
    - Ai push delle 11:30, 11:48, 11:50, 11:57 e 12:05 l'iPhone non ha fatto richieste, e Cloudflare non ne ha bloccata
      nessuna.
    - I `POST /v1/log` erano la nostra verifica periodica.
    - La strada del push funziona; è l'iPhone che rimanda l'aggiornamento.
  - **File:** `gui/wallet_orders/webservice.py` e le FONTE.txt.
- **Scheda «Casa» leggibile** (Simone, sullo screenshot delle automazioni: «sta roba è illegibile... rendila meglio comprensibile»). `casa_view` in `gui/devices.py`: valori ed eventi in parole (stato alimentazione/attivo → «accende»/«spegne», posizione → «apre»/«chiude»/«porta al N%», temperatura, luminosità, serratura, clima; evento interruttore 0/1/2 → pressione singola/doppia/lunga «su <pulsante>»; contatto, movimento, presenza, acqua; «al tramonto + 45 min», «alle 06:40»; giorni in italiano, «ogni giorno» nascosto), nomi italiani e inglesi delle caratteristiche (il telefono le manda localizzate; prima lo stato degli accessori non compariva mai perché cercava solo i nomi inglesi). Automazioni raggruppate (Pulsanti 96, Orari e sole 6, Sensori e dispositivi 8, Altro 5), una riga «quando → cosa fa» con il riassunto per verbo («scena «Spegni TV»: spegne 15 dispositivi; accende Faretti»), dettaglio per stanza in un elenco apribile, «(dal nome)» quando HomeKit non passa l'evento, nome originale dell'automazione in piccolo; scene con lo stesso riassunto. 70 automazioni su 115 «senza azioni»: le automazioni fatte in Casa hanno un insieme di azioni proprio («trigger owned») che l'app 1.0.0 (3) non mandava; ora il server legge il nuovo campo `actions` dell'automazione (app 1.0.0 (4)) insieme alle scene, comandi rapidi compresi, e finché manca lo dice in testa alla pagina. Provato nel container di produzione con il codice in /tmp sulla fotografia vera (pagina 200, gruppi e riassunti corretti, azioni proprie simulate lette) e a vista nel browser integrato. File: `gui/devices.py`, `gui/templates/casa.html`, `docs/bridge-api.md`.
- 3.34.8: `/v1/log` salva anche i corpi che non riconosce e, se il corpo è vuoto, le intestazioni di lunghezza
  (bridge 0.5.2).
  - **Perché:** dopo la 3.34.7 un corpo chunked mandato da Internet ancora si perdeva, mentre dentro il container veniva
    salvato. Il problema è fra il tunnel e il server.
  - **Prossimo passo:** il prossimo messaggio di Wallet dirà in che forma arriva.
  - **File:** `gui/wallet_orders/webservice.py` e le FONTE.txt.
- 3.34.7: il web service Wallet legge anche i corpi senza Content-Length (bridge 0.5.1, `392f38a`).
  - **Cosa si è visto:** dopo ogni push APNs Wallet chiama `POST /v1/log` per segnalare un errore, ma attraverso il tunnel
    Cloudflare il corpo arriva a blocchi («chunked») e andava perso. La tabella `wallet_logs` restava vuota.
  - **Prova:** da Internet un corpo normale veniva salvato, uno chunked no.
  - **Effetto:** adesso salviamo i messaggi di Wallet, che servono a capire perché non scarica gli ordini GLS consegnati.
  - **Rischio evitato:** con lo stesso difetto una registrazione con il pushToken a blocchi sarebbe stata rifiutata (400).
  - **File:** `gui/wallet_orders/webservice.py` e le FONTE.txt.
- 3.34.6: **spedizioni consegnate in vista per una settimana** (richiesta: «le spedizioni consegnate… dovrebbero restare almeno
  1 settimana»).
  - **Wallet:** l'ordine resta «aperto», con la spedizione «Consegnato», per 7 giorni, poi diventa «completato» con un
    ultimo push (`close_delivered` nel ciclo).
  - **Scheda Spedizioni:** mostra le consegnate degli ultimi 7 giorni.
  - Bridge 0.5.0 (`f6fe32a`).
  - **Osservato:** alle 11:48 e alle 11:50 APNs ha accettato i push per i due ordini GLS consegnati (200, anche con
    `apns-push-type: background` e priorità 5), ma Wallet non ha richiesto l'ordine aggiornato: sul telefono è ancora
    «Arriva oggi». Da indagare.
- **3.34.5: il log pubblico di Wallet non fa più crescere il database** (copia di wallet-shipment-bridge 0.4.3 `f1e3ead`;
  `gui/wallet_orders/store.py`, FONTE.txt). Dopo la domanda di Simone sulla sicurezza dell'eccezione WAF per `/v1`:
  `POST /v1/log` è l'unico endpoint che scrive senza token (lo vuole Apple) e salvava tutto per sempre in `wallet_logs`;
  ora restano solo gli ultimi 1.000 messaggi. Il resto di `/v1` era già a posto: dati degli ordini solo con il token casuale
  di 256 bit dell'ordine (confronto a tempo costante), nessuna richiesta `/v1/…` arriva a Flask (anche `/v1/../admin` →
  404 del web service), richieste di 64 KB al massimo. Provato con i test del bridge (17 + 10 + 5 ok).
  **In produzione** (`3bcbb3c`, tag v3.34.5): `POST /v1/log` 200, ordine senza token 401, `/v1/../login` 404,
  `wallet_logs` vuoto (nessun abuso finora), `/healthz` 200, nessun errore nel log.
- **In produzione `03107d1`** (ok di Simone: «Sì, aggiorna»), alle 11:29: nessun accesso Apple in corso nei 4 iclouddr (nessun processo `icloud --username`), copia `state/settings.json.bak-bridge-20261130`, `update_container icloud-control`, etichetta dell'immagine = `03107d1`. Verifiche: `/healthz` ok, `/api/bridge/v1/me` 401 senza token, nessun errore nel log; client di prova nel container (sessione con `login_ts`/`seen_ts`, che la scadenza delle sessioni ora richiede): `/`, `/casa`, `/devices` 200, frase nuova di Siri, iPhone di Simone (iPhone19,7, notifiche production) nell'elenco, prima fotografia di Apple Casa (1 casa, 17 stanze, 229 accessori, 17 scene, 115 automazioni); `nas_accounts` di Simone = eventi iCloud, contatti Gmail e iCloud, promemoria iCloud; confronto eventi sull'inventario vero 1.286 / 1.241, 0 e 1 mancanti.
- **Confronto dei calendari per evento, non per occorrenza** (Simone: «cerca nel calendario di iphone tutti gli eventi indietro nel tempo e ne trova 7552 mentre sul nas 1254»). Sui dati veri: 7.552 voci dal telefono = occorrenze (572 eventi ricorrenti ripetuti per ogni data; 3.524 eventi distinti) più calendari che iclouddr non copia (account di lavoro 2.656 occorrenze, Compleanni 1.171, iscrizioni Festività/Parcel/TripIt); sul NAS gli eventi ricorrenti iniziati prima della finestra risultavano «mancanti» (33). `compare("events")` in `gui/devices.py`: una voce per UID, confronto solo su account e calendari presenti anche sul NAS, UID del NAS da tutti gli eventi (non solo la finestra), `nas_count` = eventi distinti nella finestra, nuovo `skipped` ({what, count}) e `counts.occurrences`. `GET /me` dà `accounts` (account che iclouddr copia per tipo) perché l'app non mandi più calendari di altri account. Provato nel container di produzione con il codice nuovo in /tmp e l'inventario vero di Simone (sola lettura): telefono 1.286 eventi, NAS 1.241, 0 mancano sul NAS, 1 manca sul telefono («Corso mate sofia», Famiglia, 15/9/2025), non confrontati: lavoro 1.815, compleanni 390, iscrizioni 53. File: `gui/devices.py`, `docs/bridge-api.md`.
- **Scheda iPhone: frase «Rinnova l'accesso iCloud con iCloud Control»** al posto di «…Apple…», come nell'app 1.0.0 (2): Apple scarta le build se i metadati degli App Intents contengono la parola «Apple» (errore 90626). Solo testo di `gui/templates/devices.html`; container non aggiornato (va col prossimo rilascio).
- 3.34.4: **ripristinata la correzione delle Foto della 3.34.2** (`87613b6`). Il commit della 3.34.3 (`9bbe133`) l'aveva
  annullata per errore in `gui/app.py`: la versione per il commit era stata preparata prima che la sessione principale
  salvasse la 3.34.2 nello stesso clone. `app.py` ora è la 3.34.2 più i soli blocchi MapKit della 3.34.3 (verificato con
  `git diff 87613b6`). Lezione: preparare la versione per il commit subito prima del commit, mai prima di un'attesa.
- 3.34.3: **Apple Mappe (MapKit JS) nella scheda Spedizioni** (richiesta: «usa queste mappe», screenshot di Apple Mappe come in
  Parcel).
  - **Con chiave:** stile standard senza punti di interesse, percorso tratteggiato marrone, segnaposto, chiaro o scuro
    secondo il sistema. Gettone JWT ES256 firmato nel container con `openssl` (30 minuti, legato all'origine della pagina)
    alla rotta `/api/mapkit-token`, con login.
  - **Senza chiave:** resta OpenStreetMap in grigio.
  - **Procedura guidata «Configura Wallet»:** nuovo passo facoltativo «Mappe Apple», con Key ID e file `.p8` (in
    `/app/wallet-orders/mapkit.p8`, permessi 600).
  - **Prove** nel container di produzione, in una cartella temporanea: chiave EC finta, `.p8` sbagliato rifiutato,
    intestazione e contenuto del gettone giusti, firma ES256 verificata con la chiave pubblica, template compilati.
  - **Manca:** Maps ID e chiave MapKit JS nel portale Apple.
- **3.34.2: nel Riepilogo di una persona le Foto contano anche le librerie condivise del suo account** (segnalazione di
  Simone: «in foto appaiono solo le foto della libreria di Simone, ma l'account di simone scarica anche quelle di famiglia»;
  `gui/app.py` `home()`, README). La 3.34.0 escludeva sempre Famiglia dalla vista della persona. Ora, con una persona scelta,
  le foto contano tutte quelle con `person` = la persona (anche `account` = Famiglia) e allo spazio su disco della persona si
  aggiunge quello delle librerie condivise del suo account (`disk.json` le tiene a parte). La vista unica non cambia.
  Provato con il client di test su una copia dello stato: Simone 123.585 foto (3.561 + 120.024 di Famiglia), 597,4 GB;
  Daniela 3.556, Maria 30.399, Sofia 32.124 e vista unica 189.664 come prima. Commit solo delle righe di `home()`: in
  `gui/app.py` c'era anche il lavoro in corso della sessione Spedizioni (Apple Mappe), rimasto fuori.
  **In produzione** (commit `87613b6`, tag v3.34.2, `update_container`): nel container vero Simone 123.585 / 597,4 GB, gli
  altri e la vista unica come sopra, `/healthz` 200, nessun errore nel log.
- 3.34.1: **QR di ritiro di Poste e InPost letti davvero, mappa senza chiave** (richieste: «si a zbar»; screenshot della mappa
  con «API KEY REQUIRED»).
  - **zbar:** pacchetto `zbar` nell'immagine. Il bridge 0.4.2 (`7c7b126`) usa `libzbar` via ctypes con i pixel ricavati
    in Python da BMP/PNG, perché lo `zbarimg` di Alpine non apre BMP né PNG senza i moduli di ImageMagick.
  - **Wallet:** il ritiro di Poste ha ora il QR vero (codice univoco) con il PIN sotto; per InPost vale lo stesso.
  - **Mappa:** CARTO ora chiede una chiave API, quindi si torna ai riquadri OpenStreetMap senza chiave, in grigio chiaro con
    un filtro CSS, zoom massimo 13, senza pulsanti né rotella.
  - **Prove:** container usa e getta dell'immagine con `zbar`: QR BMP vero di Poste letto, PNG RGBA letto.
- **3.34.0: Foto nel Riepilogo di una persona e scadenza della sessione** (segnalati da Simone: «quando seleziono un utente
  le foto dice = 0» e «la sessione utente non scade mai»; `gui/app.py`, `gui/templates/login.html`, `gui/i18n_en.py`, README).
  - **Foto = 0 nella vista di una persona:** con una persona scelta l'elenco delle librerie condivise è vuoto e la query usava
    `account in (null)`, che in SQL vale NULL e non falso: `not (kind='photo' and NULL)` scartava tutte le foto. Ora
    `coalesce(account in (…), 0)` e le librerie condivise (Famiglia) restano sempre fuori dalla vista della persona, come
    voleva la 3.24. Provato su una copia dell'indice: Simone 3.561 (Personale + Archivio), Daniela 3.556, Maria 30.399,
    Sofia 32.124; vista unica 189.664 (con le 120.024 di Famiglia), come prima.
  - **Sessione che non scadeva:** il cookie firmato di Flask non ha un orario nel server; con «Ricordami» (spuntato di base)
    veniva rinnovato a ogni pagina per altri 30 giorni, senza il browser lo teneva riaprendo le schede. Ora
    `session_expiry` (prima di `require_login`) controlla `login_ts`/`seen_ts` scritti da `_complete_login`: senza
    «Ricordami» si esce dopo 1 ora di inattività (`SESSION_IDLE`), con «Ricordami» 30 giorni dopo l'accesso
    (`SESSION_REMEMBER`), anche usandola ogni giorno; poi «Sessione scaduta: accedi di nuovo». «Ricordami» non è più
    spuntato di base. Le sessioni aperte prima della 3.34.0 non hanno l'orario: tutti rientrano una volta.
    Provato con il client di test in un container usa e getta (copia dello stato in `/mnt/cache/appdata/icc-prova-app`):
    sessione vecchia → login; senza Ricordami attiva 10 min fa → resta, ferma da 2 h → login; Ricordami 29 giorni → resta,
    31 giorni → login; `_complete_login` scrive gli orari; `/healthz` senza accesso → 200.
    **In produzione dal 30/11 alle ~10:50** con la 3.34.1 della sessione Spedizioni (immagine `ce27deb`): nel container vero
    sessione senza orario → 302, Foto per persona come sopra, `/healthz` 200, «Ricordami» spento nella pagina di accesso,
    nessun errore nel log.
- **Scheda iPhone: frasi di Siri uguali a quelle dell'app** (`gui/templates/devices.html`, rimasto fuori dalla 3.33.0 perché
  modificato dopo il suo commit). Le frasi della sezione «Comandi Rapidi e Siri» ora sono quelle vere dell'`AppShortcutsProvider`
  dell'app iPhone (`icloud-control-ios`): «Rinnova l'accesso Apple con iCloud Control», «Sincronizza iCloud Control», «Fotografa
  Casa con iCloud Control», «Controlla la copia con iCloud Control». Solo testo del template, nessun codice. Provato con la
  pagina generata dal client di test (anteprima nel browser integrato). In produzione: chiave APNs del team copiata in
  `/app/state/bridge/apns/AuthKey.p8` (600) con `devices.save_apns` e `bridge` in settings.json; prova dal container vero:
  Apple accetta chiave e topic `com.sdimambro.icloudcontrol` (risposta `BadDeviceToken` a un token finto). Container non
  aggiornato: aspetta l'ok di Simone.
- **3.33.0 in produzione** (ok di Simone, 30/11 alle 10:26): push di `b3b29cc`, immagine costruita da GitHub Actions,
  container aggiornato con `update_container` di Unraid (template di casa invariato, mount `/appdata`, `/photos`,
  `/documents`); copie `config.json.bak-3.33.0` e `state/settings.json.bak-3.33.0`. Verifiche: nessun codice di
  installazione e procedura non attiva (la casa ha profili e utenti); destinazioni lette dai mount = `/mnt/user/documents`,
  `/mnt/user/media/photos`, `/mnt/user/appdata` come prima; bot avviato con le chat di casa; da un client di prova dentro il
  container, come admin, /, /files, /calendar, /photos, /mail, /shipments, /casa, /devices, /account e /new rispondono 200,
  con il meteo di Roma; `/api/bridge/v1/status` risponde 401 senza token; festività riscaricate; primo giro delle spedizioni «3 da consegnare» come prima; nessun errore nel log.
- Copia di `bridge/` da wallet-shipment-bridge 0.4.1 (fuso orario dalla variabile `TZ`): solo codice copiato, nessun
  rilascio a parte (andrà con la prossima versione).
- 3.33.0: **installabile da zero da chiunque, con procedura guidata di primo avvio** (richiesta di Simone: «se qualcuno
  vuole implementare la mia soluzione icloud-control + iclouddr deve avere la possibilità di farlo con le sue credenziali,
  certificati, tunnel ecc… magari introduci un walkthrough nei containers o wizard che spiega passo passo cosa occorre…
  le destinazioni finali su Unraid devono essere scelte durante il wizard che le passa quindi al iclouddr»).
  - **Procedura guidata** (`gui/setup_wizard.py`, `templates/setup.html`): solo su installazione nuova e non configurata
    (nessuna password, nessun utente, mai conclusa), mai dopo un aggiornamento. Codice di installazione nel log, poi:
    amministratore, luogo (Open-Meteo, festività Apple per paese), Telegram facoltativo (`getMe`, chat da `getUpdates`,
    token in `state/telegram.json` 600), cartelle (`config.json` → `destinations`), persona e container iclouddr, primo
    accesso Apple dal browser (password nel portachiavi del container via stdin, codice dalla FIFO), posta e calendari,
    indirizzo pubblico e tunnel con il collegamento a `/shipments/setup` (logica Wallet non toccata), riepilogo. Menu
    nascosto durante la procedura; dopo, pagine in Amministrazione → Installazione e «Primo accesso Apple» nella scheda
    della persona.
  - **Niente valori di casa:** percorsi dai mount veri (`self_mounts` via `docker inspect`, `host_to_local`,
    `_local_to_host`, `reachable`, `local_root`, `person_paths`, `mkdirs_owned` che dà 99:100 anche alle cartelle
    intermedie); profili predefiniti vuoti; `config.example.json` vuoto; meteo, festività e Immich senza valori di Roma
    (`settings.json` → `site`); `TZ` predefinito UTC; nomi tolti da esempi, commenti e traduzioni; `SH.ROOT` delle
    Spedizioni dalla cartella dei documenti. `iclouddr_config.py` = `make_config.py` di iclouddr 0.2.14 (`--ignore`,
    niente `Home`/`Documents/Claude` di serie). Nuova creazione persona `create_drive()` riusata da «Nuovo utente» e dalla
    procedura, con immagine predefinita iclouddr 0.2.14.
  - **Template Unraid vuoto** `unraid/my-icloud-control.xml` (mount unico `/mnt/user`, Telegram facoltativo, nessun
    segreto); `icloud_2fa_autostart.sh` con percorsi e chat in variabili; `bot.sh` legge `state/telegram.json` e aspetta
    se non c'è un token.
  - **Corretto** (c'era già prima): `pgrep -f "icloud --username"` dentro `sh -c` trovava la shell stessa, quindi
    «autenticazione in corso» risultava sempre vera (GUI e bot); ora `[i]cloud --username`.
  - **Incidente:** una versione intermedia di questo lavoro è finita nel commit `7a55768` (3.32.1) della sessione
    Spedizioni ed è andata in produzione alle 09:59: produzione sana (indice, bot, spedizioni), solo meteo e festività
    mancanti, rimessi in `settings.json` → `site` dalla sessione Spedizioni.
  - **Prove:** sul Mac (container locale, appdata vuoto, italiano e inglese, rifiuti, ruoli, aggiornamento di
    un'installazione esistente) e su Unraid in container di prova poi tolti (`icloud-control-test` porta 8788, appdata
    vuoto, iclouddr 0.2.14 di prova, Apple ID finti): elenco completo in `docs/installazione-da-zero.md`. Non provati un
    accesso Apple riuscito e un bot Telegram vero.
  - File: `gui/app.py`, `gui/setup_wizard.py`, `gui/templates/setup.html`, `gui/templates/{base,new,_admin_sections,_person_manage,_user_card,account_form}.html`,
    `gui/accounts.py`, `gui/config.example.json`, `gui/iclouddr_config.py`, `gui/i18n_en.py`, `gui/search_index.py`,
    `bot.sh`, `Dockerfile`, `unraid/my-icloud-control.xml`, `unraid/icloud_2fa_autostart.sh`, `README.md`,
    `docs/installazione-da-zero.md`.
- 3.33.0 (stessa versione, sessione «Apple Kits»): **App iPhone «iCloud Control», scheda «Casa» e orologio di Apple** (richieste di Simone: «facciamo tutti e 5 i punti ed integrali nella parte anche di wizard», «icloud-control e iclouddr devono essere sincronizzati ntp di apple», «aggiungi anche eventuali TAB per comandi rapidi», «una fotografia di Apple Casa… in un tab dentro icloud-control»). Nuovo `gui/devices.py`: API `/api/bridge/v1` (app Flask separata davanti alla GUI, fuori dal login; token per dispositivo, solo SHA-256 in /app/state/bridge/devices.json; contratto in `docs/bridge-api.md`) per collegamento con QR monouso, stato dei container, rinnovo 2FA (auth/code), sincronizza ora, push APNs (chiave token del team, curl HTTP/2), fotografia di Apple Casa, inventari di Foto/Contatti/Calendari/Promemoria con confronto contro l'indice del NAS e dati per il ripristino selettivo (che fa il telefono); registro senza contenuti. Schede «Casa» (`/casa`: stanze, accessori con entità HA, scene, automazioni, differenze fra fotografie, ricerca, esportazione JSON) e «iPhone» (`/devices`: collega, dispositivi, Comandi Rapidi e Siri, controllo di completezza, orologio, chiave APNs); passo «App iPhone» nella procedura guidata; avviso sul telefono quando una sessione Apple scade fra ≤3 giorni; controllo dell'ora: scarto del NAS da time.apple.com (SNTP) e dei container iclouddr (Unraid ora usa time.apple.com/time.euro.apple.com, RepoCasa `6779032`). Provato in un container usa e getta dall'immagine attuale con la `gui` nuova e copia dello stato (40 prove ok: collegamento e codice monouso, permessi admin/utente, stato dei 4 container veri 77/77/70/70 giorni, orologio 0,4–3 ms, fotografie di Casa con deflate-raw e differenze, confronto con elementi finti trovati solo quelli, vCard/evento/promemoria per il ripristino, revoca, registro senza contenuti); chiave APNs del team accettata per `com.sdimambro.icloudcontrol` in sandbox e produzione (BadDeviceToken su token finto). File: `gui/devices.py`, `gui/templates/casa.html`, `gui/templates/devices.html`, `gui/ui.py`, `gui/app.py`, `gui/templates/base.html`, `gui/setup_wizard.py`, `gui/templates/setup.html`, `docs/bridge-api.md`, `docs/apple-kits-valutazione.md`, `README.md`.
- 3.32.3: **codici e QR di ritiro** (richiesta: «a volte le spedizioni mandano anche un QR code o un Codice per il ritiro,
  integralo in wallet e icloud-control»).
  - **Scheda:** riquadro «Codice di ritiro» con il PIN in grande e il QR, generato dal testo per BRT (libreria `qrcode`)
    oppure immagine originale dell'email per Poste e InPost. Nuova rotta `/shipments/<id>/qr`, che legge solo file sotto
    la cartella della posta.
  - **Wallet:** nel ritiro c'è il barcode QR quando il contenuto è noto, il PIN nelle note sempre.
  - **Ciclo:** prova a leggere i QR allegati con `zbarimg` se è installato (oggi non c'è: serve l'ok per il pacchetto zbar).
  - Bridge `707a2a1`.
  - **Prova** nel container di produzione, su una copia del database in `/tmp` poi cancellata: Sofia Poste PIN e QR
    BMP serviti, ordine valido con il PIN nelle note, template compilato.
- 3.32.2: **riquadro Spedizioni nel Riepilogo e mappa più leggera** (richiesta: «manca nel riepilogo il riquadro
  spedizioni. la mappa deve essere a livello semplice senza troppi dettagli per non caricare troppo»).
  - **Riepilogo:** il riquadro mostra quante spedizioni sono da consegnare per la persona scelta (o per tutte), con «N ·
    In consegna oggi» / «Da ritirare» / «Problema», e porta alla scheda. `SH.summary()` è la funzione globale di
    template `ship_summary`.
  - **Mappa:** stile chiaro CARTO Positron, zoom fra 4 e 13, niente pulsanti né zoom con la rotella, altezza 240 px.
  - **Prove** nel container di produzione, senza modificarlo: compilazione Jinja dei due template; `summary` dà Vista
    unica 3 (2 in consegna oggi, 1 da ritirare), Simone 2, Sofia 1.
  - **Rimedio al commit `7a55768`:** in quel commit era finito per errore il lavoro a metà della sessione «installazione
    da zero», con meteo e festività spostati in `settings.json → site`. Rimessi in produzione place Roma, 41.85/12.49 e
    festività `it_it` di iCloud (copia `settings.json.bak-20261130-site`). Da qui i commit di questa sessione contengono
    solo i suoi file e le sue righe (indice costruito a mano, nessun `git add -A`).
- 3.32.1: **niente identificativi dei dispositivi Wallet nei log** delle richieste (`/v1/devices/<id>` diventa
  `/v1/devices/…`, filtro sul logger `werkzeug`). In produzione con la 3.32.0, dopo il Bypass Access su `/v1` creato da
  Simone:
  - email con gli ordini inviate alle 09:51 (Simone 2, Sofia 1);
  - l'iPhone di Simone ha registrato i due ordini GLS alle 09:53–09:54 (201) e li ha scaricati (200);
  - un push di prova senza modifiche è stato accettato da APNs (200), ma Wallet non ha ricontattato il servizio entro 2
    minuti: da verificare con il primo cambio vero (consegna GLS).
- **Decisione annotata: scheda «Casa»** (richiesta: «annota sicuramente questo: una fotografia di Apple Casa… in un tab dentro icloud-control»). `docs/apple-kits-valutazione.md`: la fotografia di Apple Casa (stanze, accessori, scene, automazioni, collegamento alle entità di HA, differenze fra fotografie) è confermata e si vedrà in una scheda «Casa» di iCloud Control, condivisa da tutti i profili; aggiornati §0, scheda HomeKit, fase 4 del piano e domanda 6. Solo documento, nessun codice. Valutazione iniziale nel commit `7a5d9a7`.
- 3.32.0 (commit `cfa3f87`, in produzione dal 30/11/2026 alle 10:00 circa): **scheda Spedizioni e Apple Wallet Orders**.
  - **Richieste:** «il tunnel deve vivere in icloud-control», «aggiungere un tab con le spedizioni con le stesse logiche
    degli altri tab (filtri, utenti, tipo di spedizioniere, link alla pagina dello spedizioniere, tracking su mappa)», «la
    logica del tab deve essere uguale a quella di parcel», «tutto deve funzionare solo con gli ordini ancora da
    consegnare», «deve essere implementato come container vuoto… con le sue credenziali, certificati, tunnel».
  - **Nuovi file:** `gui/shipments.py` (ciclo ogni 15 minuti: posta → spedizioni da consegnare → eventi GLS → push APNs
    → email con `.order`; web service `/v1/*` instradato prima di Flask), `templates/shipments.html` (elenco, dettaglio,
    cronologia, mappa Leaflet), `templates/shipments_setup.html` (procedura guidata Wallet in 6 passi).
  - **Modifiche:**
    - `geocode_q()` estratta da `/api/geocode` e riusata dalla mappa;
    - icone `truck`, `map`, `box`;
    - scheda nella barra e nella colonna delle persone;
    - 87 traduzioni inglesi;
    - `openssl` nell'immagine (firma PKCS #7 e generazione della CSR).
  - **Codice copiato:** `gui/bridge/` e `gui/wallet_orders/` da `sidimam/wallet-shipment-bridge` `0dde08e`, più il
    controllo della freschezza che conta anche gli eventi del corriere.
  - **Prove** in un container di test separato (porta 8797, copia della configurazione e dell'indice, posta in sola
    lettura, niente `docker.sock`, email spente):
    - login, `/shipments`, `/shipments/setup`: 200. `/v1/log` 200, ordine senza token 401, scheda senza login 302;
    - giro vero: 255 messaggi in 3,9 s, 3 spedizioni da consegnare, le 2 GLS portate a «In consegna oggi» dalla
      pagina del corriere (4 eventi ciascuna);
    - 3 download `.order` 200 `application/vnd.apple.finance.order`, con webServiceURL stabile e «Monitora» sulle
      pagine pubbliche;
    - mappa: Ardeatina → Roma geocodificati e disegnati (vista nel browser integrato);
    - primo avvio da zero: `/v1` 404 senza configurazione, CSR generata nel container (chiave 600, non
      sovrascrivibile), WWDR G4 scaricato, certificato di un altro account segnalato con 3 problemi.
  - **Rilascio:** template salvato in `my-icloud-control.xml.bak-20261130`, `settings.json.bak-20261130`; certificato
    in `/mnt/user/appdata/icloud-control/wallet-orders` (600). Primo giro in produzione: 3 spedizioni da consegnare in
    4,1 s. Le email aspettano: `/v1` da Internet risponde 302 (Access senza Bypass).
  - **Cautela aggiunta prima del rilascio:** le email con l'ordine partono solo se `<indirizzo>/v1/log` risponde 200 da
    Internet (controllo ogni 30 minuti).
- **Valutazione dei framework Apple (fase 1 della specifica «Integrazione Apple SDK in iCloud Control e iCloudDR»)**, solo documento, nessuna modifica al codice né alla produzione. Nuovo `docs/apple-kits-valutazione.md`: discovery (iCloud Control, iclouddr, servizi di casa che coprono già parte del catalogo), matrice AS IS / TO BE di 24 framework (SDK minimo, entitlement e chiavi Info.plist, Italia, cosa si legge e scrive davvero, verdetto e fase), blocchi reali, ADR-001 (app privata «iCloud Control» per iPhone che parla con `/api/bridge/v1`, token per dispositivo, iclouddr invariato), piano a fasi rivisto e domande per Simone. Fonti: documentazione Apple dagli indici JSON di developer.apple.com e App Review Guidelines (16/10/2026), letti il 30/11; SDK 27.2 di Xcode 27.2. Prova: i 45 link alla documentazione Apple risolti uno per uno (tutti esistono). Wallet e Spedizioni restano all'altra sessione. File: `docs/apple-kits-valutazione.md` (nuovo), `README.md` (rimando), `changelog.md`.

## 2026-11-27
- 3.31.0: **scheda della persona: collegamenti, sospensioni finite ed errori spiegati** (richieste: «che significa in iclouddr sospeso il 11/11 01:17: troppi blocchi?» → «sì, e poi voglio che se clicco sulle icone o i nomi vado nell'apposita sezione»; «anche icloud apple mi dà errore»). (1) Icona e nome di ogni servizio sono link alla sua sezione già filtrata: iCloud Drive → File della persona, Foto, Note, Promemoria → con `person`, Posta/Calendario/Contatti di un account → con `person` e `acct=Persona/Account` (es. Gmail di Simone → Contatti con l'account Gmail scelto); le librerie Immich aprono Foto (Famiglia, condivisa, apre quella). Tolto in `home()` il vecchio ciclo che metteva in `sv["href"]` `/search?kind=file` per il Drive e sovrascriveva i link nuovi. Righe spente senza link. (2) «Riavvio automatico»: `ah_view` calcola `paused_until` con la stessa regola di `ah_check` (AH_MAXR riavvii nelle ultime 6 ore): rosso «sospeso fino alle …» solo mentre la sospensione è in corso; dopo «attivo · ultima sospensione il …, finita» (prima «sospeso il 11/11» restava rosso per settimane come ultimo evento). (3) Errori degli account collegati per servizio: con iclouddr ≥ 0.2.13 legge `errors` di pim-status.json (posta, calendario, contatti), altrimenti `error` dell'account; la riga mostra il conteggio e «ultimo giro non riuscito: …» senza gli avvisi IMAP di mbsync. La causa dell'«errore» di Simone era in iclouddr (cartella di posta spostata, sistemata nella 0.2.13). `ICLOUDDR_IMAGE` predefinito → iclouddr 0.2.13. Provato in un container usa e getta dall'immagine 3.30.0 con la `gui` nuova, copia dello stato in /mnt/cache/appdata/icc-prova-app e client di test di Flask: `/` 200, 33 link e tutte le pagine di arrivo 200, File apre la persona giusta (START «Simone»/«Daniela»), Posta con «Simone/iCloud» selezionato, Daniela e Simone «ultima sospensione … finita», errore mbsync mostrato nelle righe. File: `gui/app.py`, `gui/templates/_user_card.html`, `gui/templates/base.html`, `gui/i18n_en.py`, `README.md`.

## 2026-11-25
- 3.30.0: **riassunto pubblico dello stato dei servizi per Homepage** (richiesta: «e su questo invece lo stato dei servizi apple/google/microsoft», sulla carta iCloud Control di Homepage). Nuovo `GET /api/svc_summary`, senza login come `/healthz` (solo dati delle pagine di stato pubbliche, nessuna persona né account): per `apple`, `google`, `microsoft` restituisce `state`, `text` («regolare», «problema · Mail di iCloud», «non raggiungibile»…) e `problems` (servizi seguiti non regolari), più `when`; usa la stessa cache di 5 minuti di `svcstatus.py`, `Cache-Control: no-store`. Homepage lo legge con un widget `customapi` (RepoCasa `config/homepage/services.yaml`). Provato in un container usa e getta dall'immagine 3.29.0 con la cartella `gui` nuova e il client di test di Flask: dati veri → tre «regolare»; stato simulato (Mail di iCloud interrotta, Google senza risposta) → «interruzione · Mail di iCloud», «non raggiungibile»; `/admin/services` senza login → 302. File: `gui/app.py`, `README.md`.

## 2026-11-23
- 3.29.0: **avvisi Telegram sui servizi esterni** (richiesta: «sì, aggiungilo… solo sul bot»). `svc_loop` ogni 5 minuti chiama `svc_check`: per i servizi usati, avviso 🔴/🟠 quando passano a interruzione/problema (con testo, inizio, chi lo usa e link) e ✅ quando tornano regolari; stato in `/app/state/svc_alerts.json`; una fonte muta conserva lo stato di prima (niente falsi «di nuovo regolare»). Invio solo con `svc_private_chat()` = chat delle notifiche se è privata (id positivo); nessun ripiego su `default_chat_id` (il gruppo). Ore silenziose: in coda come gli altri avvisi. Interruttore «services» in Notifiche Telegram. Provato nel container con stati simulati e invio finto: dati veri nessun avviso; interruzione → 🔴; ripetuta → niente; Apple muta → niente; problema → 🟠; regolare → ✅; Microsoft (non usato) e «info» → niente; gruppo impostato → nessuna chat. File: `gui/app.py`, `gui/templates/_admin_sections.html`, `gui/i18n_en.py`, `README.md`.
- 3.28.0: **stato dei servizi in Amministrazione** (richiesta: «sotto Profilo e Amministrazione (solo per amministratori) lo status dei servizi degli utenti configurati: apple, google, microsoft…»). Nuovo `gui/svcstatus.py`: fonti pubbliche senza chiavi, verificate dal container (Apple JSON dei servizi con eventi; Google `incidents.json`, orari UTC; Microsoft `m365Consumer`), lette in parallelo, cache 5 minuti per lingua, una fonte che non risponde diventa «non raggiungibile» senza bloccare le altre. `/admin/services` (solo admin) restituisce il riquadro `_svc_status.html`, caricato via fetch in testa alle sezioni di amministrazione con un riassunto nel titolo (tutto regolare / problemi / interruzione). Chi usa cosa da `cfg()` e dagli account collegati. Provato col client di test nel container: dati veri (tutto regolare, 0,3 s; dalla cache 0,09 s), nomi Apple in inglese riconosciuti, guasto simulato (Mail di iCloud interrotta, Gmail con problema, Microsoft 503) con sezioni aperte e riassunto «interruzione». Codice nel commit `22ba29b` (tag v3.28.0); README e questa voce nel commit successivo. File: `gui/svcstatus.py` (nuovo), `gui/templates/_svc_status.html` (nuovo), `gui/templates/_admin_sections.html`, `gui/app.py`, `gui/i18n_en.py`, `README.md`.
- 3.27.0: **selettore dell'account in tutte le schede** (richiesta: «ovviamente questo andava riportato per tutto: promemoria, foto, mail, notes»). Funzione comune `acct_scope()` e blocco `_acctsel.html` accanto ai filtri in Posta, Calendario, Contatti, Promemoria, Note e Foto (in Foto etichetta «Libreria», al posto del menu degli album; `?album=` dei vecchi collegamenti funziona ancora). Calendario: `cal_acct()` filtra i calendari e `/api/events` riceve `acct`; un calendario condiviso conta per ogni persona che lo vede (prima prova: con Simone/iCloud a novembre 1 evento su 147, perché i condivisi erano esclusi; dopo 83). I collegamenti a cartelle e liste di Posta, Note e Promemoria e la ricerca dei Contatti tengono `acct`. Provato col client di test nel container su ogni scheda: Posta, Calendario (opzioni 5.160/4.963/5.613/5.493 = indice), Contatti Simone · Gmail 3.614 da 3.672, Promemoria Sofia, Note Maria 122, Foto Simone · Famiglia 119.782, valore estraneo ignorato. Files invariato (navigazione per cartelle). File: `gui/app.py`, `gui/templates/_acctsel.html` (nuovo), `contacts/mail/calendar/notes/reminders/photos.html`, `gui/i18n_en.py`, `README.md`.
- 3.26.0: **selettore dell'account nei Contatti** (richiesta: «non si distingue quali sono presenti nell'account icloud e quali in google»). Accanto ai filtri un menu con «Tutti gli account», per ogni persona «tutti gli account» (se ne ha più di uno) e ogni account con il numero di schede, raggruppati per persona; cambia la pagina appena si sceglie. «Presente in» ora dice persona e account (es. «Simone · Gmail») e le schede collegate hanno l'account nel titolo. L'unione delle persone (stessa e-mail o telefono) avviene dopo il filtro, quindi dentro un account conta solo quell'account. Provato col client di test di Flask nel container (copia di `gui` con i file nuovi, utente admin in sessione): tutti 4.218 persone da 4.990 schede; Simone · Gmail 3.614 da 3.672; Simone · iCloud 91 da 91; Simone tutti gli account 3.651 da 3.763; vista Dettagli e lingua ok. File: `gui/app.py`, `gui/templates/contacts.html`, `gui/i18n_en.py`, `README.md`.
- 3.25.7: le persone nuove nascono con iclouddr 0.2.12, che copia i contatti degli account Gmail (CardDAV di Google con la password per app). Con la 0.2.11 un account Gmail con solo «Contatti» restava «in attesa» per sempre: è successo a «Gmail - Simone», aggiunto da «Account collegati» il 23/11. I quattro container esistenti sono già passati alla 0.2.12 (template Unraid aggiornati, backup `.bak-20261123`). File: `gui/app.py` (`ICLOUDDR_IMAGE` predefinito), `README.md`.

## 2026-11-16
- Nuovo `changelog.md`: storia ricostruita dai commit (strumento `tools/changelog_da_git.sh` della cartella Claude); da qui in poi ogni commit aggiunge la sua voce in cima.

## 2026-11-12
- 3.25.6: Pulizia, la preparazione gira in background (il pannello non resta fermo su «Analisi in corso») e l'elenco di iCloud si risolve per radice invece che file per file (Sofia da 145 a 18 s) (`1965eef`)
- 3.25.5: nuove persone con iclouddr 0.2.11 (avvio senza chown ricorsivo dei mount) (`956200f`)
- 3.25.4: contatti con la loro frequenza (PIM_CONTACTS_INTERVAL, 24 ore), note e promemoria ogni 24 ore; nuove persone con iclouddr 0.2.10 (`fda3bbe`)
- 3.25.3: Posta, la Pulizia propone solo le copie doppie che esistono solo sul NAS (stato di mbsync), i doppi anche su iCloud diventano un elenco; Calendario, doppioni solo nello stesso calendario e nomi dei calendari al posto degli id (`ea6ce61`)
- 3.25.2: Posta, doppioni solo nella stessa cartella (lo stesso messaggio in due cartelle non è un doppione); spiegazioni: un file eliminato che fosse ancora su iCloud viene riscaricato (`27caf46`)
- 3.25.1: icona del Cestino nella barra delle schede, il cestino si apre da qualunque scheda (`828eb9e`)
- 3.25.0: Pulizia anche in Foto e Posta (doppioni, cancellati da iCloud o dal server) e doppioni su iCloud per Note, Promemoria, Calendario e Contatti; Cestino con elenco, ripristino nel posto originale e svuotamento; nomi dei gruppi più chiari (`515eeb7`)
- 3.24.1: Pulizia, un file non più su iCloud è un doppione solo se la copia identica resta (su iCloud o fuori dalla copia), mai un altro file non più su iCloud (`315f63d`)
- 3.24.0: colonna delle persone in ogni scheda, Utenti dentro il Riepilogo con vista per persona, gestione in Profilo e amministrazione, Pulizia in Files (doppioni e file solo sul NAS) (`5bdcb80`)
- 3.23.0: account collegati in «Il mio profilo» (esempi col nome della persona, spiegazioni dietro la i); profilo e amministrazione in un'unica scheda (`43f5b8d`)
- README: attribuzione dell'icona (Andrean Prabowo, Flaticon) (`28f85a6`)
- 3.22.0: iCloud Dashboard diventa iCloud Control (repo, immagine ghcr.io/sidimam/icloud-control, container e appdata icloud-control); nuova icona su sfondo bianco (`5bb30ea`)

## 2026-11-09
- README: accesso da fuori su icloud.manieridimambro.it dietro Cloudflare Access (`214f800`)
- 3.21.1: «copia in più sul NAS» per le varianti nome__… rimaste da un vecchio schema di nomi quando su iCloud la stessa foto c'è con un altro nome (23 delle 40 di Daniela) (`a685690`)
- 3.21: icona su iCloud / solo sul NAS in ogni scheda (dall'elenco di iclouddr 0.2.9 per file e foto, dall'account per posta, calendari e contatti); nuovi utenti con iclouddr 0.2.9 (`98ed455`)
- 3.20.1: file manager, le operazioni in background non leggono più la sessione (annulla non veniva registrato con i profili attivi); avviso nella copia di iCloud ricavato dalla cartella di Drive (`559bd6c`)
- 3.20: file manager nella scheda Files (uno o due pannelli, selezione multipla, copia/taglia/incolla, sposta, rinomina, nuova cartella, cestino con annulla/ripeti, anteprima, ordinamenti) (`71e9ece`)

## 2026-11-08
- README: autoheal 3.19.4 e chat degli avvisi (`74c2ce9`)
- 3.19.4: avvisi Telegram leggibili (niente \u e \n letterali); autoheal senza la regola «lento e quasi fermo» che riavviava giri sani, limite di 4 h solo se il giro non scarica (`1eff9de`)

## 2026-11-07
- 3.19.3: foto non iCloud in media/photos/<persona>/Archivio indicizzate come personali (`1d31ba7`)

## 2026-11-06
- 3.19.2: nuovi utenti con iclouddr 0.2.8 (`0ef54e7`)
- 3.19.1: riavvio automatico anche per i giri lunghi il doppio del solito con il programma quasi fermo (blocco di Sofia del 6/11) (`0ad2acb`)
- 3.19: chiavi Immich (asset.read) per libreria aggiunte con + dalla scheda dell'utente; ricerca mista API/lettura diretta che copre sempre tutte le foto (`d313721`)
- 3.18: scheda Files, selettore di vista in ogni scheda, nuovo ordine delle schede, ora e meteo nel Riepilogo, nome vero prima del numero nei contatti uniti (`4a5bb82`)
- 3.17: descrizioni dietro la «i» con popup; ricerca foto su tutta la famiglia (chiavi Immich dedicate asset.read, una per utente, oppure lettura diretta dell'analisi di Immich) (`b5d9b95`)
- 3.16.1: foto in media/photos/<persona>/iCloud/<libreria> (default di Nuovo utente e documentazione) (`2a1ade1`)
- 3.16: Utenti in stile pannello iCloud (Account › servizi › percorsi, barra dello spazio), disposizione orizzontale/verticale, niente nome del container nei titoli (`7e4d3c0`)
- 3.15: ricerca di cosa c'è nelle foto tramite Immich (chiave API in Amministrazione); ⓘ sulle miniature; pannello informazioni chiudibile restando sulla foto (`922a6e4`)
- 3.14: fusi orari (TZID degli eventi, scelta del fuso), data di oggi nel Calendario, festività italiane di Apple, campo Cerca in Note/Promemoria/Posta/Calendario, nomi dei contatti dal campo N, numeri senza nome e numeri ripiegati (`c7a0b36`)
- 3.13: calendari condivisi riconosciuti e mostrati una volta sola; voce Famiglia in Calendario e Promemoria come in Foto (`2b59651`)
- 3.12.1: menu Promemoria → Utenti → lente di Cerca (solo icona); nuovi utenti con iclouddr 0.2.7 (`5a2b9af`)
- 3.12: pagina Riepilogo con anelli, spazio su disco vero e dettagli per persona; log con ricerca e filtri in Amministrazione; filtri (nome, estensione, date, ordinamento, ordine) in tutte le schede; indice della posta più veloce e salvato a blocchi (`aabfdf8`)
- 3.11.1: l'indice legge posta, calendari e contatti dalla cartella vera dell'account (iCloud/…) e toglie quelli del percorso vecchio; cartelle e liste filtrate anche per persona (Note, Promemoria, Posta) (`b122fb3`)

## 2026-11-05
- 3.11: note, promemoria e file di iCloud Drive condivisi in blu (da iclouddr 0.2.6); scheda Foto con filtro Tutti, Famiglia e persone (`8177a87`)
- 3.10: riavvio automatico basato sulla CPU del solo programma iclouddr; Nuovo utente con la configurazione unica (iclouddr_config.py) e iclouddr 0.2.5 (`44ecc34`)
- 3.9.3: account «in corso» con i messaggi già scaricati; il riavvio automatico ignora i contatori azzerati dopo un riavvio (`d7a20fd`)
- 3.9.2: il visualizzatore mostra subito la miniatura e poi la versione nitida; precarica la foto prima e dopo (`ad1aa7b`)
- 3.9.1: il visualizzatore delle foto si apre sopra la mappa (strati di Leaflet isolati) (`639a7f5`)
- 3.9: foto nell'indice, galleria e visualizzatore, mappa con raggruppamenti e drill-down, miniature (vips/ffmpeg) e metadati (exiftool) per ogni file (`ca2cd9f`)
- 3.8.4: Nuovo utente con iCloud Drive in documents/<Persona>/iCloud/iCloud Drive (`484bb94`)
- 3.8.3: cartella dell'account = nome del servizio (iCloud, Gmail, Outlook), etichetta solo per i doppioni (`b4314bb`)
- 3.8.2: Nuovo utente con iclouddr 0.2.2 (`8848bd9`)
- 3.8.1: Nuovo utente con iclouddr 0.2.1 (`bb2c7ab`)
- 3.8: Nuovo utente crea il container con ghcr.io/sidimam/iclouddr (PIM, cartella iCloud e della persona) (`68c02e7`)
- 3.7: schede Calendario (viste, colori, ricorrenze, mappa), Posta, Contatti uniti; anteprima dei file; Esci nel profilo (`d8032cc`)
- 3.6: indice iclouddb (SQLite FTS5) e schede Cerca, Note, Promemoria (`c99d0e9`)
- 3.5: account collegati (iCloud, Gmail, Outlook, IMAP) nella scheda utente, Sincronizza ora, stato di posta/calendari/contatti (`fd84498`)
- 3.4: ruoli Amministratore/Utente (l'utente vede solo il proprio container) (`1a9d677`)
- 3.3: sezione «Cosa scarica» nella scheda utente (Drive, Foto, Note, Promemoria, Posta, Calendario, Contatti con cartelle, frequenza e ultimo giro) (`036d088`)
- 3.2.1: stato del modulo PIM (note e promemoria) nella scheda utente (`8b94c4f`)
- 3.2: grafica in stile Apple con sezioni ripiegabili, tema chiaro/scuro/sistema, italiano/inglese, prefisso ICLOUD: nei messaggi Telegram (`112973c`)
- 3.1: recupero dell'accesso con codici monouso e codice Telegram nella chat privata del profilo (`d6d6941`)
- 3.0: iCloud Dashboard (ex icloud-dispatcher): profili con password e 2FA TOTP, scheda Amministrazione con notifiche, nuova icona (`7a85e76`)

## 2026-11-04
- Notifiche Telegram configurabili dal template: chat, avvisi di riavvio e di blocco, ore silenziose con riepilogo (`fff86fc`)

## 2026-11-03
- Riavvio automatico dei container iCloud Drive bloccati a metà giro (rete e CPU ferme o giro troppo lungo), max 3 in 6 ore (`e5ec7c4`)
- GUI più veloce: una sola lettura dei log per container, in parallelo e in cache 15 s (`f8ed7e5`)
- Nuovo utente: solo container iclouddr (iCloud Drive + foto personali facoltative), niente più creazione di container icloudpd (`ba5b626`)
- GUI: pagina Password e variabile GUI_RESET_PASSWORD per reimpostare la password dimenticata (`32676fc`)
- GUI: accesso con utente e password (GUI_USER, GUI_PASSWORD_HASH), sessione persistente, limite ai tentativi (`b8676bd`)
- GUI e bot: log per utente, stato dei giri di sincronizzazione con avviso di blocco, azioni rapide avvia/ferma/riavvia (`f519e15`)

## 2026-10-23
- iCloud Drive: giorni alla scadenza dal cookie di fiducia X-APPLE-WEBAUTH-HSA-TRUST (~90 gg) invece di 30 meno l'eta' del file di sessione (che l'app riscrive di continuo) (`80cf838`)
- Icona quadrata per i container iCloud Drive (assets/icloud-drive.png) al posto di quella non quadrata (`cc42b0c`)
- README: cartelle Docker con FolderView3 (`a3f124e`)

## 2026-10-22
- Nuovi container iCloud Drive senza web UI né porta pubblicata: lo stato si legge nella GUI del dispatcher (`0572509`)
- GUI: due sezioni per tipo (Foto sopra, iCloud Drive sotto) con intestazione; etichetta Drive = nome della persona (`b573c4f`)
- GUI: la scheda foto dichiara il tipo (KeyError 'type' nel raggruppamento per persona) (`b0c2142`)
- icloud-dispatcher 2.0: rinominato da iCloudpd-dispatcher; supporto ai container iCloud Drive (mandarons/icloud-drive): tipo per utente in config.json, riautenticazione via icloud CLI con codice da FIFO, giorni dalla sessione, GUI con schede per persona (Drive sotto Foto), nuovo utente Drive con config.yaml e template, autostart per entrambi i tipi (`f38a9f2`)
- Autostart: promemoria 3/2 giorni e avvio nel gruppo; notifiche operative dei container nella chat privata; README (`e937084`)
- Template e README: immagine da ghcr.io (`e862e86`)
- GitHub Actions: immagine su ghcr.io/sidimam/icloudpd-dispatcher (amd64+arm64) (`46cb9e3`)
- GUI web (Flask) su 8787: utenti, Telegram, cosa scaricare, rinnovo 2FA; config.json condiviso col bot; immagine propria (`f1cd964`)
- Alias con i nomi dei container (#sdimambro ecc.) (`3c33c6e`)
- bot.sh: UID è riservata in bash, rinominata UPD (`96435db`)
- Icona del container (`ed7b75c`)
- iCloudpd-dispatcher: bot Telegram unico per il rinnovo 2FA dei container icloudpd (`60b0208`)
