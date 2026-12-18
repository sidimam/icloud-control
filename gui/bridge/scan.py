"""Scansione delle Maildir di iclouddr in sola lettura e stato per spedizione.

  <root>/<Persona>/<Account>/Posta/**/{cur,new}/<file>   (root = /mnt/user/documents sul NAS, /documents nei container)

Solo le email con data (intestazione Date) negli ultimi `days` giorni. Attenzione: il nome di un file Maildir porta l'ora
in cui iclouddr l'ha SCARICATO, non quella di arrivo (la prima copia completa è di novembre 2026), quindi non serve da
filtro. Due modi di trovare i candidati:
- `index`: l'indice di ricerca di iCloud Control (SQLite, sola lettura) ha già data, mittente e percorso di ogni email:
  pochi secondi per tutta la famiglia (modo usato da poc/remote_scan.py dentro icloud-control);
- giro delle cartelle: intestazioni di ogni file (lento la prima volta: decine di migliaia di file su shfs).
Si saltano Inviata, Cestino, Bozze e Spam. Stesso Message-ID in più cartelle = un messaggio. Il risultato non contiene
testo delle email.

Uso:  python3 -m bridge.scan --root /documents --days 30 [--person Simone] > scan.json
"""
import argparse, email.parser, email.policy, email.utils, json, os, re, sys, time

from . import carriers as C
from .mailparse import parse_file
from .parsers import parse

RANK = {"detected": 0, "unknown": 0, "ordered": 1, "label_created": 1, "in_transit": 2, "exception": 3, "out_for_delivery": 4,
        "available_for_pickup": 5, "returned": 6, "delivered": 7}
SENDER_HINT = re.compile(r"gls|brt|poste|inpost|easypack|ups\.com|dhl|fedex|tnt|dpd|vinted|sendcloud|shopify|shop\.app|"
                         r"ovs-email|umgstores|orders\.apple|email\.apple|paccofacile|mango|amazon|"
                         # 3.59.0: negozi che nominano il corriere solo nel testo (Mimeo Photos: «Your order … is out for
                         # delivery», FedEx e tracking nel corpo). Le parole tipiche delle spedizioni nell'oggetto bastano per
                         # leggere l'email; il parser tiene solo quelle con corriere e numero di tracking.
                         r"out for delivery|has shipped|\bshipped\b|on (?:its|the) way|about to ship|tracking number|"
                         # 3.66.2: anche l'email finale di consegna senza le parole qui sopra nell'oggetto (Mimeo Photos: «Your
                         # photo project from order … has arrived! 🎉»): prima restava «In consegna» in Wallet.
                         r"\bshipment\b|\bdelivery\b|\bdelivered\b|has arrived|spedit[oa]|spedizione|in consegna|in arrivo|"
                         r"consegnat[oa]|\bpacco\b", re.I)


def maildirs(root, persons=None):
    for person in sorted(os.listdir(root)):
        if persons and person not in persons:
            continue
        pdir = os.path.join(root, person)
        if not os.path.isdir(pdir):
            continue
        for acc in sorted(os.listdir(pdir)):
            md = os.path.join(pdir, acc, "Posta")
            if os.path.isdir(md):
                yield person, acc, md


SKIP_FOLDERS = re.compile(r"^(Sent|Sent Messages|Posta inviata|Inviata|Deleted Messages|Trash|Cestino|Drafts|Bozze|Junk|Spam|"
                          r"\[Gmail\]/(Sent Mail|Trash|Spam|Drafts|Posta inviata|Cestino|Bozze))(/|$)", re.I)


def _folder(md, path):
    rel = os.path.relpath(path, md)
    return rel.split("/cur/")[0].split("/new/")[0]


def all_files(md):
    for dirpath, dirs, files in os.walk(md):
        rel = os.path.relpath(dirpath, md)
        if SKIP_FOLDERS.match(rel):
            dirs[:] = []
            continue
        if os.path.basename(dirpath) in ("cur", "new"):
            for f in files:
                yield os.path.join(dirpath, f)


def _quick_headers(path):
    """(From + Subject, data dell'email) leggendo solo le intestazioni."""
    try:
        with open(path, "rb") as f:
            h = email.parser.BytesHeaderParser(policy=email.policy.compat32).parse(f)
        try:
            t = email.utils.parsedate_to_datetime(str(h.get("Date"))).timestamp()
        except (TypeError, ValueError, IndexError):
            t = 0.0
        return str(h.get("From") or "") + " " + str(h.get("Subject") or ""), t
    except Exception:
        return "", 0.0


def candidates_from_index(db, since, persons=None):
    """[(persona, percorso)] dall'indice di iCloud Control (aperto in sola lettura)."""
    import sqlite3
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        q = ("select person, json_extract(extra,'$.local'), json_extract(extra,'$.from'), title, json_extract(extra,'$.folder') "
             "from items where kind='mail' and date>=?")
        for person, path, frm, title, folder in c.execute(q, (since,)):
            if persons and person not in persons:
                continue
            if path and not SKIP_FOLDERS.match(folder or "") and SENDER_HINT.search(f"{frm or ''} {title or ''}"):
                yield person, path
    finally:
        c.close()


def aggregate(findings):
    """Avvistamenti → spedizioni (persona, corriere, tracking). Stato = quello dell'email più recente; «consegnata»
    resta finale salvo un'email successiva di eccezione o reso. Eventi in ordine di data, fuori ordine gestiti."""
    by = {}
    for person, f in findings:
        k = (person, f["carrier"], f["tracking"])
        by.setdefault(k, []).append(f)
    out = []
    for (person, code, num), fs in by.items():
        fs.sort(key=lambda x: x["event_time"])
        status, last = "detected", 0.0
        for f in fs:
            st = f["status"]
            if st in ("unknown", "detected", ""):
                continue
            if status == "delivered" and st not in ("exception", "returned"):
                continue
            status, last = st, f["event_time"]
        pick = lambda k: next((f[k] for f in reversed(fs) if f.get(k)), "")
        out.append({
            "person": person, "carrier": code, "carrier_name": C.CARRIERS.get(code, {}).get("name", code),
            "tracking": num, "tracking_display": C.display(code, num), "status": status,
            "direction": "out" if any(f["direction"] == "out" for f in fs) else "in",
            "shop": pick("shop"), "order_number": pick("order_number"), "tracking_url": pick("tracking_url"),
            "eta": pick("eta") if status not in ("delivered",) else "", "eta_window": pick("eta_window") if status != "delivered" else "",
            "delivered_at": pick("delivered_at"), "pickup_note": pick("pickup_note") if status == "available_for_pickup" else "",
            "pickup_until": pick("pickup_until") if status == "available_for_pickup" else "",
            "pickup_code": pick("pickup_code") if status == "available_for_pickup" else "",
            "qr_text": pick("qr_text") if status == "available_for_pickup" else "",
            "qr_image": (pick("qr_image") or {}) if status == "available_for_pickup" else {},
            "first_seen": fs[0]["event_time"], "last_update": last or fs[-1]["event_time"],
            "events": [{"t": f["event_time"], "status": f["status"], "kind": f["subject_kind"], "from": f["sender_domain"]} for f in fs],
            "source": "email",
            "shop_url": pick("shop_url"), "items": pick("items") or [],
            "ref_carrier": pick("ref_carrier"), "ref_tracking": pick("ref_tracking"),
            "ref_carrier_name": C.CARRIERS.get(pick("ref_carrier"), {}).get("name", "") if pick("ref_carrier") else "",
        })
    return sorted(out, key=lambda s: -s["last_update"])


def _candidates(root, since, persons, index, stats):
    if index and os.path.exists(index):
        stats["mode"] = "index"
        yield from candidates_from_index(index, since, persons)
        return
    stats["mode"] = "walk"
    for person, acc, md in maildirs(root, persons):
        for p in all_files(md):
            stats["files"] += 1
            hdr, t = _quick_headers(p)
            if t >= since and SENDER_HINT.search(hdr):
                yield person, p


def scan(root, days=30, persons=None, catalog=None, log=sys.stderr, index=None):
    since = time.time() - days * 86400
    seen, findings, stats = set(), [], {"files": 0, "candidates": 0, "messages": 0, "errors": 0}
    for person, p in _candidates(root, since, persons, index, stats):
        stats["candidates"] += 1
        try:
            msg = parse_file(p)
        except Exception:
            stats["errors"] += 1
            continue
        if msg.message_id in seen or (msg.date and msg.date < since):
            continue
        seen.add(msg.message_id)
        stats["messages"] += 1
        for f in parse(msg, catalog):
            findings.append((person, f.__dict__))
    shipments = aggregate(findings)
    stats["shipments"] = len(shipments)
    print(json.dumps(stats), file=log)
    return {"scanned_at": time.time(), "days": days, "stats": stats, "shipments": shipments}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/documents")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--person", action="append")
    ap.add_argument("--catalog", help="file JSON del catalogo corrieri di Parcel (facoltativo)")
    ap.add_argument("--index", help="indice SQLite di iCloud Control (facoltativo, in sola lettura)")
    a = ap.parse_args(argv)
    cat = None
    if a.catalog and os.path.exists(a.catalog):
        cat = {k: v.get("name", k) for k, v in json.load(open(a.catalog)).items()}
    json.dump(scan(a.root, a.days, a.person, cat, index=a.index), sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
