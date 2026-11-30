# Deploy su Unraid (bozza: NIENTE ancora installato)

Questa pagina descrive il piano per le fasi 4–5. Si esegue solo dopo il go della fase 1 e l'ok esplicito al nuovo
container e alla nuova rotta pubblica (blocco B5 in `decisions.md`).

## Staging

1. Immagine `ghcr.io/sidimam/wallet-bridge:<versione>` costruita da GitHub Actions al tag `v*` (come iCloud Control e
   iclouddr); utente 99:100, healthcheck su `/healthz`, nessun segreto nell'immagine.
2. Container di prova `wallet-bridge-staging` su una porta libera (8597), dati in
   `/mnt/user/appdata/wallet-bridge-staging`, posta montata **in sola lettura** solo per la persona di prova (Simone),
   `--memory=256m --cpus=1 --restart=unless-stopped`.
3. Rotta del tunnel e app Access create da Simone nel pannello (il token dell'assistente non può farlo); verifica:
   `/v1/log` raggiungibile da rete cellulare, `/` → 302 verso Access.
4. Solo dopo le prove: container `wallet-bridge` definitivo su 8596 e scheda «Spedizioni» in iCloud Control.

## Salvataggio e rollback

- Prima di ogni modifica: copia `my-<container>.xml.bak-AAAAMMGG` dei template toccati e `sqlite3 .backup` del
  database del bridge.
- iCloud Control: la scheda Spedizioni sarà dietro una variabile (`WALLET_BRIDGE_URL` vuota = scheda nascosta);
  rollback = tornare al tag precedente dell'immagine e al template salvato.
- iclouddr: nessuna modifica prevista; se servisse, migrazione additiva e reversibile.
- Wallet: disattivare il bridge non toglie gli ordini già in Wallet; smettono solo di aggiornarsi.

## Integrazioni da aggiornare al deploy

Uptime Kuma (monitor `/healthz` locale e `/v1/log` pubblico), Home Assistant (sensore del container nel watchdog),
Homepage, Appdata Backup, phpIPAM (porta), documentazione RepoCasa, memoria.
