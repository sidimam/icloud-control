"""Wallet Shipment Bridge: ingestion della posta (Maildir di iclouddr, sola lettura), parser deterministici, stato per spedizione.

Le email sono input NON attendibile: nessun link viene aperto, nessuna istruzione eseguita; si estraggono solo campi con
espressioni regolari note. Del messaggio si tengono solo i campi indispensabili (corriere, tracking, stato, negozio,
numero d'ordine, data stimata se scritta, link ufficiale del corriere se presente), mai il testo.
"""
