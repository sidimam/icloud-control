# Scheda «Spedizioni» in iCloud Control — logica ricavata da Parcel

Richieste di Simone del 30/11/2026: «aggiungere un tab con le spedizioni con le stesse logiche degli altri tab (filtri,
utenti, tipo di spedizioniere, link alla pagina dello spedizioniere, tracking su mappa embedded che segue tutti i passaggi
della spedizione, spedizione per spedizione)»; «la logica del tab deve essere uguale a quella di parcel, fai reverse
engineering».

Fonte: uno screenshot dell'app Parcel per Mac dell'account di Simone (30/11/2026) più le pagine pubbliche di
`parcel-analysis.md`. È un'analisi **funzionale**, fatta guardando l'interfaccia: nessun codice, asset, testo o API di
Parcel viene copiato o usato. L'implementazione è nostra e usa lo stile di iCloud Control (icone SVG proprie, font di sistema).

## Cosa fa Parcel (osservato)

| Zona | Comportamento |
|---|---|
| Barra in alto (elenco) | aggiorna (↻), aggiungi a mano (+) |
| Elenco a sinistra | una riga per spedizione: icona di un furgone colorata (il colore cambia con lo stato: giallo/arancio in viaggio, rosso con lente per «dati trasmessi / in attesa», blu scuro per problemi tipo «pacco smarrito»), **nome scelto dall'utente** (articolo o negozio, es. «iPad mini», «Mango 1»), **ultimo evento del corriere** come sottotitolo, «Consegna prevista: Oggi 09:15 – 13:15» quando c'è; riga selezionata evidenziata |
| Dettaglio a destra | titolo grande (nome), **numero di tracking** in evidenza con il **corriere** a destra (es. «1Z999AA10123456784 · UPS»), poi la **cronologia** dal più recente: giorno e ora («Sabato 13:50»), **luogo** («Roma, Italy») se c'è, **testo dell'evento**; «Vedi la cronologia completa» dopo i primi eventi; **mappa** con il percorso (linea tratteggiata fra i luoghi degli eventi) |
| Azioni sulla spedizione | rinomina (matita), elimina (cestino), segna come consegnata (✓), apri la pagina del corriere (bussola), traduci gli eventi, condividi, cerca |

## Come lo facciamo in iCloud Control

| Parcel | Spedizioni in iCloud Control |
|---|---|
| un account | colonna «Vista unica / persona» delle altre schede; ruoli invariati (admin vede tutti, utente solo sé) |
| filtri | `_filters.html` comune (nome/negozio/tracking, date, ordinamento) + **corriere** + **stato** (in viaggio, in consegna oggi, da ritirare, problema) |
| icona colorata | icona SVG del furgone colorata per **stato**; sigla/colore del **corriere** accanto |
| nome dato dall'utente | nome = negozio o mittente letto dall'email, rinominabile; il nome scelto resta anche dopo le scansioni |
| ultimo evento + consegna prevista | ultimo evento (pagina pubblica del corriere o email) + finestra prevista solo se scritta da corriere o email («Oggi 09:25–13:25») |
| cronologia con luoghi | eventi in ordine dal più recente, con **fonte** di ognuno (corriere/email); «Vedi tutto» dopo i primi 3 |
| mappa con percorso | **Leaflet** già incluso in iCloud Control + OpenStreetMap; luoghi degli eventi geocodificati con la cache già esistente (`/api/geocode`, Nominatim, 1 richiesta al secondo); linea tratteggiata in ordine di tempo; destinazione o punto di ritiro con un segnaposto diverso; senza luoghi utilizzabili la mappa non compare (niente posizioni inventate) |
| apri pagina del corriere | link pubblico ufficiale (`tracktraceuser` GLS, `poste.it/cerca`, `ups.com/track`, myBRT dell'email) |
| segna come consegnata / elimina | sì (consegnata = esce dall'elenco e Wallet riceve l'ultimo stato; elimina = non riproposta) |
| aggiungi a mano | corriere (catalogo) + tracking + nome + persona |
| aggiorna | rilancia scansione posta + pagine dei corrieri per quella persona |
| — | **Aggiungi a Wallet** (scarica il `.order` firmato) e stato Wallet: generato / registrato dal dispositivo (solo se osservato) / errore |
| — | **solo spedizioni da consegnare** (regola di Simone); Amazon escluso (lo segue già Wallet), tranne i pacchi da ritirare: codice di ritiro e codice a barre Code 128 come nell'email (3.35.2) |

## Eventi del corriere (adattatori)

| Corriere | Fonte eventi | Stato verifica (30/11/2026) |
|---|---|---|
| GLS Italy | pagina pubblica `https://www.gls-italy.com/tracktraceuser/<sede>/<numero>` (redirect al track & trace pubblico) | **verificata**: HTML con «Shipment details» (partenza, deposito mittente/destinatario, città destinatario) e «Results of shipment» (data e ora, luogo, stato) |
| Poste Italiane | `poste.it/cerca/…` | pagina costruita in JavaScript: da verificare; senza un'interfaccia pubblica restano gli eventi delle email |
| BRT | link myBRT dell'email | da verificare |
| UPS, DHL, InPost | pagine pubbliche | da verificare uno per uno |

Regole: solo la pagina pubblica ufficiale, la stessa di «Monitora»; niente login, niente API private, niente aggiramenti;
al massimo un controllo ogni 30–60 minuti per spedizione (più spesso solo se «in consegna oggi»); identificazione onesta nello
User-Agent; si smette alla consegna.
