"""Ciclo di sincronizzazione condiviso (iCloud Control lo chiama ogni 15 minuti; poc.py lo usa per le prove).

1. import_scan: dal risultato di scan.scan tiene SOLO le spedizioni da consegnare (regola di Simone del 30/11/2026); quelle già
   note si aggiornano anche quando diventano «consegnate» (Wallet riceve l'ultimo stato), poi non si seguono più.
2. refresh_carriers: per le spedizioni aperte con un adattatore (pagine pubbliche dei corrieri) legge gli eventi con una
   cadenza prudente; lo stato vince fra email e corriere in base all'evento più recente.
Ritorna gli orderIdentifier cambiati, a cui chi chiama manda il push APNs.
"""
import time
from datetime import datetime

from . import adapters
from wallet_orders import model

CHECK_EVERY = {"out_for_delivery": 30 * 60, "available_for_pickup": 3 * 3600}   # secondi fra due controlli del corriere
DEFAULT_EVERY = 60 * 60


def _ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def import_scan(store, res):
    """Ritorna (importate, ignorate, orderIdentifier cambiati)."""
    n = skipped = 0
    changed = []
    for s in res.get("shipments", []):
        if not model.proposable(s)[0] and not store.known(s["person"], s["carrier"], s["tracking"]):
            skipped += 1
            continue
        before = None
        oid = model.order_identifier(s["person"], s["carrier"], s["tracking"])
        o = store.order(oid)
        if o:
            before = o["updated_at"]
            if o.get("manual_status"):   # stato scelto a mano (es. «consegnata»): le email non lo sovrascrivono
                continue
            if o.get("carrier_last") and (o.get("carrier_last") or 0) >= (s.get("last_update") or 0):
                s = {**s, "status": o["status"]}   # il corriere ha notizie più recenti delle email
        store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"],
                              shop_name=s.get("shop") or None, order_number=s.get("order_number") or None,
                              tracking_url=s.get("tracking_url") or None, status=s["status"], eta=s.get("eta") or None,
                              delivered_at=_ts(s.get("delivered_at")), eta_window=s.get("eta_window") or None,
                              direction=s.get("direction"), pickup_note=s.get("pickup_note") or None,
                              pickup_until=s.get("pickup_until") or None, first_seen=s.get("first_seen"),
                              pickup_code=s.get("pickup_code") or None, qr_text=s.get("qr_text") or None,
                              qr_image=s.get("qr_image") or None,
                              last_update=s.get("last_update"), events=s.get("events"), source=s.get("source", "email"),
                              tracking_display=s.get("tracking_display"), shop_url=s.get("shop_url") or None,
                              items=s.get("items") or None, ref_carrier=s.get("ref_carrier") or None,
                              ref_tracking=s.get("ref_tracking") or None, ref_carrier_name=s.get("ref_carrier_name") or None,
                              source_note="Stato letto dalle email: non verificato in tempo reale con il corriere")
        n += 1
        after = store.order(oid)["updated_at"]
        if after != before:
            changed.append(oid)
    return n, skipped, changed


def close_delivered(store, now=None):
    """Consegnate da più di KEEP_DAYS giorni: l'ordine Wallet diventa «completato» (un ultimo aggiornamento, poi più nulla).
    Ritorna gli orderIdentifier cambiati, a cui mandare il push."""
    now = now or time.time()
    changed = []
    for s in store.shipments():
        if s["status"] in ("delivered", "returned") and not s.get("wallet_closed") and \
                now - (s.get("delivered_at") or s.get("updated_at") or 0) >= model.KEEP_DAYS * 86400:
            store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"], wallet_closed=True)
            changed.append(s["order_identifier"])
    return changed


def decode_qr(store, root, log=None):
    """QR allegati come immagine (Poste, InPost) → testo del QR, se c'è zbarimg. Solo file sotto root (la posta). Ritorna gli
    orderIdentifier cambiati (il QR entra nell'ordine Wallet)."""
    import os
    from . import mailparse, qrdecode
    if not qrdecode.available():
        return []
    changed = []
    base = os.path.realpath(root)
    for s in store.shipments():
        img = s.get("qr_image") or {}
        if s["status"] != "available_for_pickup" or s.get("qr_text") or not img.get("path") or s.get("qr_tried") == img.get("path"):
            continue
        store.set_data(s["id"], qr_tried=img["path"])
        p = os.path.realpath(img["path"])
        if not p.startswith(base + os.sep) or not os.path.isfile(p):
            continue
        part = mailparse.image_part(p, img.get("name", ""), img.get("cid", ""))
        text = qrdecode.decode(*part) if part else ""
        if text:
            store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"], qr_text=text)
            changed.append(s["order_identifier"])
            if log:
                log(f"spedizioni: QR di ritiro letto per {s['carrier_name']}")
    return changed


def refresh_carriers(store, now=None, get=None, log=None):
    """Eventi dalle pagine pubbliche dei corrieri per le spedizioni aperte. Ritorna gli orderIdentifier cambiati."""
    now = now or time.time()
    changed = []
    for s in store.shipments():
        # ordine di un negozio (Apple Store): si segue il corriere vero, quando l'email di spedizione l'ha detto
        fn = adapters.ADAPTERS.get(s.get("ref_carrier") or s["carrier"]) if (s.get("ref_tracking") or not s.get("ref_carrier")) else None
        if not fn or s["status"] in ("delivered", "returned") or s.get("manual_status"):
            continue
        every = CHECK_EVERY.get(s["status"], DEFAULT_EVERY)
        if now - (s.get("carrier_checked") or 0) < every:
            continue
        store.set_data(s["id"], carrier_checked=now)
        try:
            num = s.get("ref_tracking") or s["tracking"]
            res = fn(num, get) if get else fn(num)
        except Exception as e:   # pagina giù, formato cambiato: si riprova al giro dopo, lo stato resta quello delle email
            store.set_data(s["id"], carrier_error=f"{type(e).__name__}: {str(e)[:120]}")
            if log:
                log(f"spedizioni: {s['carrier']} non letto ({type(e).__name__})")
            continue
        evs = res.get("events") or []
        store.add_events(s["id"], evs, s.get("ref_carrier") or s["carrier"])
        store.set_data(s["id"], carrier_error="", dest=res.get("dest") or s.get("dest") or "")
        if not evs:
            continue
        latest = evs[0]
        lt = _ts(latest["t"]) or 0
        email_last = s.get("last_update") or 0
        if latest["status"] != "unknown" and lt >= email_last - 60 and latest["status"] != s["status"]:
            store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"], status=latest["status"],
                                  status_text=latest["text"][:120], carrier_last=lt,
                                  delivered_at=lt if latest["status"] == "delivered" else None)
            changed.append(s["order_identifier"])
        elif latest["text"][:120] != (s.get("status_text") or ""):
            store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"],
                                  status_text=latest["text"][:120], carrier_last=lt)
            changed.append(s["order_identifier"])
    return changed
