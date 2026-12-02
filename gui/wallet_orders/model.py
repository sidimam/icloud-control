"""Da una spedizione (modello interno) a order.json di Wallet.

Stati interni (specifica, §5): detected, label_created, in_transit, out_for_delivery, available_for_pickup, delivered,
exception, returned, unknown. Wallet ha stati suoi: la tabella sotto è la scelta del PoC; i casi senza equivalente
diretto (ritiro al punto, reso) usano lo stato più vicino e una statusDescription esplicita.
Nessuna data stimata viene inventata: estimatedDeliveryAt entra solo se la spedizione la porta già (email o corriere).
"""
import hashlib, re
from datetime import datetime, timezone

STATUS_MAP = {   # interno → (ShippingFulfillment.status, descrizione italiana mostrata in Wallet)
    "detected": ("open", "Spedizione rilevata dalla posta"),
    "ordered": ("processing", "Ordine ricevuto, in preparazione"),   # Apple Store: ordine confermato, non ancora spedito
    "label_created": ("processing", "Etichetta creata, in attesa del corriere"),
    "in_transit": ("onTheWay", "In viaggio"),
    "out_for_delivery": ("outForDelivery", "In consegna oggi"),
    "available_for_pickup": ("issue", "In giacenza al punto di ritiro"),
    "delivered": ("delivered", "Consegnata"),
    "exception": ("issue", "Problema con la consegna: controlla il tracking del corriere"),
    "returned": ("issue", "Reso al mittente"),
    "unknown": ("open", "Stato non verificato in tempo reale"),
}
STATES = tuple(STATUS_MAP)


# giorni senza notizie oltre i quali una spedizione non è più proposta ma va «da verificare» (nessuno stato inventato)
STALE_DAYS = {"ordered": 30, "label_created": 21, "in_transit": 21, "exception": 14, "out_for_delivery": 2, "available_for_pickup": 10}


KEEP_DAYS = 7   # giorni in cui una spedizione consegnata resta in vista (Wallet e scheda)


def recently_delivered(sh, now=None):
    """Consegnata da meno di KEEP_DAYS giorni (e non chiusa a mano o già chiusa in Wallet)."""
    import time
    now = now or time.time()
    return sh.get("status") == "delivered" and not sh.get("wallet_closed") and \
        now - (sh.get("delivered_at") or sh.get("updated_at") or 0) < KEEP_DAYS * 86400


def proposable(sh, now=None):
    """(True, "") se va proposta in Wallet; altrimenti (False, motivo)."""
    import time
    now = now or time.time()
    if sh.get("direction", "in") == "out":
        return False, "in uscita (reso o vendita)"
    st = sh.get("status") or "unknown"
    if st in ("delivered", "returned"):
        return False, "consegnata" if st == "delivered" else "resa al mittente"
    if st not in STALE_DAYS:
        return False, "stato non chiaro dalle email: da verificare"
    if st == "available_for_pickup" and sh.get("pickup_until"):
        from datetime import datetime
        try:
            until = datetime.fromisoformat(sh["pickup_until"])
            if until.timestamp() < now:
                return False, f"termine di ritiro scaduto il {until.strftime('%d/%m')}: da verificare (ritirata o resa)"
        except ValueError:
            pass
    age = now - max(sh.get("last_update") or 0, sh.get("carrier_last") or 0) if (sh.get("last_update") or sh.get("carrier_last")) \
        else now - (sh.get("updated_at") or 0)   # notizie più recenti fra email e pagina del corriere
    if age > STALE_DAYS[st] * 86400:
        return False, f"nessuna notizia da {int(age // 86400)} giorni: da verificare"
    return True, ""


def normalize_tracking(t):
    return re.sub(r"[^0-9A-Za-z]", "", t or "").upper()


def order_identifier(person, carrier, tracking):
    """Stabile e opaco: stessa persona + corriere + tracking normalizzato → stesso ordine in Wallet (niente doppioni)."""
    h = hashlib.sha256(f"{person}|{carrier.lower()}|{normalize_tracking(tracking)}".encode()).hexdigest()
    return f"{carrier.lower()}-{h[:32]}"


def rfc3339(ts):
    if isinstance(ts, str):
        return ts
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


def build_order(sh, cfg):
    """sh: spedizione (dict); cfg: orderTypeIdentifier, merchantIdentifier, webServiceURL, managementBaseURL, provider.

    Ritorna order.json come dict. created/updated devono già essere monotoni (li gestisce lo store)."""
    st, desc = STATUS_MAP.get(sh.get("status", "unknown"), STATUS_MAP["unknown"])
    if sh.get("status") == "available_for_pickup":
        return _with_order(sh, cfg, _pickup(sh))
    f = {
        "fulfillmentType": "shipping",
        "fulfillmentIdentifier": "f-" + normalize_tracking(sh["tracking"])[-24:].lower(),
        "status": st,
        "statusDescription": sh.get("status_text") or desc,
    }
    if sh.get("ref_carrier"):   # ordine di un negozio: il corriere vero, appena l'email di spedizione lo dice
        f["carrier"] = sh.get("ref_carrier_name") or sh["ref_carrier"]
        if sh.get("ref_tracking"):
            f["trackingNumber"] = sh["ref_tracking"]
    elif sh.get("carrier") != "applestore":   # ordine non ancora spedito: niente corriere né tracking finti
        f["carrier"] = sh["carrier_name"]
        f["trackingNumber"] = sh.get("tracking_display") or sh["tracking"]
    url = public_url(sh)
    if url:
        f["trackingURL"] = url
    if sh.get("eta"):   # solo se arriva dalla fonte (mai calcolata qui)
        f["estimatedDeliveryAt"] = rfc3339(sh["eta"])
        if sh.get("eta_window"):
            f["estimatedDeliveryWindowDuration"] = sh["eta_window"]
    if sh.get("shipped_at"):
        f["shippedAt"] = rfc3339(sh["shipped_at"])
    if sh.get("status") == "delivered" and sh.get("delivered_at"):
        f["deliveredAt"] = rfc3339(sh["delivered_at"])
    # articoli (Apple Store) nelle note: lineItems di Wallet vuole un'immagine per articolo, mai provata sull'iPhone
    items = [(f"{int(it.get('quantity', 1))}× " if int(it.get("quantity", 1)) > 1 else "") + it["title"]
             for it in sh.get("items") or [] if it.get("title")]
    notes = " · ".join(x for x in ("; ".join(items), sh.get("source_note") or "") if x)
    if notes:
        f["notes"] = notes
    return _with_order(sh, cfg, f)


def _pickup(sh):
    """In giacenza al punto di ritiro: PickupFulfillment «readyForPickup» (Wallet lo mostra come ritiro, non come problema)."""
    note = sh.get("pickup_note") or ""
    point = note.split(" — ")[0] if note else ""
    p = {"fulfillmentType": "pickup", "fulfillmentIdentifier": "p-" + normalize_tracking(sh["tracking"])[-24:].lower(),
         "status": "readyForPickup", "displayName": point or f"Punto di ritiro {sh['carrier_name']}",
         "statusDescription": sh.get("status_text") or "Pronta per il ritiro"}
    extra = [x for x in (note.split(" — ")[1] if " — " in note else "", f"{sh['carrier_name']} {sh.get('tracking_display') or sh['tracking']}") if x]
    code = sh.get("pickup_code") or ""
    if sh.get("qr_text"):   # lo stesso codice dell'email (QR letto o decodificato, Code 128 di Amazon), il PIN sotto come testo
        from bridge import carriers as C
        p["barcode"] = {"format": C.BARCODE_FORMAT.get(sh.get("carrier", ""), "qr"), "message": sh["qr_text"],
                        "messageEncoding": "iso-8859-1", **({"altText": f"PIN {code}"} if code else {})}
    if code:
        extra.insert(0, f"PIN {code}")
    if sh.get("pickup_until"):
        from datetime import datetime
        try:
            extra.insert(0, "Ritiro entro " + datetime.fromisoformat(sh["pickup_until"]).strftime("%d/%m %H:%M"))
        except ValueError:
            pass
    p["notes"] = " · ".join(extra)
    return p


def public_url(sh):
    """Pagina pubblica per «Monitora» e per l'ordine: tracking ufficiale, poi sito del corriere. Mai indirizzi di casa."""
    from bridge import carriers as C   # stesso repository
    url = sh.get("tracking_url") or C.tracking_url(sh.get("ref_carrier") or sh.get("carrier", ""), sh.get("ref_tracking") or sh.get("tracking", ""))
    if url and not C.ACTION_LINK.search(url):
        return url
    if sh.get("shop_url"):   # pagina dell'ordine del negozio (Apple Store)
        return sh["shop_url"]
    return C.SITE.get(sh.get("carrier", ""), "https://www.poste.it/")


def _with_order(sh, cfg, f):
    # consegnata: l'ordine resta «aperto» (in primo piano in Wallet, con la spedizione «Consegnato») per KEEP_DAYS giorni,
    # poi sync.close_delivered lo segna «wallet_closed» e diventa «completato» (Wallet lo sposta nello storico) — Simone, 30/11/2026
    closed = sh.get("status") in ("delivered", "returned") and bool(sh.get("wallet_closed"))
    pub = public_url(sh)
    order = {
        "schemaVersion": 1,
        "orderType": "ecommerce",
        "orderTypeIdentifier": cfg["orderTypeIdentifier"],
        "orderIdentifier": sh["order_identifier"],
        "orderNumber": sh.get("order_number") or sh["tracking"],
        "createdAt": rfc3339(sh["created_at"]),
        "updatedAt": rfc3339(sh["updated_at"]),
        "status": "completed" if closed else "open",
        "merchant": {
            "displayName": sh.get("shop_name") or sh["carrier_name"],
            "merchantIdentifier": cfg["merchantIdentifier"],
            "url": sh.get("shop_url") or pub,
        },
        "orderManagementURL": sh.get("shop_url") or pub,
        "fulfillments": [f],
    }
    if cfg.get("merchantLogo"):
        order["merchant"]["logo"] = cfg["merchantLogo"]
    if cfg.get("provider"):   # facoltativo e spento: il suo url sarebbe una pagina di casa dietro Access
        p = cfg["provider"]
        order["orderProvider"] = {"displayName": p["displayName"], "url": p["url"],
                                  "trackingLogoNameLightColorScheme": p["logoLight"],
                                  "trackingLogoNameDarkColorScheme": p["logoDark"]}
    if cfg.get("webServiceURL"):
        order["webServiceURL"] = cfg["webServiceURL"]
        order["authenticationToken"] = sh["auth_token"]
    return order
