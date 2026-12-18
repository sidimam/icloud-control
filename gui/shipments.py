"""Spedizioni (3.32.0): spedizioni in arrivo trovate nella posta della famiglia, seguite e aggiunte agli Ordini di Apple Wallet.

Il codice di `bridge/` (posta → spedizioni, corrieri) e `wallet_orders/` (pacchetti .order firmati, web service Apple, APNs)
sta in gui/ e si modifica qui (dal 30/11/2026; prima era una copia di sidimam/wallet-shipment-bridge, ora archiviato).
Prove in tests/, documenti in docs/wallet/.

- Ogni SHIP_INTERVAL secondi (900): scansione della posta già copiata da iclouddr (candidati dall'indice di ricerca, sola
  lettura), SOLO spedizioni ancora da consegnare (Amazon escluso: lo segue già Wallet; dalla 3.35.2 tranne i pacchi da ritirare, col codice), eventi dalle pagine pubbliche dei
  corrieri (GLS), push APNs agli iPhone registrati, email con il .order allegato nella casella iCloud della persona.
- `/v1/*`: web service ufficiale di Wallet Orders, FUORI dal login (Wallet lo chiama da solo con «AppleOrder <token>»).
  Sulla rotta pubblica serve un'app Access con Bypass solo per quel percorso.
- Scheda «Spedizioni»: elenco + dettaglio + mappa, con le persone e i ruoli delle altre schede.
Certificato e chiave Order Type ID in WALLET_DIR (/app/wallet-orders, 600): mai nell'immagine né in git.
"""
import base64, json, os, re, smtplib, ssl, threading, time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from bridge import carriers as BC, scan as BS, sync as BSY
from wallet_orders import apns, model, package, png
from wallet_orders.store import Store
from wallet_orders.webservice import WebService, _eta_text

APP_DIR = os.environ.get("APP_DIR", "/app")
DB = os.path.join(APP_DIR, "state", "shipments.db")
STATUS_FILE = os.path.join(APP_DIR, "state", "shipments-status.json")
SETTINGS = os.path.join(APP_DIR, "state", "settings.json")
KIT = os.environ.get("WALLET_DIR", os.path.join(APP_DIR, "wallet-orders"))
ROOT = os.environ.get("SHIP_ROOT", "/documents")
CERT, KEY, WWDR = (os.path.join(KIT, f) for f in ("order-type-id.pem", "order-type-id.key", "AppleWWDRCA.pem"))
CSR = os.path.join(KIT, "order-type-id.csr")
MAPKIT_KEY = os.path.join(KIT, "mapkit.p8")   # 3.34.3: chiave MapKit JS (Apple Mappe nella scheda), facoltativa
PARCEL_KEY = os.path.join(KIT, "parcel.key")   # 3.36.0: chiave API di Parcel (Premium), facoltativa; mai in pagina o nei log
PARCEL_BUDGET = os.path.join(APP_DIR, "state", "parcel-budget.json")
PARCEL_CATALOG = os.path.join(APP_DIR, "state", "parcel-carriers.json")

# Nessun valore di una casa precisa nel codice (3.32.0): chi installa iCloud Control mette i suoi identificativi Apple e il
# suo indirizzo pubblico dalla procedura guidata della scheda (settings.json, sezione "shipments") o con le variabili.
DEFAULTS = {"order_type_id": "", "merchant_id": "", "team_id": "", "public_url": "", "email": True, "days": 30, "interval": 900,
            "mapkit_key_id": "", "parcel_person": ""}
ENV = {"order_type_id": "WALLET_ORDER_TYPE_ID", "merchant_id": "WALLET_MERCHANT_ID", "team_id": "WALLET_TEAM_ID",
       "public_url": "WALLET_URL", "email": "SHIP_EMAIL", "days": "SHIP_DAYS", "interval": "SHIP_INTERVAL"}


def conf():
    try:
        saved = json.load(open(SETTINGS)).get("shipments", {})
    except (OSError, ValueError):
        saved = {}
    c = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    for k, e in ENV.items():
        if os.environ.get(e):
            v = os.environ[e]
            c[k] = (v == "1") if k == "email" else int(v) if k in ("days", "interval") else v
    c["public_url"] = (c["public_url"] or "").strip()
    if c["public_url"] and not c["public_url"].endswith("/"):
        c["public_url"] += "/"
    return c


def save_conf(**kw):
    try:
        d = json.load(open(SETTINGS))
    except (OSError, ValueError):
        d = {}
    d.setdefault("shipments", {}).update({k: v for k, v in kw.items() if k in DEFAULTS})
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, SETTINGS)


def ready():
    """Wallet utilizzabile: identificativi, indirizzo pubblico HTTPS e certificato presenti."""
    c = conf()
    return bool(c["order_type_id"] and c["merchant_id"] and c["public_url"].startswith("https://") and can_sign())

STATE = {"last": None}
_lock = threading.Lock()
store = Store(DB)


def can_sign():
    return all(os.path.exists(p) for p in (CERT, KEY, WWDR))


def order_cfg():
    c = conf()
    return {"orderTypeIdentifier": c["order_type_id"], "merchantIdentifier": c["merchant_id"],
            "managementBaseURL": c["public_url"] + "shipments", "webServiceURL": c["public_url"], "merchantLogo": "logo"}


_signer = {}


def build(oid):
    if "s" not in _signer:
        _signer["s"] = package.Signer(wwdr=WWDR, cert=CERT, key=KEY)
    o = store.order(oid)
    return package.build(model.build_order(o, order_cfg()), png.logo_set("logo"), _signer["s"])


def package_for(oid):
    o = store.order(oid)
    if o["package"] is None or o["package_updated"] != o["updated_at"]:
        pkg = build(oid)
        store.save_package(oid, pkg, o["updated_at"])
        return pkg
    return o["package"]


class V1:
    """Instrada /v1/* al web service di Wallet prima di Flask (quindi senza login); tutto il resto va a Flask.
    Senza configurazione Wallet risponde 404: niente superficie pubblica finché non serve."""

    def __init__(self, app):
        self.app = app

    def __call__(self, env, start):
        if env.get("PATH_INFO", "").startswith("/v1/"):
            otid = conf()["order_type_id"]
            if not otid:
                start("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "9")])
                return [b"not found"]
            return WebService(store, {"orderTypeIdentifier": otid, "download_secret": ""}, build)(env, start)
        return self.app(env, start)


# ---- ciclo periodico
def apns_cfg():
    return {"auth": "cert", "environment": "production", "cert": CERT, "key": KEY, "orderTypeIdentifier": conf()["order_type_id"], "payload": "{}"}


def _creds(container):
    """Account iCloud della persona (solo dentro il container: la password non esce dal processo)."""
    try:
        accs = json.load(open(f"/appdata/{container}/pim-accounts.json"))["accounts"]
        return next((a for a in accs if a.get("type") == "icloud" and a.get("email") and a.get("password")), None)
    except (OSError, ValueError, KeyError):
        return None


def _line(s):
    st = model.STATUS_MAP.get(s["status"], model.STATUS_MAP["unknown"])[1]
    eta = (" — consegna prevista " + _eta_text(s["eta"], s.get("eta_window"))) if s.get("eta") else ""
    pick = (" — " + s["pickup_note"]) if s.get("pickup_note") else ""
    until = (", ritiro entro il " + _eta_text(s["pickup_until"], "")) if s.get("pickup_until") else ""
    return f"• {display_name(s)}: {s['carrier_name']} {s.get('tracking_display') or s['tracking']} — {st}{eta}{pick}{until}"


_PUB = {"t": 0, "ok": False, "why": ""}


def public_ok(force=False):
    """/v1 raggiungibile da Internet (POST /v1/log → 200 attraverso il tunnel)? Risultato tenuto 30 minuti. Le email con
    l'ordine partono solo se sì: un ordine aggiunto mentre /v1 è bloccato (es. Access senza Bypass) non si aggiornerebbe."""
    if not force and time.time() - _PUB["t"] < 1800:
        return _PUB["ok"]
    import urllib.request
    url = conf()["public_url"] + "v1/log"
    try:
        req = urllib.request.Request(url, data=b'{"logs":[]}', method="POST", headers={"User-Agent": "iCloudControl-verifica"})
        op = urllib.request.build_opener(type("NoRedirect", (urllib.request.HTTPRedirectHandler,), {"redirect_request": lambda *a, **k: None}))
        code = op.open(req, timeout=20).status
        _PUB.update(ok=code == 200, why=f"HTTP {code}")
    except Exception as e:
        _PUB.update(ok=False, why=f"{type(e).__name__}: {str(e)[:120]}")
    _PUB["t"] = time.time()
    return _PUB["ok"]


def send_emails(person_container, log=print):
    """Una email per persona con i .order delle spedizioni nuove da consegnare (una volta sola per spedizione)."""
    if not conf()["email"] or not ready():
        return 0
    if not public_ok():
        log(f"spedizioni: email in attesa, {conf()['public_url']}v1 non raggiungibile da Internet ({_PUB['why']})")
        return 0
    todo = {}
    for s in store.shipments():
        if s.get("emailed") or s.get("hidden") or not model.proposable(s)[0]:
            continue
        todo.setdefault(s["person"], []).append(s)
    sent = 0
    for person, items in todo.items():
        acc = _creds(person_container.get(person, ""))
        if not acc:
            log(f"spedizioni: nessun account iCloud con password per app per {person}, email non inviata")
            continue
        msg = EmailMessage()
        msg["From"] = f"Spedizioni di casa <{acc['email']}>"; msg["To"] = acc["email"]
        n = len(items)
        msg["Subject"] = "Spedizioni in arrivo: aggiungile a Wallet" if n > 1 else f"Spedizione in arrivo: {display_name(items[0])}"
        msg["Date"] = formatdate(localtime=True); msg["Message-ID"] = make_msgid(domain=acc["email"].rsplit("@", 1)[-1])
        msg.set_content(f"Ciao {person},\n\nnella tua posta {'ci sono' if n > 1 else 'c’è'} {n} spedizion{'i' if n > 1 else 'e'} non ancora "
                        f"consegnat{'e' if n > 1 else 'a'}:\n\n" + "\n".join(_line(s) for s in items) +
                        "\n\nSull'iPhone apri l'allegato .order e tocca «Aggiungi»: va in Wallet → Ordini e poi si aggiorna da solo."
                        f"\nTutte le spedizioni: {conf()['public_url']}shipments\n\n— Spedizioni di casa (iCloud Control)\n")
        for s in items:
            name = f"{s['carrier_name'].replace(' ', '')}-{(s.get('tracking_display') or s['tracking']).replace(' ', '')}.order"
            msg.add_attachment(package_for(s["order_identifier"]), maintype="application", subtype="vnd.apple.finance.order", filename=name)
        try:
            with smtplib.SMTP("smtp.mail.me.com", 587, timeout=60) as smtp:
                smtp.starttls(context=ssl.create_default_context()); smtp.login(acc["email"], acc["password"]); smtp.send_message(msg)
        except Exception as e:
            log(f"spedizioni: email per {person} non inviata ({type(e).__name__})")
            continue
        for s in items:
            store.set_data(s["id"], emailed=time.time())
        sent += 1
        log(f"spedizioni: email a {person} con {n} ordine/i")
    return sent


def run_once(person_container, index, log=print, persons=None):
    with _lock:
        t0 = time.time()
        res = BS.scan(ROOT, int(conf()["days"]), persons, None, log=open(os.devnull, "w"), index=index)
        n, skipped, ch1 = BSY.import_scan(store, res)
        ch3 = parcel_once(log)   # 3.36.0: spedizioni di Parcel, unite a quelle della posta senza doppioni
        ch2 = ch3 + BSY.refresh_carriers(store, log=log) + BSY.decode_qr(store, ROOT, log) + BSY.close_delivered(store)   # 3.34.6: chiusura dopo 7 giorni
        pushed = []
        if ready():
            for oid in sorted(set(ch1 + ch2)):
                if store.push_tokens(oid):
                    pushed += apns.notify_order(store, apns_cfg(), oid)
        mails = send_emails(person_container, log)
        st = {"when": time.time(), "seconds": round(time.time() - t0, 1), "scan": res["stats"], "imported": n, "skipped": skipped,
              "changed": len(set(ch1 + ch2)), "pushes": [p["status"] for p in pushed], "emails": mails, "signing": ready(),
              "public_v1": _PUB["ok"], "public_why": _PUB["why"],
              "parcel": {p: {k: (_PST.get(p) or {}).get(k) for k in ("ok", "new", "merged", "n")} for p in parcel_persons()} or None}
        STATE["last"] = st
        try:
            with open(STATUS_FILE + ".tmp", "w") as f:
                json.dump(st, f)
            os.replace(STATUS_FILE + ".tmp", STATUS_FILE)
        except OSError:
            pass
        log(f"spedizioni: {n} da consegnare, {len(set(ch1 + ch2))} cambiate, push {len(pushed)}, email {mails} ({st['seconds']} s)")
        return st


def loop(person_container_fn, index, log=print):
    time.sleep(90)
    while True:
        try:
            run_once(person_container_fn(), index, log)
        except Exception as e:
            log(f"spedizioni: giro fallito ({type(e).__name__}: {str(e)[:200]})")
        time.sleep(max(300, int(conf()["interval"])))


def status():
    if STATE["last"]:
        return STATE["last"]
    try:
        return json.load(open(STATUS_FILE))
    except (OSError, ValueError):
        return {}


# ---- dati per la scheda
STATUS_COLOR = {"ordered": "var(--acc)", "label_created": "var(--bad)", "in_transit": "var(--warn)", "out_for_delivery": "var(--ok)",
                "available_for_pickup": "var(--acc)", "exception": "var(--bad)", "returned": "var(--mut)",
                "unknown": "var(--mut)", "detected": "var(--mut)", "delivered": "var(--ok)"}
STATUS_LABEL = {"ordered": "Ordinato", "label_created": "Etichetta creata", "in_transit": "In viaggio", "out_for_delivery": "In consegna oggi",
                "available_for_pickup": "Da ritirare", "exception": "Problema", "returned": "Reso",
                "unknown": "Da verificare", "detected": "Rilevata", "delivered": "Consegnata"}


def display_name(s):
    return s.get("user_name") or s.get("shop_name") or s["carrier_name"]


def visible(persons):
    """Spedizioni delle persone visibili, non consegnate e non tolte (solo quelle da consegnare)."""
    out = []
    for s in store.shipments():
        if s["person"] not in persons or s.get("hidden") or s["status"] == "returned":
            continue
        if s["status"] == "delivered" and not model.recently_delivered(s):   # 3.34.6: consegnate in vista per una settimana
            continue
        ok, why = model.proposable(s)
        s["stale"] = "" if ok or s["status"] == "delivered" else why
        s["name"] = display_name(s)
        s["color"] = STATUS_COLOR.get(s["status"], "var(--mut)")
        s["label"] = STATUS_LABEL.get(s["status"], s["status"])
        s["last_text"] = s.get("status_text") or model.STATUS_MAP.get(s["status"], model.STATUS_MAP["unknown"])[1]
        s["eta_text"] = _eta_text(s["eta"], s.get("eta_window")) if s.get("eta") else ""
        s["url"] = model.public_url(s)
        s["code_format"] = BC.BARCODE_FORMAT.get(s["carrier"], "qr")   # 3.35.2: Amazon = Code 128, gli altri QR
        reg = store.registrations(s["order_identifier"])
        s["wallet"] = "registrata" if reg else ("generata" if s.get("generated") else "")
        out.append(s)
    return out


def timeline(s):
    """Eventi del corriere (con luogo) e delle email, dal più recente."""
    evs = [{"t": e["t"], "place": e["place"], "text": e["text"], "source": "corriere"} for e in store.events(s["id"])]
    from datetime import datetime
    for e in s.get("events") or []:
        try:
            t = datetime.fromtimestamp(e["t"]).astimezone().isoformat(timespec="minutes")
        except (TypeError, ValueError, OSError):
            continue
        evs.append({"t": t, "place": "", "text": model.STATUS_MAP.get(e.get("status"), model.STATUS_MAP["unknown"])[1],
                    "source": "email " + (e.get("from") or "")})
    evs.sort(key=lambda e: e["t"], reverse=True)
    return evs


# 3.36.3: sigle dei paesi nei nomi dei depositi (Parcel/BRT scrive «CHR-FR NORD», «DPD-GE-SPAGNA»); il paese dopo la
# virgola, in quei casi, è quello di destinazione e non del deposito, quindi non si usa.
_COUNTRY = {"FR": "Francia", "FRANCIA": "Francia", "DE": "Germania", "GERMANIA": "Germania", "ES": "Spagna", "SPAGNA": "Spagna",
            "NL": "Paesi Bassi", "OLANDA": "Paesi Bassi", "BE": "Belgio", "BELGIO": "Belgio", "PL": "Polonia", "POLONIA": "Polonia",
            "AT": "Austria", "AUSTRIA": "Austria", "CH": "Svizzera", "SVIZZERA": "Svizzera", "UK": "Regno Unito", "GB": "Regno Unito",
            "PT": "Portogallo", "PORTOGALLO": "Portogallo", "CN": "Cina", "CINA": "Cina"}
_DEPOT = re.compile(r"^(?:DPD|CHR|BRT|GLS|UPS|DHL|TNT|SDA|GEO|PNL|CP)[- ]+(.+)$", re.I)


def place_alternatives(p):
    """Altre ricerche per un luogo scritto come sigla di deposito: «CHR-FR NORD, Italy» → «NORD, Francia», «Francia»;
    «DPD-GE-SPAGNA, Italy» → «Spagna». Lista vuota per i luoghi normali (città, frazioni)."""
    m = _DEPOT.match(p.split(",")[0].strip())
    if not m:
        return []
    toks = [t for t in re.split(r"[-\s]+", m.group(1).upper()) if t]
    country = next((_COUNTRY[t] for t in toks if t in _COUNTRY), "")
    rest = [t.title() for t in toks if t not in _COUNTRY and len(t) >= 3]
    alts = []
    if country:
        if rest:
            alts.append(f"{' '.join(rest)}, {country}")
        alts.append(country)
    elif rest:
        alts.append(f"{' '.join(rest)}, Italia")
    return alts


def route_queries(s):
    """Luoghi da mettere in mappa, dal più vecchio: luoghi degli eventi del corriere, poi punto di ritiro o destinazione.
    «alts»: ricerche di riserva se la prima non trova niente (sigle dei depositi, 3.36.3)."""
    qs, seen = [], set()
    for e in reversed(store.events(s["id"])):
        p = (e.get("place") or "").strip()
        if not p or p.lower() in seen or re.search(r"\bhub\b|internazionale", p, re.I):
            continue
        seen.add(p.lower())
        city = (s.get("dest") or "").split(",")[0].strip()
        qs.append({"q": f"{p}, {city}, Italia" if city and city.lower() not in p.lower() else f"{p}, Italia", "label": p, "kind": "event", "t": e["t"],
                   "alts": place_alternatives(p)})
    if s.get("pickup_note"):
        note = s["pickup_note"].split(" — ")[0]   # 3.35.2: dopo « — » ci sono gli orari (Amazon), non l'indirizzo
        street = r"((?:VIA|VIALE|PIAZZA|CORSO|LARGO|Via|Viale|Piazza|Corso|Largo)\b.+)$"
        m = re.search(r"\b(?:in|presso) " + street, note) or re.search(r"\b" + street, note)
        qs.append({"q": (m.group(1) if m else note) + ", Italia", "label": s["pickup_note"], "kind": "pickup"})
    elif s.get("dest"):
        qs.append({"q": s["dest"] + ", Italia", "label": s["dest"], "kind": "dest"})
    return qs


# ---- procedura guidata Wallet (3.32.0): passi per chi installa iCloud Control da zero
def wizard():
    """Stato di ogni passo, senza segreti. Il certificato si verifica qui: UID = Order Type ID, OU = Team ID, scadenza,
    intermedio Apple WWDR giusto, chiave che corrisponde."""
    from wallet_orders import certs
    c = conf()
    steps = {"ids": bool(c["order_type_id"] and c["merchant_id"] and c["team_id"]), "key": os.path.exists(KEY) and os.path.exists(CSR),
             "cert": os.path.exists(CERT), "wwdr": os.path.exists(WWDR), "url": c["public_url"].startswith("https://")}
    cert = {}
    if steps["cert"]:
        try:
            probs, d = certs.check(CERT, c["order_type_id"], c["team_id"], WWDR if steps["wwdr"] else None)
            cert = {"uid": d["uid"], "team": d["team"], "issuer": f"{d['issuer_cn']} {d['issuer_ou'] or ''}".strip(),
                    "days_left": d["days_left"], "problems": probs, "key_match": _key_matches()}
            if not cert["key_match"]:
                cert["problems"].append("il certificato non corrisponde alla chiave generata qui")
        except Exception as e:
            cert = {"problems": [f"certificato illeggibile ({type(e).__name__})"]}
    steps["ok"] = all(steps[k] for k in ("ids", "key", "cert", "wwdr", "url")) and not cert.get("problems")
    steps["maps"] = mapkit_ready()
    steps["parcel"] = parcel_ready()
    persons = mail_persons()
    return {"conf": c, "steps": steps, "cert": cert, "persons": persons,
            "parcel": [{"person": p, **parcel_status(p)} for p in sorted(set(persons) | set(parcel_persons()))]}


def _openssl(*args, data=None):
    import subprocess
    r = subprocess.run(["openssl", *args], input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.decode(errors="replace").strip().splitlines() or ["openssl"])[-1][:200])
    return r.stdout


def _key_matches():
    try:
        return _openssl("x509", "-in", CERT, "-noout", "-pubkey") == _openssl("pkey", "-in", KEY, "-pubout")
    except Exception:
        return False


def make_csr(common_name="Spedizioni"):
    """Chiave RSA 2048 e richiesta di certificato generate DENTRO il container (la chiave non esce mai). Non sovrascrive."""
    os.makedirs(KIT, mode=0o700, exist_ok=True)
    if os.path.exists(KEY):
        raise RuntimeError("chiave già presente: per rifarla rimuovila prima manualmente")
    old = os.umask(0o077)
    try:
        cn = re.sub(r"[^A-Za-z0-9 ._-]", "", common_name)[:60] or "Spedizioni"
        _openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", KEY, "-out", CSR, "-subj", f"/CN={cn}")
    finally:
        os.umask(old)
    return open(CSR, "rb").read()


def save_cert(data):
    """Certificato scaricato dal portale Apple (.cer DER o PEM) → PEM; poi l'intermedio Apple WWDR indicato dal certificato."""
    os.makedirs(KIT, mode=0o700, exist_ok=True)
    pem = data if b"BEGIN CERTIFICATE" in data else _openssl("x509", "-inform", "DER", "-outform", "PEM", data=data)
    issuer = _openssl("x509", "-noout", "-issuer", "-nameopt", "RFC2253", data=pem).decode()
    with open(CERT + ".tmp", "wb") as f:
        f.write(pem)
    os.chmod(CERT + ".tmp", 0o600); os.replace(CERT + ".tmp", CERT)
    gen = (re.search(r"OU=(G\d)", issuer) or [None, "G4"])[1]
    fetch_wwdr(gen)
    return gen


def fetch_wwdr(gen="G4"):
    """Intermedio Apple WWDR dal sito ufficiale (apple.com/certificateauthority)."""
    import urllib.request
    if gen not in ("G3", "G4", "G5", "G6"):
        raise RuntimeError("generazione WWDR sconosciuta")
    der = urllib.request.urlopen(f"https://www.apple.com/certificateauthority/AppleWWDRCA{gen}.cer", timeout=30).read(64 * 1024)
    pem = _openssl("x509", "-inform", "DER", "-outform", "PEM", data=der)
    with open(WWDR + ".tmp", "wb") as f:
        f.write(pem)
    os.chmod(WWDR + ".tmp", 0o600); os.replace(WWDR + ".tmp", WWDR)


def summary(persons):
    """Riquadro del Riepilogo (3.32.2): spedizioni da consegnare delle persone indicate."""
    rows = [s for s in store.shipments() if s["person"] in persons and not s.get("hidden") and model.proposable(s)[0]]
    by = {}
    for s in rows:
        by[s["status"]] = by.get(s["status"], 0) + 1
    return {"n": len(rows), "today": by.get("out_for_delivery", 0), "pickup": by.get("available_for_pickup", 0),
            "issue": by.get("exception", 0)}


def qr_image(s):
    """(byte, tipo) del QR di ritiro: generato dal testo (BRT, o letto dall'immagine) oppure l'immagine originale dell'email
    (Poste, InPost), presa dal file della posta in sola lettura e solo sotto la cartella della posta."""
    if s.get("qr_text") and BC.BARCODE_FORMAT.get(s.get("carrier", "")) == "code128":   # 3.35.2: Amazon, come nell'email
        from bridge import code128
        return code128.svg(s["qr_text"]).encode(), "image/svg+xml"
    if s.get("qr_text"):
        import io, qrcode, qrcode.image.svg
        buf = io.BytesIO()
        qrcode.make(s["qr_text"], image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2).save(buf)
        return buf.getvalue(), "image/svg+xml"
    img = s.get("qr_image") or {}
    p = os.path.realpath(img.get("path") or "")
    if not p.startswith(os.path.realpath(ROOT) + os.sep) or not os.path.isfile(p):
        return None
    from bridge import mailparse
    return mailparse.image_part(p, img.get("name", ""), img.get("cid", ""))


# ---- Parcel (3.36.0): con la chiave API le consegne dell'app Parcel entrano nella scheda e in Wallet.
# 3.59.0: una chiave per persona (wallet-orders/parcel/<Persona>.key), ognuna col suo limite di 20 letture all'ora; le
# consegne nuove vanno alla persona della chiave. La chiave unica di prima (parcel.key + «parcel_person») diventa quella
# del suo titolare al primo uso.
PARCEL_DIR = os.path.join(KIT, "parcel")
_PST = {}   # persona → {"when", "ok", "why", "new", "merged", "n"}
_PERSON_RE = re.compile(r"[^\W_][\w .'-]{0,59}")


def _parcel_name(person):
    person = (person or "").strip()
    if not _PERSON_RE.fullmatch(person) or person.endswith((".", " ")):
        raise RuntimeError("nome della persona non valido")
    return person


def parcel_key_path(person):
    return os.path.join(PARCEL_DIR, _parcel_name(person) + ".key")


def parcel_budget_path(person):
    return os.path.join(APP_DIR, "state", f"parcel-budget-{_parcel_name(person)}.json")


def _parcel_migrate():
    """Chiave unica della 3.36 → chiave del suo titolare (una volta sola)."""
    if not os.path.exists(PARCEL_KEY):
        return
    try:
        who = _parcel_name(conf()["parcel_person"] or (mail_persons() or ["Parcel"])[0])
        os.makedirs(PARCEL_DIR, mode=0o700, exist_ok=True)
        if not os.path.exists(parcel_key_path(who)):
            os.replace(PARCEL_KEY, parcel_key_path(who))
            if os.path.exists(PARCEL_BUDGET):
                os.replace(PARCEL_BUDGET, parcel_budget_path(who))
    except (OSError, RuntimeError):
        pass


def parcel_persons():
    """Le persone con una chiave di Parcel salvata."""
    _parcel_migrate()
    try:
        return sorted(f[:-4] for f in os.listdir(PARCEL_DIR) if f.endswith(".key") and _PERSON_RE.fullmatch(f[:-4]))
    except OSError:
        return []


def parcel_ready():
    return bool(parcel_persons())


def parcel_status(person):
    """Stato della lettura di Parcel di una persona, senza la chiave: on (chiave salvata), ok (True/False/None), why, n, merged, new."""
    try:
        on = os.path.exists(parcel_key_path(person)) if person in parcel_persons() else False
    except RuntimeError:
        on = False
    st = _PST.get(person) or {}
    return {"on": on, "ok": st.get("ok") if on else None, "why": st.get("why", "") if on else "",
            "n": st.get("n", 0), "merged": st.get("merged", 0), "new": st.get("new", 0), "when": st.get("when", 0) if on else 0}


def mail_persons():
    """Le persone con la posta copiata da iclouddr (stesso criterio della scansione), non le altre cartelle di /documents."""
    try:
        return sorted({p for p, _, _ in BS.maildirs(ROOT)})
    except OSError:
        return []


def parcel_once(log=print):
    """Per ogni persona con la chiave, una lettura di GET deliveries (filter_mode=recent: anche le consegnate di recente, così
    le chiude), al massimo ogni 10 minuti (limite di Parcel: 20 all'ora per chiave). Ritorna gli orderIdentifier cambiati."""
    persons = parcel_persons()
    due = [p for p in persons if time.time() - (_PST.get(p) or {}).get("when", 0) >= 600]
    if not due:
        return []
    from bridge import parcel as P
    try:
        names = P.catalog(PARCEL_CATALOG)
    except Exception:
        names = {}
    changed = []
    for who in due:
        st = _PST.setdefault(who, {"when": 0, "ok": None, "why": "", "new": 0, "merged": 0, "n": 0})
        st["when"] = time.time()
        try:
            r = P.Client(parcel_key_path(who), parcel_budget_path(who)).deliveries("recent")
        except Exception as e:
            r = {"success": False, "error_message": type(e).__name__}
        if not r.get("success"):
            st.update(ok=False, why=str(r.get("error_message") or "risposta senza esito")[:120])
            log(f"spedizioni: Parcel di {who} non letto ({st['why']})")
            continue
        ch, new, merged = BSY.merge_parcel(store, r.get("deliveries") or [], who, names, log=log)
        changed += ch
        st.update(ok=True, why="", new=new, merged=merged, n=len(r.get("deliveries") or []))
        log(f"spedizioni: Parcel di {who}: {st['n']} consegne, {merged} già note, {new} nuove")
    return changed


def save_parcel_key(key, person):
    key = (key or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{16,200}", key):
        raise RuntimeError("la chiave API di Parcel si genera su web.parcelapp.net (serve Parcel Premium)")
    path = parcel_key_path(person)
    _parcel_migrate()
    os.makedirs(PARCEL_DIR, mode=0o700, exist_ok=True)
    with open(path + ".tmp", "w") as f:
        f.write(key)
    os.chmod(path + ".tmp", 0o600); os.replace(path + ".tmp", path)
    _PST.pop(person, None)   # lettura al prossimo giro


def remove_parcel_key(person):
    try:
        os.remove(parcel_key_path(person))
    except (OSError, RuntimeError):
        pass
    _PST.pop(person, None)


# ---- Apple Mappe (MapKit JS) nella scheda (3.34.3): dalla 3.66.0 l'unica mappa; senza chiave niente mappa
def mapkit_ready():
    c = conf()
    return bool(c["mapkit_key_id"] and c["team_id"] and os.path.exists(MAPKIT_KEY))


def mapkit_token(origin, ttl=1800):
    """Gettone JWT ES256 per MapKit JS, firmato con la chiave .p8 dentro il container; vale 30 minuti e solo per l'origine
    della pagina (https://icloud.example.com). La chiave non esce mai."""
    import subprocess
    from wallet_orders.apns import _b64, _der2raw
    c = conf(); now = int(time.time())
    h = _b64(json.dumps({"alg": "ES256", "kid": c["mapkit_key_id"], "typ": "JWT"}).encode())
    p = _b64(json.dumps({"iss": c["team_id"], "iat": now, "exp": now + ttl, "origin": origin}).encode())
    si = h + b"." + p
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", MAPKIT_KEY], input=si, capture_output=True, check=True).stdout
    return (si + b"." + _b64(_der2raw(sig))).decode()


def save_mapkit_key(data, key_id):
    if b"BEGIN PRIVATE KEY" not in data or len(data) > 4096:
        raise RuntimeError("serve il file .p8 della chiave MapKit JS scaricato dal portale Apple")
    if not re.fullmatch(r"[A-Z0-9]{10}", key_id or ""):
        raise RuntimeError("il Key ID è di 10 caratteri (lettere maiuscole e numeri)")
    os.makedirs(KIT, mode=0o700, exist_ok=True)
    with open(MAPKIT_KEY + ".tmp", "wb") as f:
        f.write(data)
    os.chmod(MAPKIT_KEY + ".tmp", 0o600); os.replace(MAPKIT_KEY + ".tmp", MAPKIT_KEY)
    save_conf(mapkit_key_id=key_id)
