# Wallet Shipment Bridge (dentro iCloud Control)

> **Dal 30/11/2026 questo progetto fa parte di iCloud Control** (richiesta di Simone: «unisci»). Il codice sta in
> `gui/bridge/` e `gui/wallet_orders/`, le prove in `tests/`, gli script della fase di prova in `tools/wallet-poc/`, i
> documenti in questa cartella e la cronologia del progetto separato in [changelog-bridge.md](changelog-bridge.md). Le
> modifiche nuove vanno nel `changelog.md` di iCloud Control. Il repository privato `sidimam/wallet-shipment-bridge` è
> archiviato in sola lettura; la sua storia git non è stata copiata qui, perché questo repository è pubblico.

Servizio di casa (Unraid) che trova le spedizioni nelle caselle di posta della famiglia, le segue e le aggiunge alla
sezione **Ordini** di Apple Wallet sull'iPhone. Si appoggia ai progetti esistenti senza sostituirli: legge la posta
che **iclouddr** già scarica e si mostrerà come scheda «Spedizioni» in **iCloud Control**.

## Stato

**Fase 1 (30/11/2026): discovery, fattibilità e PoC Wallet Orders.** In attesa del certificato Apple e della prova
sull'iPhone. **Fase 2 avviata lo stesso giorno su richiesta di Simone:** lettura della posta vera, parser dei corrieri
(tutti quelli del catalogo Parcel, Amazon escluso tranne i pacchi da ritirare, che entrano col codice di ritiro), proposte in Wallet. Certificato Order Type ID vero; ordini aggiunti
dall'email e rimasti nella sezione Ordini dell'iPhone. **In produzione dal 30/11/2026 in iCloud Control 3.32**: scheda «Spedizioni»
con la logica di Parcel, web service `/v1` su `icloud.manieridimambro.it` (Bypass Access ed eccezione WAF), email
automatiche con l'ordine, procedura guidata «Configura Wallet». Il Mac non fa più da server.

| Documento | Contenuto |
|---|---|
| [docs/discovery.md](discovery.md) | stato iniziale: iclouddr, iCloud Control, Unraid, Cloudflare, Apple Developer |
| [docs/apple-wallet-poc.md](apple-wallet-poc.md) | fattibilità Wallet Orders, PoC, prove fatte, istruzioni per l'iPhone, criteri go/no-go |
| [docs/parcel-analysis.md](parcel-analysis.md) | Parcel come riferimento, API ufficiali, confronto con il motore indipendente |
| [docs/ingestion.md](ingestion.md) | lettura della posta, corrieri, Parcel, limiti |
| [docs/spedizioni-tab.md](spedizioni-tab.md) | scheda «Spedizioni» in iCloud Control con la logica di Parcel, adattatori dei corrieri |
| [docs/architecture.md](architecture.md) | architettura (dal 30/11/2026 tutto dentro iCloud Control) |
| [docs/decisions.md](decisions.md) | blocchi e decisioni |
| [docs/unraid-deploy.md](unraid-deploy.md) | piano di staging e rollback (non eseguito) |

## Struttura

```text
gui/bridge/         ingestion: Maildir → parser dei corrieri → stato per spedizione; Parcel (catalogo e API ufficiale)
gui/wallet_orders/  libreria: modello, controllo di order.json, pacchetto firmato, web service Apple, APNs, SQLite
tools/wallet-poc/   poc.py (comandi del PoC), remote_scan.py, show_scan.py e config.example.json
tests/              prove automatiche (CA e certificati di prova generati al volo)
docs/wallet/        documenti qui sopra
```

Requisiti: Python 3.9 o più recente, `openssl`, `curl` con HTTP/2. Nessun pacchetto Python esterno.

## Prove

```bash
python3 tests/test_wallet_orders.py -v   # dalla radice del repository di iCloud Control
python3 tests/test_parsers.py -v
python3 tests/test_sync.py -v
```

## Posta vera → proposte in Wallet

```bash
cd tools/wallet-poc
python3 remote_scan.py --days 30 > data/scan.json        # gira dentro icloud-control, sola lettura
python3 poc.py --config config.json import-scan data/scan.json
python3 poc.py --config config.json proposals        # elenco + link della pagina (con il certificato)
```

## PoC

```bash
cd tools/wallet-poc
cp config.example.json config.json   # certificati in ~/Claude/RestoreMac/wallet-orders (fuori dal repo)
python3 poc.py --config config.json diag
python3 poc.py --config config.json seed
python3 poc.py --config config.json serve --port 8596
```

I passi completi, compresi quelli nel portale Apple e sull'iPhone, sono in [apple-wallet-poc.md](apple-wallet-poc.md) §5.

## Regole

Nessun segreto nel repository (`secrets/`, `*.p12`, `*.pem`, `*.key`, `*.p8` sono ignorati). Commit come Simone Di
Mambro (noreply GitHub). Una voce nel `changelog.md` di iCloud Control per ogni modifica.
