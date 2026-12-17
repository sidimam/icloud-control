"""Ciclo di sincronizzazione condiviso (iCloud Control lo chiama ogni 15 minuti; poc.py lo usa per le prove).

1. import_scan: dal risultato di scan.scan tiene SOLO le spedizioni da consegnare (regola di Simone del 30/11/2026); quelle già
   note si aggiornano anche quando diventano «consegnate» (Wallet riceve l'ultimo stato), poi non si seguono più.
2. refresh_carriers: per le spedizioni aperte con un adattatore (pagine pubbliche dei corrieri) legge gli eventi con una
   cadenza prudente; lo stato vince fra email e corriere in base all'evento più recente.
Ritorna gli orderIdentifier cambiati, a cui chi chiama manda il push APNs.
"""
import re, time
from datetime import datetime, timedelta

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


def _same_tracking(store, person, carrier, tracking):
    """Spedizione della stessa persona con lo stesso numero (normalizzato) ma un altro codice di corriere, o None."""
    norm = model.normalize_tracking(tracking)
    if not norm or len(norm) < 8:
        return None
    for x in store.shipments(person):
        if x["carrier"] != carrier and x.get("tracking_norm") == norm:
            return x
    return None


def import_scan(store, res):
    """Ritorna (importate, ignorate, orderIdentifier cambiati)."""
    n = skipped = 0
    changed = []
    for s in res.get("shipments", []):
        # 3.59.0: stessa persona e stesso numero già presenti con un altro codice di corriere (Parcel «dpdpcode» = DPD
        # Germania, le email «dpditpcode»): l'email aggiorna quella spedizione invece di farne un doppione.
        other = _same_tracking(store, s["person"], s["carrier"], s["tracking"])
        if other:
            s = {**s, "carrier": other["carrier"], "carrier_name": other["carrier_name"]}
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
            elif s["status"] in ("detected", "unknown", "") and o.get("status") not in (None, "", "detected", "unknown"):
                s = {**s, "status": o["status"]}   # 3.59.1: un'email senza stato preciso non abbassa quello già noto (Parcel)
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


# ---- Parcel (3.36.0, Simone 2/12/2026: «integra anche le spedizioni di parcel app (verifica i duplicati)»)
PARCEL_SKIP_NEW = re.compile(r"^(amzl|amazon|amship)", re.I)   # Amazon resta escluso (Wallet lo segue già) salvo spedizioni già note


def _norm(t):
    return re.sub(r"[^0-9A-Z]", "", str(t or "").upper())


IT_MONTHS = {m: i + 1 for i, m in enumerate(("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                             "settembre", "ottobre", "novembre", "dicembre"))}
PARCEL_STALE = 21 * 86400   # come per la posta: una consegna ferma da 3 settimane non è «in arrivo»
PARCEL_LOST = re.compile(r"smarrit|\blost\b|danneggiat|damaged|distrutt", re.I)


def _parcel_time(s, now=None):
    """Data di un evento di Parcel → ISO con fuso; "" se non si riconosce. Parcel passa la data come la scrive il corriere
    (2/12/2026, dati veri): «2026-12-01 11:32», «30.11.2026 21.00», «October 28 2026 15:15», «lunedì 30 novembre 12:02»
    (senza anno: l'ultimo 30 novembre passato), «mercoledì 2 dicembre » (senza ora), «--//--» (nessuna data)."""
    s = re.sub(r"\s+", " ", (s or "")).strip()
    if not s or not re.search(r"\d", s):
        return ""
    d = None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M", "%d.%m.%Y %H.%M", "%d.%m.%Y %H:%M:%S",
                  "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%B %d %Y %H:%M", "%B %d, %Y %H:%M", "%b %d, %Y %H:%M",
                  "%B %d %Y", "%d %B %Y %H:%M", "%d %b %Y %H:%M", "%B %d, %Y, %I:%M %p", "%b %d, %Y, %I:%M %p",
                  "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
            try:
                d = datetime.strptime(s, f)
                break
            except ValueError:
                continue
    if d is None:
        m = re.fullmatch(r"(?:[a-zì]+,? )?(\d{1,2}) ([a-z]+)(?: (\d{4}))?(?:,? (\d{1,2})[:.](\d{2}))?", s.lower())
        if not m or m.group(2) not in IT_MONTHS:
            return ""
        now_d = datetime.fromtimestamp(now or time.time())
        y = int(m.group(3) or now_d.year)
        try:
            d = datetime(y, IT_MONTHS[m.group(2)], int(m.group(1)), int(m.group(4) or 0), int(m.group(5) or 0))
            if not m.group(3) and d > now_d + timedelta(days=2):
                d = d.replace(year=y - 1)
        except ValueError:
            return ""
    if d.tzinfo is None:
        from .parsers import TZ
        d = d.replace(tzinfo=TZ)
    return d.isoformat(timespec="minutes")


def parcel_match(shipments, d):
    """La spedizione già nota che corrisponde a una consegna di Parcel, o None. Stesso numero (anche quello del corriere
    vero di un ordine Apple Store o il numero d'ordine), oppure uno che finisce con l'altro (GLS con o senza la sede)."""
    n = _norm(d.get("tracking_number"))
    if len(n) < 6:
        return None
    best = None
    for s in shipments:
        keys = {k for k in (_norm(s["tracking"]), _norm(s.get("ref_tracking")), _norm(s.get("order_number"))) if len(k) >= 6}
        if n in keys:
            return s
        if any(len(min(k, n, key=len)) >= 8 and (k.endswith(n) or n.endswith(k)) for k in keys):
            best = best or s
        if s["carrier"] == "amzlit" and len(n) >= 17 and _norm(s["tracking"]).startswith(n[:17]):   # Amazon: numero d'ordine
            best = best or s
    return best


def merge_parcel(store, deliveries, person, names=None, now=None, log=None):
    """Consegne lette da Parcel (GET deliveries). Se la spedizione c'è già (anche di un'altra persona), Parcel ne aggiorna
    stato ed eventi, senza doppioni; se non c'è e va ancora consegnata, entra per `person` (il titolare dell'account Parcel).
    Ritorna (orderIdentifier cambiati, nuove, unite)."""
    from . import parcel as P
    now = now or time.time()
    names = names or {}
    changed, new, merged = [], 0, 0
    known = store.shipments()
    for d in deliveries or []:
        num = str(d.get("tracking_number") or "").strip()
        code = str(d.get("carrier_code") or "").strip()
        if not num or not code:
            continue
        st = P.STATUS.get(d.get("status_code"), "unknown")
        evs = []
        for e in d.get("events") or []:
            t = _parcel_time(e.get("date"), now)
            if t and e.get("event"):
                txt = e["event"] + (f" — {e['additional']}" if e.get("additional") else "")
                evs.append({"t": t, "place": e.get("location") or "", "text": txt, "status": None})
        evs.sort(key=lambda e: e["t"], reverse=True)
        latest = _ts(evs[0]["t"]) if evs else None
        text = evs[0]["text"] if evs else ((d.get("events") or [{}])[0].get("event") or "")
        if st in ("label_created", "in_transit", "out_for_delivery") and PARCEL_LOST.search(text):
            st = "exception"   # Parcel lascia «in transito» anche un pacco smarrito
        s = parcel_match(known, d)
        if s is None:
            if st in ("delivered", "returned", "unknown") or PARCEL_SKIP_NEW.match(code):
                continue
            if latest is not None and now - latest > PARCEL_STALE:
                continue   # ferma da settimane: vecchia consegna rimasta aperta in Parcel
            eta = win = None
            if d.get("timestamp_expected"):
                eta = datetime.fromtimestamp(int(d["timestamp_expected"])).astimezone().isoformat(timespec="minutes")
                if d.get("timestamp_expected_end") and int(d["timestamp_expected_end"]) > int(d["timestamp_expected"]):
                    m = (int(d["timestamp_expected_end"]) - int(d["timestamp_expected"])) // 60
                    win = f"PT{m // 60}H{m % 60}M"
            from . import carriers as C
            oid = store.upsert_shipment(person, code, names.get(code) or C.CARRIERS.get(code, {}).get("name") or code, num,
                                        shop_name=(d.get("description") or "")[:80] or None, status=st,
                                        status_text=text[:120] or None, eta=eta, eta_window=win, direction="in",
                                        tracking_display=C.display(code, num), source="parcel", first_seen=now,
                                        last_update=now, carrier_last=latest or now,
                                        source_note="Stato letto da Parcel (dati del corriere)")
            sid = next(x["id"] for x in store.shipments() if x["order_identifier"] == oid)
            store.add_events(sid, evs, "parcel")
            store.set_data(sid, parcel_checked=now)
            known = store.shipments()
            changed.append(oid); new += 1
            if log:
                log(f"spedizioni: nuova da Parcel ({code})")
            continue
        merged += 1
        store.add_events(s["id"], evs, "parcel")
        store.set_data(s["id"], parcel_checked=now, parcel_code=code)
        if s.get("manual_status") or st == "unknown" or s["status"] == st:
            continue
        if s["status"] in ("delivered", "returned") and st not in ("delivered", "returned"):
            continue   # Parcel indietro rispetto alla posta: lo stato finale resta
        ref = (s.get("carrier_last") or 0) if s.get("source") == "parcel" else max(s.get("last_update") or 0, s.get("carrier_last") or 0)
        if latest is not None and latest < ref - 60:
            continue   # notizie di Parcel più vecchie di quelle che abbiamo
        store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"], status=st,
                              status_text=text[:120] or None, carrier_last=latest or now,
                              delivered_at=(latest or now) if st == "delivered" else None)
        changed.append(s["order_identifier"])
    return changed, new, merged
