"""App iPhone «iCloud Control» (bridge) e scheda «Casa» (3.33.0).

L'app sul telefono di ogni persona legge ciò che solo iOS sa (Apple Casa, inventari di Foto, Contatti, Calendari, Promemoria),
lo manda qui e riceve lo stato dei container, il rinnovo 2FA e i dati per il ripristino selettivo. Contratto: docs/bridge-api.md.

- `/api/bridge/v1/*` è un'app Flask separata montata davanti alla GUI (come `/v1/*` di Wallet): niente login della GUI, si entra
  solo con il token del dispositivo (Bearer, sul server solo lo SHA-256). Il collegamento parte da «Dispositivi» con un QR
  monouso legato al profilo.
- Il server non scrive mai verso Apple: i ripristini li fa il telefono, dopo l'anteprima e la conferma della persona.
- Inventari e confronti valgono sempre e solo per la persona del profilo, anche per un amministratore.
- Casa è condivisa dalla famiglia: le fotografie di Apple Casa le vede ogni profilo.
- Orologio: lo scarto del NAS da time.apple.com (SNTP) e dei container iclouddr, per il 2FA e i token di Apple.
Stato in /app/state/bridge/ (600); chiave APNs (.p8) in /app/state/bridge/apns/, mai nell'immagine né in git.
"""
import base64, gzip, hashlib, json, os, re, secrets, socket, struct, subprocess, threading, time, unicodedata, urllib.parse, zlib

from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.middleware.dispatcher import DispatcherMiddleware

_G = {}


class _A:
    def __getattr__(self, k):
        return _G[k]


A = _A()
APP_DIR = os.environ.get("APP_DIR", "/app")
BASE = os.path.join(APP_DIR, "state", "bridge")
DEV_FILE = os.path.join(BASE, "devices.json")
CASA_DIR = os.path.join(BASE, "casa")
INV_DIR = os.path.join(BASE, "inventory")
AUDIT = os.path.join(BASE, "audit.log")
APNS_DIR = os.path.join(BASE, "apns")
BUNDLE = os.environ.get("BRIDGE_BUNDLE_ID", "com.sdimambro.icloudcontrol")
NTP_HOST = os.environ.get("BRIDGE_NTP", "time.apple.com")
CASA_MAX = 400
MAX_BODY = 64 * 1024 * 1024
KINDS = ("photos", "contacts", "events", "reminders")
# 3.47.3: l'app iPhone dalla build 13 (1.0.0) chiede sempre conferma prima di usare un link o un QR di collegamento, mostra
# il server e non manda gli header di Cloudflare Access a un server diverso da quello salvato: punto dell'audit chiuso.
ENROLL_CONFIRM = True
CODE_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # niente 0/O e 1/I: il codice si può anche scrivere a mano
_lock = threading.RLock()
_fails = {}


# ---------------------------------------------------------------------------------------------------- file di stato
def _load(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _db():
    d = _load(DEV_FILE, {})
    d.setdefault("devices", {}); d.setdefault("codes", {})
    return d


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def audit(action, ok=True, target="", dev=None):
    """Registro senza contenuti: chi, quale dispositivo, cosa, su chi, esito."""
    try:
        os.makedirs(BASE, exist_ok=True)
        line = json.dumps({"ts": round(time.time()), "device": (dev or {}).get("id"), "profile": (dev or {}).get("profile"),
                           "action": action, "target": target, "ok": ok}, ensure_ascii=False)
        with open(AUDIT, "a") as f:
            f.write(line + "\n")
        if os.path.getsize(AUDIT) > 2_000_000:   # tiene le ultime ~10.000 righe
            lines = open(AUDIT).read().splitlines()[-10000:]
            open(AUDIT, "w").write("\n".join(lines) + "\n")
        os.chmod(AUDIT, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------- collegamento
def new_code(profile):
    """Codice monouso ABCD-EFGH, 15 minuti, legato al profilo. Sul disco solo l'hash."""
    code = "".join(secrets.choice(CODE_ALPHA) for _ in range(8))
    code = code[:4] + "-" + code[4:]
    with _lock:
        d = _db(); now = time.time()
        d["codes"] = {k: v for k, v in d["codes"].items() if v["exp"] > now}
        d["codes"][_h(code)] = {"profile": profile, "exp": now + 900}
        _save(DEV_FILE, d)
    return code


def enroll_link(code, server, lan=""):
    q = {"server": server.rstrip("/"), "code": code}
    if lan and lan.rstrip("/") != server.rstrip("/"):
        q["lan"] = lan.rstrip("/")
    return "icloudcontrol://enroll?" + urllib.parse.urlencode(q)


def qr_svg(data):
    import qrcode, qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    return img.to_string(encoding="unicode")


def addresses():
    """(indirizzo principale, indirizzo in casa) da proporre al telefono. Principale = indirizzo pubblico della procedura
    guidata (https, dietro Cloudflare Flask vede solo http); in casa = BRIDGE_LAN_URL o l'indirizzo con cui si è aperta la
    pagina, se è un IP o un nome locale."""
    pub = (A._settings().get("site", {}) or {}).get("public_url", "") if "_settings" in _G else ""
    here = request.host_url
    if request.headers.get("X-Forwarded-Proto", "") == "https" or "https" in request.headers.get("CF-Visitor", ""):
        here = "https://" + here.split("://", 1)[1]
    host = request.host.split(":")[0]
    local = bool(re.fullmatch(r"[0-9.]+|[a-z0-9-]+(\.local)?|localhost", host))
    lan = os.environ.get("BRIDGE_LAN_URL") or (here if local else "")
    return (pub or here).rstrip("/"), lan.rstrip("/")


def enroll_qr(profile, server=None):
    """Per la pagina «Dispositivi» e il passo «App iPhone» della procedura guidata: (codice, link, svg)."""
    main, lan = addresses()
    server = server or main
    code = new_code(profile)
    link = enroll_link(code, server, lan)
    return {"code": code, "link": link, "svg": qr_svg(link), "server": server.rstrip("/"), "lan": lan if lan != server.rstrip("/") else "", "minutes": 15}


def _enroll(body):
    code = re.sub(r"[^A-Z0-9]", "", str(body.get("code", "")).upper())
    code = code[:4] + "-" + code[4:]
    with _lock:
        d = _db(); now = time.time()
        rec = d["codes"].pop(_h(code), None)
        if not rec or rec["exp"] < now or not A.accounts.get(rec["profile"]):
            _save(DEV_FILE, d)
            return None
        token = secrets.token_urlsafe(32)
        did = "d_" + secrets.token_hex(6)
        d["devices"][did] = {"id": did, "profile": rec["profile"], "hash": _h(token), "created": now, "last_seen": now,
                             "name": str(body.get("name", ""))[:80], "model": str(body.get("model", ""))[:40],
                             "system": str(body.get("system", ""))[:40], "app_version": str(body.get("app_version", ""))[:40]}
        _save(DEV_FILE, d)
    return did, token, rec["profile"]


def devices(profile=None):
    d = _db()["devices"].values()
    return sorted([x for x in d if profile is None or x["profile"] == profile], key=lambda x: -x.get("last_seen", 0))


def revoke(did):
    with _lock:
        d = _db(); x = d["devices"].pop(did, None); _save(DEV_FILE, d)
    return x


def _device():
    m = re.match(r"Bearer\s+(\S+)", request.headers.get("Authorization", ""))
    if not m:
        return None
    hh = _h(m.group(1))
    with _lock:
        d = _db()
        for x in d["devices"].values():
            if secrets.compare_digest(x["hash"], hh):
                if not A.accounts.get(x["profile"]):
                    return None
                if time.time() - x.get("last_seen", 0) > 60:   # una scrittura al minuto basta
                    x["last_seen"] = time.time(); _save(DEV_FILE, d)
                return x
    return None


# ---------------------------------------------------------------------------------------------------- persone e permessi
def is_admin(profile):
    return A.accounts.is_admin(profile)


def own_person(profile):
    """Nome utente iCloud (config.json) del profilo: quello del container iclouddr-<profilo>."""
    return A._icloud_of(profile) or None


def persons_for(profile):
    users = A.cfg().get("users") or {}
    if is_admin(profile):
        return dict(users)
    own = own_person(profile)
    return {own: users[own]} if own in users else {}


def label_of(name):
    u = (A.cfg().get("users") or {}).get(name) or {}
    return u.get("label", name)


# ---------------------------------------------------------------------------------------------------- orologio
_CLOCK = {"t": 0, "v": None}


def sntp(host=NTP_HOST, timeout=3.0):
    """Scarto (ms) fra l'orologio locale e il server NTP, con il ritardo di andata e ritorno. Un solo pacchetto SNTP v4."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        t0 = time.time()
        s.sendto(b"\x23" + 47 * b"\0", (host, 123))
        data, _addr = s.recvfrom(48)
        t3 = time.time()
    finally:
        s.close()

    def ts(off):
        sec, frac = struct.unpack("!II", data[off:off + 8])
        return sec - 2208988800 + frac / 2 ** 32
    t1, t2 = ts(32), ts(40)
    return round(((t1 - t0) + (t2 - t3)) / 2 * 1000, 1), round(((t3 - t0) - (t2 - t1)) * 1000, 1), data[1]


def clock_check(force=False):
    """Scarto del NAS da time.apple.com e dei container iclouddr dall'orologio del NAS (in cache 10 minuti)."""
    if not force and _CLOCK["v"] and time.time() - _CLOCK["t"] < 600:
        return _CLOCK["v"]
    v = {"server": NTP_HOST, "checked": time.time(), "offset_ms": None, "delay_ms": None, "stratum": None, "ok": False, "error": "",
         "containers": []}
    try:
        v["offset_ms"], v["delay_ms"], v["stratum"] = sntp()
        v["ok"] = abs(v["offset_ms"]) < 1000
    except OSError as e:
        v["error"] = str(e)[:120]
    try:
        for n, u in (A.cfg().get("users") or {}).items():
            c = u.get("container")
            if not c:
                continue
            # l'ora si legge alla fine di «docker exec» (dopo l'avvio di Python), quindi si confronta con l'ora del NAS subito dopo:
            # resta solo il tempo di uscita del comando, pochi millisecondi (busybox date non ha i nanosecondi)
            rc, out, _e = A.sh(["docker", "exec", c, "python3", "-S", "-c", "import time; print(time.time())"], 15)
            t1 = time.time()
            try:
                d = round((float(out.strip()) - t1) * 1000)
                v["containers"].append({"name": c, "label": u.get("label", n), "diff_ms": d, "ok": abs(d) < 1000})
            except ValueError:
                v["containers"].append({"name": c, "label": u.get("label", n), "diff_ms": None, "ok": None})
    except Exception as e:   # noqa: BLE001 — il controllo dell'ora non deve mai rompere la pagina
        v["error"] = v["error"] or str(e)[:120]
    _CLOCK.update(t=time.time(), v=v)
    return v


# ---------------------------------------------------------------------------------------------------- stato dei container
_ST = {}


def status_levels(v):
    """3.59.0: le campanelle della GUI per l'app. level ∈ off, wait, ok, run, warn, bad (dal meno al più grave);
    text = motivo già tradotto. Niente chiavi, password o percorsi."""
    lv = lambda level, text: {"level": level or "off", "text": text or ""}
    out = {"level": "off", "session": None, "groups": [], "accounts": [], "parcel": None}
    if v.get("sess_lv"):
        out["session"] = lv(v["sess_lv"], v.get("sess_txt"))
    for g in v.get("acct_groups") or []:
        out["groups"].append({"title": g.get("title"), **lv(g.get("lv"), g.get("lv_txt")),
                              "services": [{"name": r.get("name"), **lv(r.get("lv"), r.get("lv_txt")),
                                            **({"pause": {"key": r["pause_key"], "paused": bool(r.get("paused")), "since": r.get("paused") or None}} if r.get("pause_key") else {})}
                                           for r in g.get("rows") or []]})   # 3.63.0: «pause» sulle righe dei drive
    for a in v.get("accounts") or []:
        out["accounts"].append({"id": a.get("id"), "label": a.get("label"), "type": a.get("type"), **lv(a.get("lv"), a.get("lv_txt"))})
    pa = v.get("parcel")
    if pa:
        out["parcel"] = {"on": bool(pa.get("on")), **lv(pa.get("lv"), pa.get("lv_txt"))}
    levels = [x["level"] for x in [out["session"] or {}] + out["groups"] if x]
    out["level"] = A.lv_worst(levels)
    return out


def person_status(name, u):
    hit = _ST.get(name)
    if hit and time.time() - hit[0] < 30:
        return hit[1]
    out = {"name": name, "label": u.get("label", name), "container": u.get("container"), "kind": A.utype(u), "exists": False,
           "running": False, "days": None, "auth_running": False, "stalled": False, "activity": "", "cycles": [], "pim": None, "errors": []}
    try:
        v = A.user_view(name, u)
        out.update(exists=bool(v.get("exists")), running=bool(v.get("running")), auth_running=bool(v.get("auth")),
                   stalled=bool(v.get("stalled")), activity=v.get("activity") or "")
        try:
            out["days"] = int(v.get("days")) if str(v.get("days", "")).lstrip("-").isdigit() else None
        except (TypeError, ValueError):
            pass
        out["cycles"] = [{"kind": c.get("kind"), "running_min": c.get("running_min"), "last_end": c.get("last_end") or ""} for c in v.get("cycles") or []]
        p = v.get("pim")
        if p:
            out["pim"] = {"ok": bool(p.get("ok")), "when": p.get("when") or "", "error": p.get("error")}
            if p.get("error"):
                out["errors"].append(f"PIM: {p['error']}"[:200])
        for a in v.get("accounts") or []:
            if a.get("error"):
                out["errors"].append(f"{a.get('label')}: {a['error']}"[:200])
        out["status"] = status_levels(v)
    except Exception as e:   # noqa: BLE001
        out["errors"].append(f"stato non letto: {e}"[:200])
    _ST[name] = (time.time(), out)
    return out


def act_auth(name, u):
    """(ok, messaggio, stato). 3.57.0: stato «password» (l'app deve chiedere la nuova password e mandarla a /password),
    «unavailable» (Apple rifiuta il servizio, nessun codice), «running» (accesso già in corso), «valid», «code», «error»."""
    if A.utype(u) == "iclouddrive":
        if not u.get("apple_id"):
            return False, "Manca l'Apple ID in config.json", "error"
        if not A.valid_apple(u["apple_id"]):   # 3.45.0
            return False, "L'Apple ID salvato non è valido: correggilo in iCloud Control", "error"
        force = A.d_force(u)   # 3.35.4: secondo «Rinnova» entro 2 minuti → codice nuovo; 3.35.6: anche se mancano ≤ 14 giorni
        if not A.d_start_auth(u["container"], u["apple_id"], force):   # 3.57.0: mai due accessi insieme
            return False, A.D_MSG["running"][:1].upper() + A.D_MSG["running"][1:], "running"
        st, out = A.d_auth_outcome(u["container"])   # 3.35.3: sessione ancora fidata → Apple non manda codici
        if st in ("password", "unavailable"):   # 3.57.0: nessun codice in arrivo
            _ST.pop(name, None)
            return False, A.D_MSG[st][:1].upper() + A.D_MSG[st][1:], st
        if st == "valid":
            _ST.pop(name, None)
            if force:
                A.d_finish(u["container"]); A.sh(["docker", "restart", u['container']], 120)
                return True, A._d_valid_text(u), "valid"
            return True, A.d_valid_msg(u, "Rinnova accesso Apple"), "valid"
        if st == "error":
            return False, "Accesso Apple non riuscito: " + out.replace("EXIT=", "")[-160:].strip(), "error"
    else:
        A.start_auth(u["container"])
    c = A.cfg()
    try:
        A.telegram(u.get("chat_id") or c.get("default_chat_id"), f"🔐 {name}: riautenticazione avviata dall'app iPhone. Apple invia il codice a 6 cifre; rispondi con: #{name} 123456")
    except Exception:   # noqa: BLE001
        pass
    _ST.pop(name, None)
    return True, "Rinnovo avviato: Apple manda il codice a 6 cifre ai dispositivi dell'Apple ID", "code"


def act_code(name, u, code):
    code = re.sub(r"\D", "", str(code or ""))
    if len(code) != 6:
        return {"ok": False, "state": "bad_code", "message": "Codice non valido: servono 6 cifre"}
    drive = A.utype(u) == "iclouddrive"
    ct = u["container"]
    if not (A.d_auth_running(ct) if drive else A.auth_running(ct)):
        return {"ok": False, "state": "no_auth", "message": "Nessun rinnovo in corso: prima «Rinnova accesso Apple»"}
    (A.d_send_code if drive else A.send_code)(ct, code)
    _ST.pop(name, None)
    if not drive:
        return {"ok": True, "state": "delivered", "message": "Codice consegnato: fra ~30 s si vedono i giorni rimanenti"}
    out = ""
    for _i in range(12):   # come la GUI, ma senza aspettare a vuoto: al massimo ~25 s
        time.sleep(2)
        _rc, out, _e = A.dexec(ct, "cat /tmp/2fa.log 2>/dev/null | tail -3")
        if "EXIT=" in out:
            break
    if "EXIT=0" in out and not re.search(r"failed|invalid|error", out, re.I):
        A.d_finish(ct); A.sh(["docker", "restart", ct], 120)
        return {"ok": True, "state": "renewed", "message": "Sessione Apple rinnovata, container riavviato"}
    if "EXIT=" in out:
        return {"ok": False, "state": "bad_code", "message": "Apple non ha accettato il codice: riprova «Rinnova accesso Apple»"}
    return {"ok": True, "state": "pending", "message": "Esito non ancora confermato: ricontrolla fra poco"}


def act_sync(name, u, restart=False):
    A._pim_kick(u)
    msg = "Note, promemoria, posta, calendari e contatti ripartono entro un minuto"
    if restart:
        rc, _o, err = A.sh(["docker", "restart", u['container']], 120)
        msg += "; Drive e Foto ripartono ora" if rc == 0 else f"; riavvio non riuscito ({err[-120:]})"
    _ST.pop(name, None)
    return True, msg


# ---------------------------------------------------------------------------------------------------- APNs
def apns_conf():
    s = _load(os.path.join(APP_DIR, "state", "settings.json"), {}).get("bridge", {})
    key_id = os.environ.get("BRIDGE_APNS_KEY_ID") or s.get("apns_key_id", "")
    team = os.environ.get("BRIDGE_TEAM_ID") or s.get("team_id", "")
    p8 = os.path.join(APNS_DIR, "AuthKey.p8")
    return {"key_id": key_id, "team_id": team, "p8": p8, "ready": bool(key_id and team and os.path.exists(p8))}


def save_apns(key_id, team_id, p8_bytes=None):
    sp = os.path.join(APP_DIR, "state", "settings.json")
    d = _load(sp, {})
    d.setdefault("bridge", {}).update(apns_key_id=key_id.strip(), team_id=team_id.strip())
    _save(sp, d)
    if p8_bytes:
        os.makedirs(APNS_DIR, exist_ok=True); os.chmod(APNS_DIR, 0o700)
        p = os.path.join(APNS_DIR, "AuthKey.p8")
        with open(p, "wb") as f:
            f.write(p8_bytes)
        os.chmod(p, 0o600)


def _apns_send(dev, payload, background=False):
    """Una notifica a un dispositivo. HTTP/2 con curl (la libreria standard non lo ha); intestazioni e token passano a curl
    dallo stdin, mai sulla riga di comando. Ritorna (codice HTTP, motivo)."""
    from wallet_orders import apns as W
    c = apns_conf()
    if not c["ready"] or not dev.get("push"):
        return 0, "APNs non configurato"
    host = W.HOSTS["sandbox" if dev.get("push_env") == "sandbox" else "production"]
    tok = W.jwt_token(c["p8"], c["key_id"], c["team_id"])
    lines = [f'url = "{host}/3/device/{dev["push"]}"', "http2", "silent", 'request = "POST"', 'write-out = "\\n%{http_code}"',
             f'header = "apns-topic: {BUNDLE}"', f'header = "apns-push-type: {"background" if background else "alert"}"',
             f'header = "apns-priority: {5 if background else 10}"', f'header = "authorization: bearer {tok}"',
             'data = "' + json.dumps(payload).replace("\\", "\\\\").replace('"', '\\"') + '"']
    try:
        r = subprocess.run([W.CURL, "-K", "-"], input=("\n".join(lines) + "\n").encode(), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 0, str(e)[:120]
    out = r.stdout.decode("utf-8", "replace").rsplit("\n", 1)
    code = int(out[-1]) if out and out[-1].isdigit() else 0
    reason = ""
    if len(out) > 1 and out[0].strip():
        try:
            reason = json.loads(out[0]).get("reason", "")
        except ValueError:
            reason = out[0][:120]
    if code == 410 or reason in ("BadDeviceToken", "Unregistered"):   # token non più valido: lo si dimentica
        with _lock:
            d = _db(); x = d["devices"].get(dev["id"])
            if x:
                x.pop("push", None); _save(DEV_FILE, d)
    return code, reason


def push(profiles, title, body, kind="info", person=None, background=False):
    """Avviso ai dispositivi dei profili indicati (None = tutti). Ritorna quanti l'hanno ricevuto da APNs (200)."""
    n = 0
    for dev in devices():
        if profiles is not None and dev["profile"] not in profiles:
            continue
        payload = {"aps": {"content-available": 1}, "kind": "refresh"} if background else \
            {"aps": {"alert": {"title": title, "body": body}, "sound": "default"}, "kind": kind, "person": person}
        code, _r = _apns_send(dev, payload, background)
        n += code == 200
    return n


# ---------------------------------------------------------------------------------------------------- Casa
def _strip_live(homes):
    """Copia senza i valori che cambiano da soli (stati, raggiungibilità): serve a capire se la configurazione è cambiata."""
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items() if k not in ("value", "reachable", "firmware")}
        if isinstance(o, list):
            return [clean(x) for x in o]
        return o
    return clean(homes)


def casa_index():
    return _load(os.path.join(CASA_DIR, "index.json"), [])


def casa_save(snap, dev):
    homes = snap.get("homes")
    if not isinstance(homes, list):
        raise ValueError("homes mancante")
    hsh = hashlib.sha256(json.dumps(_strip_live(homes), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with _lock:
        idx = casa_index()
        now = time.time()
        if idx and idx[-1]["hash"] == hsh:   # nessun cambiamento di configurazione: si aggiorna solo «vista l'ultima volta»
            idx[-1]["seen"] = now; idx[-1]["seen_device"] = dev["name"] or dev["id"]
            # i valori (stati) si tengono aggiornati nell'ultima fotografia
            _write_snap(idx[-1]["id"], snap, dev)
            _save(os.path.join(CASA_DIR, "index.json"), idx)
            return idx[-1]["id"], False
        sid = time.strftime("%Y%m%dT%H%M%S", time.gmtime(now)) + "-" + dev["id"]
        _write_snap(sid, snap, dev)
        cnt = {"homes": len(homes), "rooms": sum(len(h.get("rooms") or []) for h in homes),
               "accessories": sum(len(h.get("accessories") or []) for h in homes), "scenes": sum(len(h.get("scenes") or []) for h in homes),
               "automations": sum(len(h.get("automations") or []) for h in homes)}
        idx.append({"id": sid, "taken": snap.get("taken") or now, "received": now, "seen": now, "device": dev["name"] or dev["id"],
                    "profile": dev["profile"], "hash": hsh, "counts": cnt})
        for old in idx[:-CASA_MAX]:
            try:
                os.remove(os.path.join(CASA_DIR, old["id"] + ".json.gz"))
            except OSError:
                pass
        idx = idx[-CASA_MAX:]
        _save(os.path.join(CASA_DIR, "index.json"), idx)
        return sid, True


def _write_snap(sid, snap, dev):
    os.makedirs(CASA_DIR, exist_ok=True)
    p = os.path.join(CASA_DIR, sid + ".json.gz")
    with gzip.open(p + ".tmp", "wt", encoding="utf-8") as f:
        json.dump({**snap, "device": dev["name"] or dev["id"], "profile": dev["profile"]}, f, ensure_ascii=False)
    os.chmod(p + ".tmp", 0o600)
    os.replace(p + ".tmp", p)


def casa_load(sid):
    if not re.fullmatch(r"[0-9T]+-d_[0-9a-f]+", sid or ""):
        return None
    try:
        with gzip.open(os.path.join(CASA_DIR, sid + ".json.gz"), "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


HA_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

# ---- Casa in parole (3.34.x): HomeKit manda nomi di caratteristiche localizzati (italiano sul telefono di casa) e valori grezzi
# (0/1, true/false). Qui diventano verbi e frasi; si riconoscono sia i nomi italiani sia quelli inglesi.
_POWER = {"stato alimentazione", "power state", "on", "acceso"}
_ACTIVE = {"attivo/a", "attivo", "active"}
_TPOS = {"posizione finale", "target position"}
_TTEMP = {"temperatura finale", "target temperature"}
_BRIGHT = {"luminosità", "brightness"}
_LOCK = {"stato finale serratura", "stato blocco finale", "stato di destinazione del meccanismo di blocco", "lock target state"}
_SPEED = {"velocità di rotazione", "rotation speed"}
_MUTE = {"muto", "mute", "disattiva audio"}
_HC = {"stato finale riscaldamento/raffreddamento", "stato riscaldamento raffreddamento finale", "target heating cooling state"}
_SWITCH = {"evento interruttore programmabile", "programmable switch event"}
_CONTACT = {"stato sensore di contatto", "contact sensor state"}
_MOTION = {"movimento rilevato", "motion detected"}
_OCCUP = {"presenza rilevata", "occupazione rilevata", "occupancy detected"}
_LEAK = {"perdita rilevata", "leak detected"}
_PRESS = {0: "pressione singola", 1: "doppia pressione", 2: "pressione lunga"}
_DAYS = {"Mon": "lun", "Tue": "mar", "Wed": "mer", "Thu": "gio", "Fri": "ven", "Sat": "sab", "Sun": "dom"}


def _on(v):
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes")
    return bool(v)


def _num(v):
    try:
        f = float(v)
        return str(int(f)) if f == int(f) else str(round(f, 1)).replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def action_verb(char, v):
    """Verbo di un'azione di scena o automazione: «spegne», «apre», «imposta 22 °C»…"""
    c = (char or "").strip().lower()
    if c == "comando rapido":
        return "esegue un comando rapido"
    if c == "altra azione":
        return "fa un'altra azione"
    if c in _POWER or c in _ACTIVE:
        return "accende" if _on(v) else "spegne"
    if c in _TPOS:
        n = _num(v)
        return "apre" if n == "100" else "chiude" if n == "0" else f"porta al {n}%"
    if c in _TTEMP:
        return f"imposta {_num(v)} °C"
    if c in _BRIGHT:
        return f"luminosità {_num(v)}%"
    if c in _LOCK:
        return "chiude a chiave" if _on(v) else "apre la serratura"
    if c in _SPEED:
        return f"velocità {_num(v)}%"
    if c in _MUTE:
        return "silenzia" if _on(v) else "riattiva l'audio"
    if c in _HC:
        return {"0": "spegne il clima", "1": "riscalda", "2": "raffredda", "3": "clima automatico"}.get(_num(v), f"{char} → {v}")
    return f"{char} → {v}"


def event_text(e, acc_name):
    """Frase dell'evento che fa scattare un'automazione."""
    c = (e.get("characteristic") or "").strip().lower()
    dev = acc_name(e.get("accessory")) if e.get("accessory") else ""
    v = e.get("value")
    if c in _SWITCH:
        try:
            s = f"{_PRESS.get(int(float(v)), 'pressione')} su {dev}"
            return s[:1].upper() + s[1:]
        except (TypeError, ValueError):
            return f"Pressione su {dev}"
    if c in _POWER or c in _ACTIVE:
        return f"{dev} si accende" if _on(v) else f"{dev} si spegne"
    if c in _CONTACT:
        return f"{dev} si apre" if _on(v) else f"{dev} si chiude"
    if c in _MOTION or c in _OCCUP:
        return f"{dev} rileva qualcuno" if _on(v) else f"{dev} non rileva più nessuno"
    if c in _LEAK:
        return f"{dev} rileva acqua" if _on(v) else f"{dev} torna asciutto"
    txt = (e.get("text") or "").strip()
    if e.get("type") == "significant_time" and txt:
        return ("All'" if txt.startswith("alba") else "Al ") + txt
    if e.get("type") == "calendar" and txt:
        return txt[:1].upper() + txt[1:]
    if txt:
        return txt[:1].upper() + txt[1:]
    return f"{dev}: {e.get('characteristic')} = {v}" if dev else (e.get("type") or "evento")


def _days(rec):
    if not rec or rec in ("ogni giorno", "every day"):
        return ""
    parts = [x.strip() for x in str(rec).split(",")]
    if parts == ["Mon", "Tue", "Wed", "Thu", "Fri"]:
        return "dal lunedì al venerdì"
    if sorted(parts) == ["Sat", "Sun"]:
        return "sabato e domenica"
    return ", ".join(_DAYS.get(x, x) for x in parts)


def _summary(actions):
    """«spegne 16 dispositivi, accende Faretti TV»: per verbo, i nomi se sono pochi, altrimenti il numero."""
    by = {}
    for a in actions:
        by.setdefault(a["verb"], []).append(a["name"])
    out = []
    for verb, names in sorted(by.items(), key=lambda kv: -len(kv[1])):
        names = [n for n in dict.fromkeys(names) if n]
        if not names:
            out.append(verb)
        elif len(names) <= 3:
            out.append(f"{verb} " + (", ".join(names[:-1]) + " e " + names[-1] if len(names) > 1 else names[0]))
        else:
            out.append(f"{verb} {len(names)} dispositivi")
    return "; ".join(out)


def _by_room(actions):
    rooms = {}
    for a in actions:
        rooms.setdefault(a["room"], []).append(f"{a['verb']} {a['name']}".strip())
    return [{"room": r, "items": sorted(set(v))} for r, v in sorted(rooms.items())]


def casa_view(snap):
    """Struttura per la pagina: per casa, stanze con accessori, scene e automazioni in parole (quando → cosa fa)."""
    homes = []
    for h in snap.get("homes") or []:
        rooms = {r["id"]: r["name"] for r in h.get("rooms") or []}
        acc = {a["id"]: a for a in h.get("accessories") or []}
        scenes = {s["id"]: s for s in h.get("scenes") or []}
        bridges = {a["id"]: a["name"] for a in acc.values() if any(x.get("bridge") == a["id"] for x in acc.values())}

        def acc_name(i):
            return (acc.get(i) or {}).get("name") or "?"

        def act_list(raw):
            out = []
            for x in raw or []:
                a = acc.get(x.get("accessory")) or {}
                name = x.get("service") or a.get("name") or ""
                out.append({"verb": action_verb(x.get("characteristic"), x.get("target")), "name": name,
                            "room": rooms.get(a.get("room"), "Stanza predefinita") if a else "Altro"})
            return out

        by_room = {}
        for a in acc.values():
            serial = a.get("serial") or ""
            origin = ("Home Assistant" if "home assistant" in (a.get("manufacturer") or "").lower() or HA_ENTITY.match(serial)
                      else (f"bridge {bridges.get(a.get('bridge'), '')}".strip() if a.get("bridged") else "diretto"))
            state = []
            for s in a.get("services") or []:
                for c in s.get("characteristics") or []:
                    n, v = (c.get("name") or "").lower(), c.get("value")
                    if v is None:
                        continue
                    if n in _POWER:
                        state.append("acceso" if _on(v) else "spento")
                    elif n in ("temperatura attuale", "current temperature"):
                        state.append(f"{_num(v)} °C")
                    elif n in _CONTACT:
                        state.append("aperto" if _on(v) else "chiuso")
                    elif n in ("livello batteria", "battery level"):
                        state.append(f"batteria {_num(v)}%")
                    elif n in ("posizione attuale", "current position"):
                        state.append(f"aperto al {_num(v)}%")
                    elif n in ("umidità relativa attuale", "current relative humidity"):
                        state.append(f"umidità {_num(v)}%")
            by_room.setdefault(rooms.get(a.get("room"), "Stanza predefinita"), []).append(
                {**a, "origin": origin, "entity": serial if HA_ENTITY.match(serial) else "", "state": ", ".join(dict.fromkeys(state[:3]))})
        room_list = [{"name": n, "accessories": sorted(v, key=lambda x: x["name"].lower())} for n, v in sorted(by_room.items())]

        sc = []
        for s in sorted(scenes.values(), key=lambda x: x["name"].lower()):
            al = act_list(s.get("actions"))
            sc.append({**s, "summary": _summary(al) or "nessuna azione", "by_room": _by_room(al), "n": len(al)})

        groups = {"Pulsanti": [], "Orari e sole": [], "Sensori e dispositivi": [], "Altro": []}
        for t in h.get("automations") or []:
            evs = t.get("events") or []
            when = [event_text(e, acc_name) for e in evs]
            if t.get("kind") == "timer":
                when.append(f"Alle {_fmt_iso(t.get('fire_date'))[-5:]}" + (f", {t['recurrence']}" if t.get("recurrence") else ""))
            types = {(e.get("characteristic") or "").lower() for e in evs}
            if types & _SWITCH or (not evs and "pressione" in (t.get("name") or "").lower()):
                g = "Pulsanti"
            elif t.get("kind") == "timer" or any(e.get("type") in ("calendar", "significant_time") for e in evs):
                g = "Orari e sole"
            elif evs:
                g = "Sensori e dispositivi"
            else:
                g = "Altro"
            guessed = not evs and t.get("kind") != "timer"
            # azioni: quelle proprie dell'automazione (app ≥ 1.0.0 (4)) e quelle delle scene che esegue
            al = act_list(t.get("actions"))
            used = []
            for sid in t.get("scenes") or []:
                s = scenes.get(sid)
                if s:
                    used.append(s["name"])
                    al += act_list(s.get("actions"))
            what = _summary(al)
            if used:
                names = ", ".join("«" + re.sub(r"(?i)^scena\s+", "", u) + "»" for u in used)
                what = ("scena " if len(used) == 1 else "scene ") + names + (f": {what}" if what else "")
            groups[g].append({**t, "when": " e ".join(when) if when else f"«{t.get('name')}»", "guessed": guessed,
                              "days": _days(t.get("recurrence")) if t.get("kind") != "timer" else "",
                              "what": what, "by_room": _by_room(al), "n": len(al), "unread": not al,
                              "end": [event_text(e, acc_name) for e in t.get("end_events") or []]})
        auto = [{"name": g, "items": sorted(v, key=lambda x: (x["when"].lower(), x["name"].lower()))} for g, v in groups.items() if v]
        homes.append({"id": h.get("id"), "name": h.get("name"), "primary": h.get("primary"), "rooms": room_list, "scenes": sc,
                      "auto_groups": auto, "n_auto": len(h.get("automations") or []),
                      "n_unread": sum(1 for g in auto for x in g["items"] if x["unread"]),
                      "zones": [{"name": z["name"], "rooms": [rooms.get(r, "?") for r in z.get("rooms") or []]} for z in h.get("zones") or []],
                      "n_acc": len(acc), "n_ha": sum(1 for r in room_list for a in r["accessories"] if a["origin"] == "Home Assistant")})
    return homes


def _fmt_iso(v):
    try:
        return time.strftime("%d/%m/%Y %H:%M", time.localtime(float(v)))
    except (TypeError, ValueError):
        return str(v or "")


def casa_diff(old, new):
    """Differenze di configurazione fra due fotografie: accessori, scene e automazioni aggiunti, tolti o cambiati."""
    out = []
    if not old or not new:
        return out
    oh = {h.get("id"): h for h in old.get("homes") or []}
    for h in new.get("homes") or []:
        o = oh.get(h.get("id")) or {}
        orooms = {r["id"]: r["name"] for r in o.get("rooms") or []}
        nrooms = {r["id"]: r["name"] for r in h.get("rooms") or []}
        for key, label in (("accessories", "Accessorio"), ("scenes", "Scena"), ("automations", "Automazione"), ("rooms", "Stanza")):
            a = {x["id"]: x for x in o.get(key) or []}
            b = {x["id"]: x for x in h.get(key) or []}
            for i in b.keys() - a.keys():
                out.append({"home": h.get("name"), "what": label, "name": b[i].get("name"), "change": "aggiunto"})
            for i in a.keys() - b.keys():
                out.append({"home": h.get("name"), "what": label, "name": a[i].get("name"), "change": "tolto"})
            for i in a.keys() & b.keys():
                x, y = _strip_live(a[i]), _strip_live(b[i])
                if x != y:
                    det = []
                    if x.get("name") != y.get("name"):
                        det.append(f"nome «{x.get('name')}» → «{y.get('name')}»")
                    if key == "accessories" and x.get("room") != y.get("room"):
                        det.append(f"stanza {orooms.get(x.get('room'), '?')} → {nrooms.get(y.get('room'), '?')}")
                    if key == "automations" and x.get("enabled") != y.get("enabled"):
                        det.append("attivata" if y.get("enabled") else "disattivata")
                    out.append({"home": h.get("name"), "what": label, "name": b[i].get("name"), "change": "cambiato", "detail": "; ".join(det) or "dettagli"})
    return out


# ---------------------------------------------------------------------------------------------------- inventari e confronti
def inv_path(profile, kind):
    return os.path.join(INV_DIR, re.sub(r"[^a-z0-9_.-]", "", profile.lower()), kind + ".json.gz")


def inv_save(profile, kind, body, dev):
    items = body.get("items")
    if not isinstance(items, list):
        raise ValueError("items mancante")
    p = inv_path(profile, kind)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with gzip.open(p + ".tmp", "wt", encoding="utf-8") as f:
        json.dump({"taken": body.get("taken") or time.time(), "received": time.time(), "complete": bool(body.get("complete", True)),
                   "device": dev["name"] or dev["id"], "items": items}, f, ensure_ascii=False)
    os.chmod(p + ".tmp", 0o600)
    os.replace(p + ".tmp", p)
    _CMP.pop((profile, kind), None)
    return len(items)


def inv_load(profile, kind):
    try:
        with gzip.open(inv_path(profile, kind), "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _ref(prefix, path):
    return prefix + "_" + hashlib.sha1(path.encode()).hexdigest()[:16]


def _rows(kind, person_label, extra_where="", args=()):
    con = A.SI.connect()
    try:
        con.row_factory = __import__("sqlite3").Row
        return [dict(r) for r in con.execute(f"select path, title, account, date, date_end, size, extra from items where kind=? and person=? {extra_where}",
                                              (kind, person_label) + tuple(args))]
    finally:
        con.close()


def _x(r):
    try:
        return json.loads(r.get("extra") or "{}")
    except ValueError:
        return {}


def _stem(name):
    # NFC: PhotoKit dà i nomi in NFD («Cinecittà» con l'accento staccato), il NAS li ha in NFC (3.66.0).
    n = os.path.splitext(os.path.basename(unicodedata.normalize("NFC", name or "")))[0].upper()
    n = re.sub(r"__.*$", "", n)          # vecchi nomi «IMG_3903__original__…»
    n = re.sub(r"_HEVC$", "", n)         # video della Live Photo scaricato da iclouddr
    return n


def _last9(t):
    d = re.sub(r"\D", "", t or "")
    return d[-9:] if len(d) >= 6 else ""


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").casefold()).strip()


_CMP = {}
_YM = re.compile(r"(?:^|/)(\d{4})/(\d{2})/[^/]+$")   # «2023/08/IMG_1929.HEIC»: anno e mese di scatto secondo iclouddr


def compare(profile, kind):
    """Confronto fra l'ultimo inventario del telefono e la copia del NAS della persona del profilo."""
    inv = inv_load(profile, kind)
    name = own_person(profile)
    if not inv or not name:
        return None
    label = label_of(name)
    items = inv["items"]
    res = {"kind": kind, "taken": inv.get("taken"), "device": inv.get("device"), "complete": inv.get("complete", True),
           "device_count": len(items), "nas_count": 0, "missing_on_nas": [], "missing_on_device": [], "note": "", "counts": {}}
    refs = {}
    if kind == "photos":
        shared = set()
        try:
            shared = set(A.shared_albums())
        except Exception:   # noqa: BLE001
            pass
        nas = _rows("photo", label)
        if shared:   # librerie condivise (es. Famiglia): stanno sotto chi le scarica, ma sono anche sul telefono degli altri
            con = A.SI.connect()
            try:
                q = ",".join("?" * len(shared))
                nas += [{"path": r[0], "title": r[1], "account": r[2], "date": r[3], "extra": r[4]} for r in
                        con.execute(f"select path, title, account, date, extra from items where kind='photo' and account in ({q}) and person != ?", (*shared, label))]
            finally:
                con.close()
        res["nas_count"] = len(nas)
        # 3.66.0: la data del file sul NAS (mtime) non è affidabile, spesso è quella del download (fino alla 3.65 davano 1812
        # «mancano» e 6585 «Live Photo senza video» falsi su 88372 foto di Simone). Conta la cartella AAAA/MM in cui iclouddr
        # mette ogni foto secondo la data di scatto; l'mtime resta come seconda prova e per le cartelle senza AAAA/MM.
        by = {}
        for r in nas:
            m = _YM.search(_x(r).get("rel") or "")
            r["_ym"] = m.group(1) + m.group(2) if m else None
            r["_dir"] = os.path.dirname(r["path"])
            by.setdefault(_stem(r["title"]), []).append(r)
        ym = lambda t: time.strftime("%Y%m", time.localtime(t or 0))
        used = set()
        live_novideo = []
        for it in items:
            cands = by.get(_stem(it.get("name")), [])
            cr = it.get("created") or 0
            months = {ym(cr), ym(cr - 36 * 3600), ym(cr + 36 * 3600)}
            hit = [r for r in cands if r["_ym"] in months or (r.get("date") and abs((r["date"] or 0) - cr) < 36 * 3600)] or \
                  [r for r in cands if not r["_ym"] and r.get("date") and ym(r["date"]) == ym(cr)]
            if hit:
                dirs = {r["_dir"] for r in hit}   # il video della Live Photo sta accanto alla foto, anche con un mtime diverso
                hit += [r for r in cands if r["_dir"] in dirs and r not in hit]
                used.update(r["path"] for r in hit)
                # Solo se il telefono ha davvero il video: alcune «live» hanno solo la foto (resources = ["photo"]).
                paired = any(x in (it.get("resources") or []) for x in ("pairedVideo", "fullSizePairedVideo"))
                if "live" in (it.get("subtypes") or []) and paired and \
                        not any(os.path.splitext(r["title"])[1].lower() in (".mov", ".mp4") for r in hit):
                    live_novideo.append({"id": it.get("id"), "title": it.get("name") or "?", "date": cr,
                                         "detail": " · ".join(filter(None, [hit[0].get("account"), (hit[0]["_ym"] or "")[:4] + "/" + (hit[0]["_ym"] or "")[4:] if hit[0]["_ym"] else ""]))})
            else:
                res["missing_on_nas"].append({"id": it.get("id"), "title": it.get("name") or "?", "date": cr,
                                              "detail": ", ".join(x for x in (it.get("type"), "nascosta" if it.get("hidden") else "",
                                                                              "modificata" if it.get("edited") else "") if x)})
        personal = [r for r in nas if r.get("account") in ("Personale",) and r["path"] not in used]
        res["missing_on_device"] = [{"ref": _ref("p", r["path"]), "title": r["title"], "date": r.get("date"), "detail": r.get("account"), "restorable": False}
                                    for r in sorted(personal, key=lambda r: -(r.get("date") or 0))]
        # 3.66.0: anche l'elenco (l'app lo apre toccando l'etichetta, come «mancano sul NAS»).
        res["live_without_video"] = sorted(live_novideo, key=lambda x: -(x["date"] or 0))
        res["counts"] = {"live_without_video": len(live_novideo)}
        res["note"] = ("Confronto per nome originale e mese di scatto (la cartella AAAA/MM del NAS, o la data del file ±36 ore). «Mancano sul telefono» = foto della libreria "
                       "personale copiate sul NAS ma non più sul telefono: restano sul NAS, non si ripristinano da qui.")
    elif kind == "contacts":
        nas = _rows("contact", label)
        res["nas_count"] = len(nas)
        dn, de, dp = set(), set(), set()
        for it in items:
            dn.add(_norm(it.get("name") or it.get("org")))
            de.update(e.lower() for e in it.get("emails") or [])
            dp.update(filter(None, (_last9(t) for t in it.get("phones") or [])))
        nn, ne, np_ = set(), set(), set()
        for r in nas:
            x = _x(r); nn.add(_norm(r["title"])); ne.update(x.get("emails") or []); np_.update(filter(None, (_last9(t) for t in x.get("tels") or [])))
            if _norm(r["title"]) in dn or set(x.get("emails") or []) & de or {_last9(t) for t in x.get("tels") or []} & dp - {""}:
                continue
            ref = _ref("c", r["path"]); refs[ref] = r
            res["missing_on_device"].append({"ref": ref, "title": r["title"], "detail": " · ".join(filter(None, [r.get("account"), (x.get("emails") or [""])[0], (x.get("tels") or [""])[0]])),
                                             "date": None, "restorable": bool(x.get("local"))})
        for it in items:
            if _norm(it.get("name") or it.get("org")) in nn or {e.lower() for e in it.get("emails") or []} & ne or \
                    {_last9(t) for t in it.get("phones") or []} & np_ - {""}:
                continue
            res["missing_on_nas"].append({"id": it.get("id"), "title": it.get("name") or it.get("org") or "?", "date": None,
                                          "detail": " · ".join(filter(None, [it.get("container"), (it.get("emails") or [""])[0], (it.get("phones") or [""])[0]]))})
        res["note"] = "Stessa persona se coincide il nome, un indirizzo email o le ultime 9 cifre di un numero di telefono. Gli account Exchange non si confrontano."
    elif kind == "events":
        # Il telefono manda le singole occorrenze (EventKit ripete un evento ricorrente per ogni data) e tutti i calendari che vede;
        # il NAS ha ogni evento una volta sola e solo gli account che iclouddr copia. Si confronta quindi per evento (UID) e solo
        # sugli account e sui calendari che esistono da entrambe le parti; il resto è riassunto in `skipped`.
        t = inv.get("taken") or time.time()
        lo, hi = t - 2 * 365 * 86400, t + 365 * 86400
        allrows = _rows("event", label)
        nas_accounts = {_norm(r.get("account")) for r in allrows}
        nas_cals = {_norm(_x(r).get("calendar")) for r in allrows}
        skipped = {}
        dev = {}
        for it in items:
            st, src, cal = it.get("source_type"), it.get("source") or "", it.get("calendar") or ""
            why = ("compleanni" if st == "birthdays" else "calendari a cui sei iscritto" if st == "subscribed"
                   else "account non copiato sul NAS" if _norm(src) not in nas_accounts
                   else "calendario che il NAS non ha" if _norm(cal) not in nas_cals else "")
            if why:
                skipped.setdefault(f"{why}: {cal} ({src})", set()).add((it.get("uid") or "").strip() or it.get("id"))
                continue
            k = (it.get("uid") or "").strip() or it.get("id")
            if k not in dev or (it.get("start") or 0) < (dev[k].get("start") or 0):
                dev[k] = it          # una voce per evento: la prima occorrenza
        uid_of = lambda r: r["path"].split("#")[1] if "#" in r["path"] else r["path"]
        nuid = {uid_of(r) for r in allrows}
        ntitle = {(_norm(r["title"]), int((r.get("date") or 0) // 60)) for r in allrows}
        win = [r for r in allrows if r.get("date") and lo <= r["date"] <= hi]
        win_uids = {}
        for r in win:
            win_uids.setdefault(uid_of(r), r)
        res["device_count"] = len(dev)
        res["nas_count"] = len(win_uids)
        dtitle = {(_norm(it.get("title")), int((it.get("start") or 0) // 60)) for it in dev.values()}
        for uid, r in win_uids.items():
            if uid in dev or (_norm(r["title"]), int((r.get("date") or 0) // 60)) in dtitle:
                continue
            x = _x(r); ref = _ref("e", r["path"]); refs[ref] = r
            res["missing_on_device"].append({"ref": ref, "title": r["title"] or "(senza titolo)", "date": r.get("date"),
                                             "detail": " · ".join(filter(None, [x.get("calendar"), r.get("account")])), "restorable": True})
        for k, it in dev.items():
            if k in nuid or (_norm(it.get("title")), int((it.get("start") or 0) // 60)) in ntitle:
                continue
            res["missing_on_nas"].append({"id": it.get("id"), "title": it.get("title") or "?", "date": it.get("start"),
                                          "detail": " · ".join(filter(None, [it.get("calendar"), it.get("source")]))})
        res["missing_on_device"].sort(key=lambda x: -(x["date"] or 0))
        res["missing_on_nas"].sort(key=lambda x: -(x["date"] or 0))
        res["skipped"] = [{"what": k, "count": len(v)} for k, v in sorted(skipped.items(), key=lambda kv: -len(kv[1]))]
        res["counts"]["occurrences"] = len(items)
        res["note"] = ("Un evento ricorrente conta una volta sola. Finestra da 2 anni fa a 1 anno avanti; stesso evento se coincide l'UID, "
                       "o titolo e ora d'inizio. Non si confrontano compleanni, calendari a cui sei iscritto e account o calendari che "
                       "iclouddr non copia (elenco in «Non confrontati»).")
    elif kind == "reminders":
        nas = _rows("reminder", label)
        res["nas_count"] = len(nas)
        dk = {(_norm(it.get("list")), _norm(it.get("title"))) for it in items}
        dt = {_norm(it.get("title")) for it in items}
        nk = set()
        for r in nas:
            x = _x(r); k = (_norm(x.get("list")), _norm(r["title"])); nk.add(k)
            if k in dk or _norm(r["title"]) in dt:
                continue
            ref = _ref("r", r["path"]); refs[ref] = r
            res["missing_on_device"].append({"ref": ref, "title": r["title"] or "(senza titolo)", "date": r.get("date"),
                                             "detail": " · ".join(filter(None, [x.get("list"), "completato" if x.get("completed") else ""])), "restorable": True})
        ntitles = {k[1] for k in nk}
        for it in items:
            if (_norm(it.get("list")), _norm(it.get("title"))) in nk or _norm(it.get("title")) in ntitles:
                continue
            res["missing_on_nas"].append({"id": it.get("id"), "title": it.get("title") or "?", "date": it.get("due"), "detail": it.get("list") or ""})
        res["note"] = "Stesso promemoria se coincidono lista e titolo (o solo il titolo, se la lista ha cambiato nome)."
    for k in ("live_without_video",):
        if len(res.get(k) or []) > 500:
            res[k] = res[k][:500]; res["truncated"] = True
    for k in ("missing_on_nas", "missing_on_device"):
        res["counts"][k] = len(res[k])
        if len(res[k]) > 500:
            res[k] = res[k][:500]; res["truncated"] = True
    _CMP[(profile, kind)] = (time.time(), res, refs)
    return res


def _restore_row(profile, kind, ref):
    hit = _CMP.get((profile, kind))
    if not hit or ref not in hit[2]:
        compare(profile, kind)
        hit = _CMP.get((profile, kind))
    return (hit[2] if hit else {}).get(ref)


def restore_data(profile, what, ref):
    kind = {"contact": "contacts", "event": "events", "reminder": "reminders"}.get(what)
    if not kind:
        return None
    r = _restore_row(profile, kind, ref)
    if not r:
        return None
    x = _x(r)
    if what == "contact":
        try:
            return {"vcard": open(x["local"], encoding="utf-8", errors="replace").read(), "account": r.get("account")}
        except (OSError, KeyError):
            return None
    if what == "event":
        return {"title": r["title"], "start": r.get("date"), "end": r.get("date_end"), "all_day": bool(x.get("allday")), "tz": x.get("tz"),
                "location": x.get("location") or "", "notes": x.get("desc") or "", "url": x.get("url") or "", "calendar": x.get("calendar") or "",
                "rrule": x.get("rrule") or ""}
    return {"title": r["title"], "notes": x.get("desc") or "", "list": x.get("list") or "", "due": r.get("date"), "priority": x.get("priority"),
            "flagged": bool(x.get("flagged")), "completed": bool(x.get("completed"))}


# ---------------------------------------------------------------------------------------------------- API (app Flask separata)
api = Flask("bridge")
api.config["MAX_CONTENT_LENGTH"] = MAX_BODY


def err(code, text, status):
    return jsonify(error=text, code=code), status


def body():
    raw = request.get_data(cache=False)
    if request.headers.get("X-Body-Encoding", "").lower() == "deflate-raw":
        d = zlib.decompressobj(-15)
        raw = d.decompress(raw, MAX_BODY)
        if d.unconsumed_tail:
            abort(413)
    elif request.headers.get("Content-Encoding", "").lower() == "gzip":
        raw = gzip.decompress(raw)
    try:
        return json.loads(raw or b"{}")
    except ValueError:
        abort(400)


@api.errorhandler(400)
def _e400(_e): return err("bad_request", "Richiesta non valida", 400)
@api.errorhandler(403)
def _e403(_e): return err("forbidden", "Non permesso per questo profilo", 403)
@api.errorhandler(404)
def _e404(_e): return err("not_found", "Non trovato", 404)
@api.errorhandler(413)
def _e413(_e): return err("too_large", "Troppi dati in una richiesta", 413)


@api.before_request
def _auth():
    request.dev = None
    if request.endpoint in ("enroll", "ping"):
        return None
    dev = _device()
    if not dev:
        return err("unauthorized", "Questo iPhone non è più collegato: collegalo di nuovo da iCloud Control", 401)
    request.dev = dev
    return None


@api.get("/v1/ping")
def ping():
    return jsonify(ok=True, time=time.time())


@api.post("/v1/enroll")
def enroll():
    ip = A._ip()   # 3.53.0: CF-Connecting-IP solo dai proxy di casa
    now = time.time()
    f = _fails[ip] = [t for t in _fails.get(ip, []) if now - t < 600]
    if len(f) >= 10:
        return err("busy", "Troppi tentativi: riprova fra qualche minuto", 429)
    r = _enroll(body())
    if not r:
        f.append(now); time.sleep(1)
        return err("bad_code", "Codice sbagliato o scaduto: generane uno nuovo in iCloud Control", 401)
    did, token, profile = r
    audit("enroll", True, "", {"id": did, "profile": profile})
    try:
        name = (_db()["devices"].get(did) or {}).get("name") or did
        A._security_alert(f"📱 iCloud Control: nuovo iPhone collegato al profilo {profile} ({name}).")
    except Exception:   # noqa: BLE001
        pass
    return jsonify(token=token, device_id=did, profile=profile, admin=is_admin(profile))


@api.get("/v1/me")
def me_():
    dev = request.dev
    ps = persons_for(dev["profile"])
    own = own_person(dev["profile"])
    return jsonify(profile=dev["profile"], admin=is_admin(dev["profile"]), device_id=dev["id"], person=own,
                   persons=[{"name": n, "label": u.get("label", n)} for n, u in ps.items()],
                   accounts=nas_accounts(own) if own else {})


def nas_accounts(name):
    """Account che iclouddr copia per la persona, per tipo (es. {"events": ["iCloud"], "contacts": ["iCloud", "Gmail"]}):
    l'app manda solo questi, così calendari e contatti di lavoro non arrivano al NAS."""
    out = {}
    try:
        con = A.SI.connect()
        try:
            for kind, key in (("event", "events"), ("contact", "contacts"), ("reminder", "reminders")):
                out[key] = sorted({r[0] for r in con.execute("select distinct account from items where kind=? and person=?", (kind, label_of(name))) if r[0]})
        finally:
            con.close()
    except Exception:   # noqa: BLE001
        pass
    return out


@api.get("/v1/status")
def status():
    ps = persons_for(request.dev["profile"])
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(lambda nu: _in_ctx(person_status, *nu), ps.items()))
    ck = clock_check()
    # 3.63.0: problema più grave di ogni persona (gli avvisi della campanella), per il pallino sul nome come nella GUI
    try:
        labels = {u.get("label", n) for n, u in ps.items()}
        pr = A.person_problems([a for a in A.collect_alerts() if a.get("person") in labels], A.AV.load(A.ALERTS_ACK))
    except Exception:   # noqa: BLE001 — gli avvisi non devono rompere lo stato
        pr = {}
    out = [{**o, "problem": ({"level": pr[o["label"]]["level"], "text": pr[o["label"]]["text"], "all": pr[o["label"]]["all"].split("\n"),
                              "count": pr[o["label"]]["n"]} if o.get("label") in pr else None)} for o in out]
    return jsonify(time=time.time(), clock={k: ck.get(k) for k in ("offset_ms", "server", "checked", "ok")}, persons=out)


def _in_ctx(fn, *a):
    with api.test_request_context():
        return fn(*a)


def _person_or_403(name):
    ps = persons_for(request.dev["profile"])
    if name not in ps:
        abort(403)
    return ps[name]


@api.post("/v1/persons/<name>/auth")
def p_auth(name):
    u = _person_or_403(name)
    ok, msg, st = act_auth(name, u)
    audit("auth", ok, name, request.dev)
    return jsonify(ok=ok, message=msg, state=st)


@api.post("/v1/persons/<name>/parcel")
def p_parcel(name):
    """3.59.0: chiave API di Parcel della persona ({"key": "…"} per salvarla, {"remove": true} per rimuoverla). La chiave non va
    nel registro e non si rilegge: la risposta dice solo se c'è e lo stato dell'ultima lettura."""
    u = _person_or_403(name)
    who = u.get("label", name); b = body()
    try:
        if b.get("remove"):
            A.SH.remove_parcel_key(who)
        else:
            A.SH.save_parcel_key(str(b.get("key") or ""), who)
    except RuntimeError as e:
        audit("parcel", False, name, request.dev)
        return jsonify(ok=False, message=A._(str(e)), parcel=_parcel_out(who))
    _ST.pop(name, None)
    audit("parcel", True, name, request.dev)
    return jsonify(ok=True, message=A._("Chiave di Parcel di {a0} rimossa", a0=who) if b.get("remove") else
                   A._("Chiave di Parcel di {a0} salvata: le consegne arrivano al prossimo giro", a0=who), parcel=_parcel_out(who))


def _parcel_out(who):
    p = A.parcel_view(who)
    return {"on": bool(p["on"]), "level": p["lv"], "text": p["lv_txt"]}


@api.post("/v1/persons/<name>/password")
def p_password(name):
    """3.35.5: nuova password dell'Apple ID ({"password": "…"}); poi si continua con /code. La password non va nel registro."""
    u = _person_or_403(name)
    if A.utype(u) != "iclouddrive" or not u.get("apple_id"):
        return jsonify(ok=False, state="error", message="Manca l'Apple ID in config.json")
    st, msg = A.d_set_password(u["container"], u["apple_id"], str(body().get("password") or ""))
    _ST.pop(name, None)
    if st == "code":
        try:
            A.telegram(u.get("chat_id") or A.cfg().get("default_chat_id"), f"🔐 {name}: password Apple aggiornata dall'app iPhone. Apple invia il codice a 6 cifre; rispondi con: #{name} 123456")
        except Exception:   # noqa: BLE001
            pass
    audit("password", st in ("code", "valid"), name, request.dev)
    return jsonify(ok=st in ("code", "valid", "running"), state=st, message=msg)


@api.post("/v1/persons/<name>/code")
def p_code(name):
    u = _person_or_403(name)
    r = act_code(name, u, body().get("code"))
    audit("code", r["ok"], name, request.dev)
    return jsonify(r)


@api.post("/v1/persons/<name>/drive-pausa")
def p_drive_pause(name):
    """3.63.0: {"key": "icloud" | id dell'account, "on": true|false} mette in pausa o riprende un drive della persona."""
    u = _person_or_403(name); b = body()
    info = A.inspect(u.get("container", ""))
    if not info:
        return jsonify(ok=False, message=A._("Container {a0} non trovato", a0=u.get("container", "—"))), 404
    ok, msg = A.drive_pause_apply(name, u, info, str(b.get("key") or ""), bool(b.get("on")))
    _ST.pop(name, None)
    audit("drive-pausa", ok, name, request.dev)
    return jsonify(ok=ok, message=msg), (200 if ok else 400)


@api.post("/v1/persons/<name>/sync")
def p_sync(name):
    u = _person_or_403(name)
    ok, msg = act_sync(name, u, bool(body().get("restart")))
    audit("sync", ok, name, request.dev)
    return jsonify(ok=ok, message=msg)


@api.post("/v1/push")
def p_push():
    b = body()
    tok = re.sub(r"[^0-9a-fA-F]", "", str(b.get("token", "")))
    if len(tok) < 32:
        abort(400)
    with _lock:
        d = _db(); x = d["devices"].get(request.dev["id"])
        if x:
            x["push"] = tok.lower(); x["push_env"] = "sandbox" if b.get("environment") == "sandbox" else "production"
            _save(DEV_FILE, d)
    audit("push", True, "", request.dev)
    return jsonify(ok=True)


@api.post("/v1/casa/snapshot")
def p_casa():
    try:
        sid, changed = casa_save(body(), request.dev)
    except ValueError:
        abort(400)
    audit("casa", True, sid, request.dev)
    return jsonify(ok=True, id=sid, changed=changed)


@api.post("/v1/inventory/<kind>")
def p_inv(kind):
    if kind not in KINDS:
        abort(404)
    if not own_person(request.dev["profile"]):
        return err("forbidden", "Questo profilo non ha un container iCloud: niente confronto", 403)
    try:
        n = inv_save(request.dev["profile"], kind, body(), request.dev)
    except ValueError:
        abort(400)
    audit("inventory", True, kind, request.dev)
    return jsonify(ok=True, received=n)


@api.get("/v1/compare/<kind>")
def p_cmp(kind):
    if kind not in KINDS:
        abort(404)
    r = compare(request.dev["profile"], kind)
    if r is None:
        return err("not_found", "Nessun inventario ancora: prima il telefono deve mandarlo", 404)
    return jsonify(r)


@api.get("/v1/restore/<what>")
def p_restore(what):
    r = restore_data(request.dev["profile"], what, request.args.get("ref", ""))
    if r is None:
        abort(404)
    return jsonify(r)


@api.post("/v1/restore/done")
def p_restore_done():
    b = body()
    audit("restore", True, f"{b.get('kind')}: {len(b.get('ok') or [])} ok, {len(b.get('failed') or [])} non riusciti", request.dev)
    return jsonify(ok=True)


@api.delete("/v1/device")
def p_revoke():
    revoke(request.dev["id"])
    audit("revoke", True, "", request.dev)
    return jsonify(ok=True)


# ---------------------------------------------------------------------------------------------------- Confronto con iCloud
# 3.43.0: la scheda «Confronto» di iCloud Control (allinea.py, 3.42.0) anche nell'app iPhone. Stesso motore (A.AL_ENGINE) e
# stesse regole della pagina web: un profilo vede e muove solo la propria persona, un amministratore tutte. Le persone sono
# le etichette di config.json (es. «Simone»), come nella pagina. Il ripristino scrive solo su Unraid, mai nel cloud.
_AL_KEYS = ("solo_cloud", "solo_nas", "entrambi", "diversi", "pronti")


def _al_labels():
    return [u.get("label", n) for n, u in persons_for(request.dev["profile"]).items()]


def _al_person(p):
    if p and p not in _al_labels():
        abort(403)
    return p or None


def _al_scope(sc):
    if sc and sc not in A.AL.SCOPES:
        abort(400)
    return sc or None


def _al_own_or_403():
    """«Tutto» per chi non è amministratore = la propria persona."""
    own = own_person(request.dev["profile"])
    if not own:
        abort(403)
    return label_of(own)


def _al_ids(v):
    try:
        return {int(i) for i in v}
    except (TypeError, ValueError):
        abort(400)


@api.get("/v1/allinea/confronto")
def al_confronto():
    v = A.al_compare(fresh=request.args.get("fresh") == "1")
    ok = set(_al_labels())
    out = [p for p in v["persone"] if p["persona"] in ok]
    tot = {k: sum(p["totale"][k] for p in out) for k in _AL_KEYS}
    return jsonify(persone=out, totale=tot, quando=v["quando"], impostazioni=A.AL_ENGINE.settings(),
                   admin=is_admin(request.dev["profile"]))


@api.get("/v1/allinea/elementi")
def al_elementi():
    a = request.args
    p = _al_person(a.get("persona", ""))
    sc = _al_scope(a.get("ambito", ""))
    w = a.get("quali") if a.get("quali") in ("solo_nas", "solo_cloud", "diversi", "pronti") else "solo_nas"
    try:
        da = max(0, int(a.get("da", 0) or 0))
    except ValueError:
        abort(400)
    if p and sc:
        r = A.AL_ENGINE.items(p, sc, w, a.get("sotto") or None, da, 200)
        for x in r["elementi"]:
            x.update(persona=p, ambito=sc, label=A.AL.SCOPES[sc][0])
        return jsonify({**r, "per_persona": {p: r["totale"]} if r["totale"] else {}})
    # 3.64.0: senza persona o ambito, tutte le persone visibili e tutti gli ambiti, dal confronto già fatto (Totali e badge
    # toccabili nell'app). Chi non è amministratore vede solo la propria persona, come nel resto del Confronto.
    persons = [p] if p else _al_labels()
    return jsonify(A.AL_ENGINE.items_all(A.al_compare(), persons, w, sc, da, 200))


# 3.55.0: anteprima di un elemento per Quick Look nell'app (Simone, 14/12/2026: «manca un visualizzatore anteprima veloce per
# capire ad esempio di che foto si tratta»). Solo file che il Confronto mostra alla persona (solo su Unraid o diversi) o che
# stanno nel suo cestino; la posta arriva come testo semplice. Ogni anteprima va nel registro del bridge.
AL_PREVIEW_MAX = 200 * 1024 * 1024


@api.get("/v1/allinea/file")
def al_file():
    a = request.args
    if a.get("cestino"):
        try:
            tid = int(a["cestino"])
        except ValueError:
            abort(400)
        row, local = A.AL_ENGINE.preview_trash(tid)
        if not row or row["person"] not in set(_al_labels()):
            abort(404)
        scope, name = row["scope"], row.get("title") or os.path.basename(row["orig"] or "")
    else:
        p = _al_person(a.get("persona", "")) or abort(400)
        scope = _al_scope(a.get("ambito", "")) or abort(400)
        path = a.get("path") or abort(400)
        local = A.AL_ENGINE.preview_path(p, scope, path)
        name = os.path.basename(path)
    if not local:
        return err("not_found", "File non trovato su Unraid (spostato o cancellato): rifai il confronto", 404)
    audit("allinea-anteprima", True, f"{scope}: {name[:80]}", request.dev)
    if scope == "posta":
        try:
            text = A.AL.mail_preview(local)
        except Exception as e:
            return err("bad_request", f"Messaggio non leggibile: {type(e).__name__}", 422)
        r = Response(text, mimetype="text/plain; charset=utf-8")
        r.headers["Content-Disposition"] = "inline; filename=messaggio.txt"
        r.headers["Cache-Control"] = "no-store"
        return r
    if os.path.getsize(local) > AL_PREVIEW_MAX:
        return err("too_large", "File troppo grande per l'anteprima (oltre 200 MB)", 413)
    r = send_file(local, download_name=name or os.path.basename(local), as_attachment=False, conditional=False)
    r.headers["Cache-Control"] = "no-store"
    return r


@api.post("/v1/allinea/prova")
def al_prova():
    d = body()
    p = _al_person(d.get("persona")) or (None if is_admin(request.dev["profile"]) else _al_own_or_403())
    sc = _al_scope(d.get("ambito"))
    paths = d.get("elementi") if isinstance(d.get("elementi"), list) else None
    r = A.AL_ENGINE.dry_run(request.dev["profile"], p, sc, paths, d.get("sotto") or None,
                            anche_non_pronti=bool(d.get("anche_non_pronti")) and paths is not None)
    audit("allinea-prova", True, f"{p or 'tutti'} · {sc or 'tutto'}: {r['n']}", request.dev)
    return jsonify(r)


@api.post("/v1/allinea/esegui")
def al_esegui():
    d = body()
    try:
        r = A.AL_ENGINE.execute(str(d.get("id", "")), request.dev["profile"], forza=bool(d.get("forza")))
    except (ValueError, FileNotFoundError) as e:
        msg = str(e) if isinstance(e, ValueError) else "Prova a secco non trovata: rifalla"
        return err("bad_request", msg, 400)
    audit("allinea", r.get("ok", False), f"{r.get('spostati', 0)} spostati" if r.get("ok") else "bloccato dalla soglia", request.dev)
    A.al_compare_after()   # 3.54.4: al più 10 s, poi in background
    return jsonify(r)


@api.get("/v1/allinea/cestino")
def al_cestino():
    p = _al_person(request.args.get("persona"))
    ok = set(_al_labels())
    rows = [r for r in A.AL_ENGINE.trash_list(p, _al_scope(request.args.get("ambito"))) if r["person"] in ok]
    for r in rows:
        r.pop("extra", None); r.pop("tpath", None)   # percorsi interni del cestino: all'app non servono
    return jsonify(elementi=rows[:2000], totale=len(rows), giorni=A.AL_ENGINE.settings()["retention_days"])


@api.post("/v1/allinea/ripristina")
def al_ripristina():
    d = body()
    p, sc = _al_person(d.get("persona")), _al_scope(d.get("ambito"))
    ok, ids = set(_al_labels()), d.get("ids")
    if ids is not None:
        want = _al_ids(ids)
        ids = [r["id"] for r in A.AL_ENGINE.trash_list() if r["id"] in want and r["person"] in ok]
    elif not p and not is_admin(request.dev["profile"]):
        p = _al_own_or_403()
    r = A.AL_ENGINE.restore(request.dev["profile"], ids, p, sc)
    audit("allinea-ripristina", not r.get("errori"), f"{r.get('ripristinati', 0)} ripristinati", request.dev)
    A.al_compare_after()   # 3.54.4: al più 10 s, poi in background
    return jsonify(r)


@api.post("/v1/allinea/elimina")
def al_elimina():
    d = body()
    ok, want = set(_al_labels()), _al_ids(d.get("ids") or [])
    ids = [r["id"] for r in A.AL_ENGINE.trash_list() if r["id"] in want and r["person"] in ok]
    r = A.AL_ENGINE.purge(request.dev["profile"], ids)
    audit("allinea-elimina", True, f"{r.get('eliminati', 0)} eliminati", request.dev)
    return jsonify(r)


@api.get("/v1/allinea/registro")
def al_registro():
    rows = A.AL_ENGINE.jobs(100)
    prof = request.dev["profile"]
    if not is_admin(prof):   # chi non è amministratore vede i propri lavori e quelli sulla propria persona
        own = own_person(prof)
        lab = label_of(own) if own else None
        rows = [r for r in rows if r.get("who") == prof or (lab and r.get("person") == lab)]
    return jsonify(elementi=rows)


@api.route("/v1/allinea/impostazioni", methods=["GET", "POST"])
def al_impostazioni():
    if request.method == "POST":
        if not is_admin(request.dev["profile"]):
            abort(403)
        d, v = body(), A.al_settings()
        try:
            if "retention_days" in d:
                v["retention_days"] = A.AL.clamp_days(d["retention_days"])
            if "soglia_n" in d:
                v["soglia_n"] = max(1, min(100000, int(d["soglia_n"])))
            if "soglia_pct" in d:
                v["soglia_pct"] = max(0.1, min(100.0, float(d["soglia_pct"])))
            if "avvisi" in d:
                if d["avvisi"] not in A.AL.AVVISI:
                    abort(400)
                v["avvisi"] = d["avvisi"]
        except (TypeError, ValueError):
            abort(400)
        A.al_save_settings(v)
        audit("allinea-impostazioni", True, json.dumps(v, ensure_ascii=False), request.dev)
    return jsonify(ok=True, admin=is_admin(request.dev["profile"]), **A.AL_ENGINE.settings())


@api.route("/v1/sicurezza")
def sicurezza():
    """3.47.0: livello di sicurezza dell'impianto (vedi posture.py), lo stesso della pagina di amministrazione. Solo admin."""
    if not is_admin(request.dev["profile"]):
        abort(403)
    return jsonify(A.posture())


def _vg_admin():
    if not is_admin(request.dev["profile"]):
        abort(403)


def _vg_out(**kw):
    v = A.VG.view(); v.pop("names", None)
    v["text"] = A._(v.pop("text_fmt"), **v.pop("text_args"))
    v["synced"] = v.pop("ok")   # «ok» della risposta = richiesta riuscita; «synced» = ultimo allineamento riuscito
    return jsonify(ok=True, **{**v, **kw})


@api.get("/v1/viaggi")
def viaggi():
    """3.60.0: viaggi e paesi ammessi dal WAF di Cloudflare (vedi viaggi.py). Solo admin; il token non esce mai."""
    _vg_admin()
    return _vg_out()


@api.post("/v1/viaggi")
def viaggi_add():
    """{"start": "AAAA-MM-GG", "end": "AAAA-MM-GG", "countries": ["MY", "CN"], "note": "…"}"""
    _vg_admin(); b = body()
    try:
        t = A.VG.add_trip(b.get("start", ""), b.get("end", ""), b.get("countries") or [], b.get("note", ""))
    except ValueError as e:
        audit("viaggio", False, "", request.dev)
        return jsonify(ok=False, message=A._(str(e))), 400
    audit("viaggio", True, ",".join(t["countries"]), request.dev)
    return _vg_out(trip=t, message=A._("Viaggio salvato: {a0} si aprono dal {a1} al {a2}", a0=", ".join(t["countries"]),
                                       a1=A._vg_day(A.VG.window(t)[0]), a2=A._vg_day(A.VG.window(t)[1])))


@api.delete("/v1/viaggi/<tid>")
def viaggi_remove(tid):
    _vg_admin()
    if not A.VG.remove_trip(tid):
        abort(404)
    audit("viaggio_rimosso", True, tid, request.dev)
    return _vg_out(message=A._("Viaggio rimosso: Cloudflare si allinea fra pochi secondi"))


@api.post("/v1/viaggi/richiudi")
def viaggi_close():
    """3.61.0: {"on": true} = «Richiudi subito» (solo casa anche con un viaggio in corso), {"on": false} = riapri i viaggi."""
    _vg_admin(); on = bool(body().get("on", True))
    A.VG.set_paused(on)
    r = A.VG.sync(A._vg_notify, lambda x: print(x, flush=True))
    audit("viaggi_richiusi" if on else "viaggi_riaperti", bool(r.get("ok")), "", request.dev)
    msg = (A._("Regole richiuse: Cloudflare ammette solo {a0}", a0=", ".join(r.get("countries") or [])) if on
           else A._("Viaggi riaperti: Cloudflare ammette {a0}", a0=", ".join(r.get("countries") or []))) if r.get("ok") \
        else A._("Allineamento non riuscito: {a0}", a0=A._(r.get("error", "")))
    return _vg_out(message=msg)


@api.post("/v1/viaggi/allinea")
def viaggi_sync():
    _vg_admin()
    r = A.VG.sync(A._vg_notify, lambda x: print(x, flush=True))
    return _vg_out(message=A._("Cloudflare allineato: ammessi {a0}", a0=", ".join(r.get("countries") or [])) if r.get("ok")
                   else A._("Allineamento non riuscito: {a0}", a0=A._(r.get("error", ""))))


# ---------------------------------------------------------------------------------------------------- pagine della GUI
def init(app, g):
    """Monta l'API su /api/bridge (fuori dal login della GUI) e registra le pagine «Casa» e «Dispositivi»."""
    _G.update(g if isinstance(g, dict) else vars(g))
    app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/api/bridge": api})

    @app.route("/casa")
    def casa():
        idx = casa_index()
        sid = request.args.get("id") or (idx[-1]["id"] if idx else "")
        cur = next((x for x in idx if x["id"] == sid), None)
        snap = casa_load(sid) if cur else None
        pos = idx.index(cur) if cur else -1
        vs = request.args.get("vs") or (idx[pos - 1]["id"] if pos > 0 else "")
        diff = casa_diff(casa_load(vs), snap) if vs and snap else []
        return render_template("casa.html", idx=list(reversed(idx)), cur=cur, homes=casa_view(snap) if snap else [], diff=diff, vs=vs,
                               fmt=_fmt_iso)

    @app.route("/casa/<sid>.json")
    def casa_json(sid):
        snap = casa_load(sid)
        if not snap:
            abort(404)
        return Response(json.dumps(snap, ensure_ascii=False, indent=1), mimetype="application/json",
                        headers={"Content-Disposition": f"attachment; filename=apple-casa-{sid}.json"})

    @app.route("/devices", methods=["GET", "POST"])
    def devices_page():
        me = A.me()
        admin = bool(me and is_admin(me))
        qr = None
        if request.method == "POST":
            act = request.form.get("act")
            if act == "link" and me:
                qr = enroll_qr(me)
            elif act == "revoke":
                x = _db()["devices"].get(request.form.get("id", ""))
                if x and (admin or x["profile"] == me):
                    revoke(x["id"]); audit("revoke", True, x["id"], {"id": "gui", "profile": me})
                    flash(A._("Dispositivo scollegato: il suo token non vale più"))
                return redirect(url_for("devices_page"))
            elif act == "apns" and admin:
                f = request.files.get("p8")
                data = f.read() if f and f.filename else None
                if data and b"PRIVATE KEY" not in data:
                    flash(A._("Il file non sembra una chiave .p8 di Apple")); return redirect(url_for("devices_page"))
                save_apns(request.form.get("key_id", ""), request.form.get("team_id", ""), data)
                flash(A._("Impostazioni delle notifiche salvate")); return redirect(url_for("devices_page"))
            elif act == "test" and me:
                n = push({me}, "iCloud Control", A._("Notifica di prova dalla pagina Dispositivi"), "info")
                flash(A._("Notifica di prova consegnata ad Apple per {a0} dispositivi", a0=n)); return redirect(url_for("devices_page"))
            elif act == "clock":
                clock_check(force=True); return redirect(url_for("devices_page"))
        devs = devices(None if admin else me)
        cmp_ = {}
        if me and own_person(me):
            for k in KINDS:
                hit = _CMP.get((me, k))
                cmp_[k] = hit[1] if hit and time.time() - hit[0] < 600 else (compare(me, k) if inv_load(me, k) else None)
        return render_template("devices.html", devs=devs, qr=qr, admin=admin, apns=apns_conf(), clock=clock_check(), cmp=cmp_,
                               kinds=[("photos", A._("Foto")), ("contacts", A._("Contatti")), ("events", A._("Calendari")), ("reminders", A._("Promemoria"))],
                               fmt=_fmt_iso, own=own_person(me) if me else None)

    if g.get("__name__") == "__main__" and os.environ.get("BRIDGE_LOOP", "1") == "1":
        threading.Thread(target=_loop, daemon=True).start()


def _loop():
    """Ogni 30 minuti: orologio e avviso sul telefono quando una sessione Apple scade fra 3 giorni o meno (una volta al giorno)."""
    sent = _load(os.path.join(BASE, "push-sent.json"), {})
    time.sleep(90)
    while True:
        try:
            clock_check(force=True)
            if apns_conf()["ready"] and devices():
                today = time.strftime("%Y-%m-%d")
                for n, u in (A.cfg().get("users") or {}).items():
                    with api.test_request_context():
                        st = person_status(n, u)
                    if st["days"] is not None and st["days"] <= 3 and sent.get(n) != today:
                        profs = {d["profile"] for d in devices() if is_admin(d["profile"]) or own_person(d["profile"]) == n}
                        push(profs, f"Accesso Apple di {st['label']}", f"Scade fra {st['days']} giorni: apri l'app e tocca «Rinnova accesso Apple».", "2fa", n)
                        sent[n] = today
                        _save(os.path.join(BASE, "push-sent.json"), sent)
        except Exception as e:   # noqa: BLE001
            print(f"bridge: {e}", flush=True)
        time.sleep(1800)
