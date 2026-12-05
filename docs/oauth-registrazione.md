# Collegare Outlook e Gmail con OAuth: cosa registrare (una volta sola)

Per iCloud Control 3.46.0 e iclouddr 0.4.0. Scritta il 5/12/2026.

Outlook.com non accetta più password per la posta: vuole OAuth (errore «selected: XOAUTH2» nel log di Sofia). Per Gmail
OAuth sostituisce la password per le app, che dà accesso completo alla casella e non scade mai. In tutti e due i casi
iclouddr chiede **solo permessi di lettura** e si collega dalla pagina di iCloud Control, con il consenso dato dalla persona
nel suo browser.

Per farlo servono due «app» registrate a nome di Simone: una da Microsoft, una da Google. Sono gratuite e si fanno una volta
sola per tutta la famiglia. Alla fine di ogni registrazione restano due valori, **ID client** e **segreto client**: si
scrivono solo in iCloud Control (Amministrazione › Account collegati con OAuth), **mai in chat, in git o in una nota**.

Indirizzi da usare in entrambe le registrazioni:

| Cosa | Microsoft | Google |
|---|---|---|
| URI di reindirizzamento | `https://icloud.manieridimambro.it/oauth/microsoft/callback` | `https://icloud.manieridimambro.it/oauth/google/callback` |
| Permessi (solo lettura) | `offline_access`, `User.Read`, `Mail.Read`, `Files.Read`, `Notes.Read`, `Calendars.Read`, `Contacts.Read` | `gmail.readonly`, `drive.readonly`, `calendar.readonly`, `contacts.readonly`, `openid`, `email` |

Il collegamento va sempre avviato dall'indirizzo pubblico `https://icloud.manieridimambro.it` (anche da casa): Microsoft e
Google accettano solo indirizzi `https`, e iCloud Control controlla che il ritorno arrivi allo stesso indirizzo da cui è
partito.

## 1. Microsoft (Outlook, OneDrive, OneNote)

Da giugno 2024 un account Microsoft personale non può registrare app senza una «directory» (tenant) di Microsoft Entra.
L'unico modo documentato è creare un **account Azure gratuito** con l'account Microsoft personale di Simone: crea la directory.
Azure chiede una carta per verificare l'identità ma non addebita nulla finché non si passa a «con pagamento a consumo».
Non usare l'account di lavoro: l'app finirebbe nella directory dell'azienda.

Intoppi incontrati il 5/12/2026 (registrazione fatta, app «iCloud Control» nella «Default Directory» creata dall'account
Azure gratuito):
- un indirizzo che è **ospite** nella directory di un'azienda porta al login aziendale ed esce con l'errore 53003; un account
  senza directory dà AADSTS50020. Si risolve solo creando l'account Azure gratuito da <https://signup.azure.com> con un
  account Microsoft personale che non sia ospite altrove;
- Safari con i cookie di altri accessi Microsoft dà AADSTS50058 («Interazione necessaria»): usare una **finestra in
  incognito di Chrome** per tutta la registrazione;
- Azure **rifiuta le carte prepagate** nella verifica dell'identità: serve una carta di credito o di debito normale.

1. Apri <https://azure.microsoft.com/free> ed entra con l'account Microsoft personale di Simone (non quello di lavoro).
   Completa la creazione dell'account gratuito.
2. Apri <https://entra.microsoft.com> › **Applicazioni** › **Registrazioni app** › **Nuova registrazione**.
   - Nome: `iCloud Control`.
   - Tipi di account supportati: **Solo account Microsoft personali**.
   - URI di reindirizzamento: piattaforma **Web**, indirizzo `https://icloud.manieridimambro.it/oauth/microsoft/callback`.
   - **Registra**.
3. Nella pagina dell'app, **Panoramica**: copia l'**ID applicazione (client)**.
4. **Certificati e segreti** › **Segreti client** › **Nuovo segreto client**: descrizione `iclouddr`, scadenza **24 mesi**
   (il massimo). Copia subito il **Valore** (non l'ID del segreto): dopo non si vede più. iCloud Control avvisa 30 giorni prima
   della scadenza; per rinnovarlo si crea un segreto nuovo e si incolla al posto del vecchio.
5. **Autorizzazioni API** › **Aggiungi un'autorizzazione** › **Microsoft Graph** › **Autorizzazioni delegate**: aggiungi
   `offline_access`, `User.Read`, `Mail.Read`, `Files.Read`, `Notes.Read`, `Calendars.Read`, `Contacts.Read`.
   Non servono autorizzazioni «dell'applicazione» e non serve il consenso dell'amministratore: ogni persona dà il suo.
6. **Autenticazione**: lascia spenti «Concessione implicita» e «Consenti flussi client pubblici».
7. In iCloud Control › Amministrazione › Account collegati con OAuth › **Microsoft**: incolla ID client e segreto, e la data
   di scadenza del segreto (AAAA-MM-GG). Dalla 3.47.3 iCloud Control rifiuta un ID o un segreto di Google in questo blocco e
   il «Secret ID» al posto del «Value», dicendo cosa incollare.

Che cosa vede la persona: una pagina di Microsoft con «iCloud Control vuole leggere posta, file, blocchi appunti, calendari e
contatti»; accetta con il suo account Outlook. Si può revocare in qualsiasi momento da <https://account.live.com/consent/Manage>
o con «Scollega» in iCloud Control.

## 2. Google (Gmail, Google Drive, Calendar, Contatti)

`gmail.readonly` e `drive.readonly` sono permessi «riservati»: Google li verifica solo per le app pubbliche, con una
valutazione di sicurezza a pagamento. Per una famiglia non serve: l'app resta **non verificata**. Al consenso compare
l'avviso «Google non ha verificato questa app»: si va avanti con **Avanzate › Vai a iCloud Control (non sicuro)**. Il limite
è 100 utenti, a noi ne servono 1 o 2.

L'app va messa **In produzione**: in «Test» Google fa scadere il collegamento dopo 7 giorni. La registrazione si fa **una
volta sola** per tutta la famiglia: ogni persona poi preme «Collega con Google» sul proprio account Gmail e dà il consenso
con il proprio account Google.

1. Apri <https://console.cloud.google.com> con l'account Google di Simone. **Nuovo progetto**: `iCloud Control`.
2. **API e servizi** › **Libreria**: abilita **Gmail API**, **Google Drive API**, **Google Calendar API**, **People API**.
3. **Google Auth Platform** (ex «Schermata consenso OAuth») › **Inizia**:
   - Nome app `iCloud Control`, email di assistenza quella di Simone.
   - Pubblico: **Esterno**.
   - Contatto: l'email di Simone.
   - **Branding** (senza questi campi Google non lascia pubblicare l'app):
     - Home page applicazione: `https://icloud.manieridimambro.it`
     - Link alle norme sulla privacy: `https://icloud.manieridimambro.it/privacy` (pagina pubblica dalla 3.47.1, senza
       login; Cloudflare Access ha un'eccezione solo per questo percorso)
     - Termini di servizio: vuoto.
     - Domini autorizzati: `manieridimambro.it`.
     - Logo: **non caricarlo**: con un logo Google chiede la verifica dell'app.
4. **Accesso ai dati** › **Aggiungi o rimuovi ambiti**: `.../auth/gmail.readonly`, `.../auth/drive.readonly`,
   `.../auth/calendar.readonly`, `.../auth/contacts.readonly`, `openid`, `.../auth/userinfo.email`. **Salva**.
   Gmail e Drive compaiono solo se al passo 2 le loro API sono abilitate; altrimenti si incollano in «Aggiungi manualmente
   gli ambiti» (`https://www.googleapis.com/auth/gmail.readonly`, `https://www.googleapis.com/auth/drive.readonly`). Finiscono
   fra gli «ambiti con restrizioni»: è giusto così. Senza questi due la posta e Google Drive non si scaricano.
5. **Pubblico** › Stato di pubblicazione › **Pubblica app** › conferma (In produzione). Non avviare la verifica.
6. **Client** › **Crea client**: tipo **Applicazione web**, nome `iclouddr`. Lascia vuote le «Origini JavaScript
   autorizzate» (non accettano percorsi). In **URI di reindirizzamento autorizzati** › Aggiungi URI:
   `https://icloud.manieridimambro.it/oauth/google/callback`, **senza barra finale** (deve essere identico a quello che
   mostra iCloud Control). **Crea**, poi copia **ID client** e **Client secret**.
7. In iCloud Control › Amministrazione › Account collegati con OAuth › **Google**: incolla ID client e segreto.

Che cosa vede la persona: la pagina di Google con l'avviso «non verificata», poi l'elenco dei permessi in sola lettura.
Si revoca da <https://myaccount.google.com/connections> o con «Scollega» in iCloud Control; la password per le app usata
finora si può cancellare da <https://myaccount.google.com/apppasswords> dopo che il primo giro con OAuth è riuscito.

**Da verificare**: le fonti non concordano su quanto dura il collegamento di un'app non verificata «In produzione» con
permessi riservati. Dopo 8 giorni dal primo collegamento iCloud Control controlla che il rinnovo funzioni ancora; se Google
lo ha fatto scadere, la persona vede «ricollega Google» e la posta resta quella già scaricata.

## Sicurezza: cosa fa e cosa non fa

- Solo lettura: nessun permesso di inviare, cancellare o modificare posta, file, eventi o contatti.
- Il segreto client e i token stanno sul NAS in file leggibili solo dal container (600), mai nei log, mai nella GUI dopo il
  salvataggio (si vede solo «impostato»).
- Il collegamento usa il flusso «codice di autorizzazione» con PKCE e un valore `state` monouso legato al profilo che lo ha
  avviato: un ritorno non avviato da iCloud Control viene rifiutato.
- «Scollega» revoca il token presso Microsoft o Google e lo cancella dal NAS; i dati già scaricati restano.
- Nessuna libreria nuova: le chiamate usano solo la libreria standard di Python.
