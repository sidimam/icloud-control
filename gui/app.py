#!/usr/bin/env python3
"""iCloud Control (ex icloud-dispatcher) GUI: utenti = container iCloud (foto: boredazfcuk/icloudpd; iCloud Drive: mandarons/icloud-drive), chat Telegram, cosa scaricare, rinnovo 2FA."""
import copy, ipaddress, json, os, re, secrets, sys, subprocess, shutil, shlex, datetime, html, time, threading, sqlite3, email, email.policy, urllib.parse
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request, redirect, url_for, render_template, flash, abort, session, copy_current_request_context, jsonify, Response, has_request_context

APP_DIR = os.environ.get("APP_DIR", "/app"); CFG = os.path.join(APP_DIR, "config.json")
PORT = int(os.environ.get("GUI_PORT", "8787"))
# Bot Telegram (facoltativo): token e chat ammesse dalle variabili del template o, dalla 3.33.0, dalla procedura guidata
# (/app/state/telegram.json, permessi 600). Le variabili, se compilate, hanno la precedenza. bot.sh legge lo stesso file.
TG_FILE = os.path.join(APP_DIR, "state", "telegram.json")
def tg_conf():
    try: d = json.load(open(TG_FILE))
    except (FileNotFoundError, ValueError): d = {}
    env = os.environ.get("TELEGRAM_TOKEN", "").strip()
    return {"token": env or ("" if d.get("pending") else d.get("token", "")), "allowed": os.environ.get("ALLOWED_CHATS", "").strip() or d.get("allowed", ""),
            "from_env": bool(env), "pending_token": d.get("token", "") if d.get("pending") else "", "bot": d.get("bot", "")}
def tg_save(**kw):
    try: d = json.load(open(TG_FILE))
    except (FileNotFoundError, ValueError): d = {}
    d.update(kw); os.makedirs(os.path.dirname(TG_FILE), exist_ok=True); tmp = TG_FILE + ".tmp"
    json.dump(d, open(tmp, "w"), indent=1); os.chmod(tmp, 0o600); os.replace(tmp, TG_FILE)
def tg_token(): return tg_conf()["token"]
app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), "templates"))
# ---- accesso (3.0): profili in /app/state/profiles.json (vedi accounts.py), password + 2FA TOTP facoltativo per profilo.
# GUI_RESET_PASSWORD, se compilata, all'avvio reimposta la password dell'admin e gli spegne il 2FA: poi va svuotata.
import accounts, ui, mailer as MAIL
from ui import _
app.jinja_env.globals.update(_=_, icon=ui.icon, wx_icon=ui.wx_icon, info=ui.info, stato=ui.stato, cur_lang=ui.current_lang, cur_theme=ui.current_theme, LANGS=ui.LANGS)
GUI_USER = accounts.ADMIN; GUI_RESET = os.environ.get("GUI_RESET_PASSWORD", "")
accounts.bootstrap(GUI_RESET)
def _secret():   # chiave di sessione persistente in /app/state: un riavvio non disconnette
    f = os.path.join(APP_DIR, "state", "gui_secret")
    try: return open(f, "rb").read()
    except FileNotFoundError:
        os.makedirs(os.path.dirname(f), exist_ok=True); k = os.urandom(32); open(f, "wb").write(k); os.chmod(f, 0o600); return k
app.secret_key = _secret()
# 3.53.0: cookie di sessione «Secure» quando la pagina arriva in HTTPS (da Cloudflare: gunicorn legge X-Forwarded-Proto solo
# dai proxy di casa, forwarded_allow_ips in gunicorn.conf.py). In casa su http://…:8787 il cookie resta normale, sennò il
# browser non lo rimanderebbe e non si entrerebbe più.
from flask.sessions import SecureCookieSessionInterface
class _Sessione(SecureCookieSessionInterface):
    def get_cookie_secure(self, app_):
        return bool(has_request_context() and request.is_secure)
app.session_interface = _Sessione()
# 3.36.2: cookie con un nome suo. I cookie non distinguono la porta: con il nome di Flask («session») ogni altra app sullo
# stesso indirizzo (es. il Raccoglitore su :8592, che lo usa per i messaggi) sovrascriveva la sessione e si usciva da soli.
app.config.update(SESSION_COOKIE_NAME="icloudcontrol_session", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=30), CSRF_PROTEZIONE=True)
# ---- 3.48.0: CSRF e header di sicurezza (punti dell'audit del 5/12/2026) -----------------------------------------------
# CSRF: ogni richiesta che cambia qualcosa (POST, PUT, PATCH, DELETE) e porta Origin o Referer deve venire da questo stesso
# indirizzo (pubblico dietro Cloudflare o di casa): i browser mandano sempre Origin in un POST, quindi un modulo o un fetch
# partito da un altro sito riceve 403 prima di toccare qualunque cosa. Senza né Origin né Referer non è un browser (curl,
# script) e non ha il cookie di nessuno. Origin «null» (iframe isolati, redirect fra siti) si rifiuta. Insieme a
# SameSite=Lax. L'app iPhone (/api/bridge) e Wallet (/v1) non passano da qui: sono app WSGI montate davanti a Flask.
UNSAFE = frozenset(("POST", "PUT", "PATCH", "DELETE"))
def origin_ok(origin, referer, host):
    src = origin or referer
    if not src: return True
    if src.strip().lower() == "null": return False
    try: netloc = urllib.parse.urlsplit(src).netloc.lower()
    except ValueError: return False
    return bool(netloc) and netloc == (host or "").lower()
@app.before_request
def csrf_origine():
    if request.method in UNSAFE and request.endpoint != "csp_report" and not origin_ok(request.headers.get("Origin"), request.headers.get("Referer"), request.host):
        print(f"sicurezza: richiesta da un altro sito rifiutata ({request.method} {request.path}, Origin {request.headers.get('Origin') or '-'}, ip {_ip()})", flush=True)
        return Response(_("Richiesta rifiutata: non arriva da una pagina di iCloud Control."), 403, mimetype="text/plain")
    return None
# 3.53.0: Content Security Policy completa sulle pagine (passo 1 del piano «root, socket, mount», RepoCasa
# docs/sicurezza/sessioni/icloud-control-socket-root.md). Gli script girano solo se vengono da iCloud Control (o da MapKit JS
# di Apple) o portano il nonce di questa risposta: uno script iniettato in una pagina (nome di un file, oggetto di una mail)
# non parte. Niente più JavaScript negli attributi (onclick, onsubmit…): i comportamenti stanno in static/ui.js. Gli stili in
# linea restano permessi (sono centinaia di style="…" e non eseguono codice). Le violazioni arrivano a /csp-report e finiscono
# nel log del container, così una pagina rotta si vede.
from flask import g
def csp_nonce():
    n = g.get("csp_nonce")
    if not n: n = g.csp_nonce = secrets.token_urlsafe(16)
    return n
APPLE_MAPS = "https://cdn.apple-mapkit.com https://*.apple-mapkit.com https://*.ls.apple.com https://*.apple.com"
def csp_policy(nonce):
    return ("default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}' https://cdn.apple-mapkit.com; "
            "style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data: blob: https://tile.openstreetmap.org {APPLE_MAPS}; "
            f"connect-src 'self' {APPLE_MAPS}; "
            "font-src 'self' data:; media-src 'self' blob:; frame-src 'self' blob:; worker-src 'self' blob:; child-src 'self' blob:; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'self'; report-uri /csp-report")
app.jinja_env.globals["csp_nonce"] = csp_nonce
@app.after_request
def header_sicurezza(r):
    """Su ogni risposta: niente incorniciamento da altri siti (le anteprime di PDF e mail sono cornici di iCloud Control
    stesso: SAMEORIGIN), niente tipo dei file indovinato, indirizzi interni non mandati ai siti esterni. Le pagine HTML senza
    una politica propria (le anteprime delle mail hanno la loro, «sandbox») ricevono la CSP completa."""
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    csp = r.headers.get("Content-Security-Policy", "")
    if not csp and (r.mimetype or "").startswith("text/html"):
        r.headers["Content-Security-Policy"] = csp_policy(csp_nonce())
    elif "frame-ancestors" not in csp:
        r.headers["Content-Security-Policy"] = (csp.rstrip("; ") + "; " if csp else "") + "frame-ancestors 'self'"
    return r
_CSP_LOG = {"t": 0, "n": 0}
@app.get("/icons.svg")
def icons_svg():
    """3.65.0: tutte le icone in un file solo (ui.sprite), tenuto dal browser fino alla versione successiva."""
    return Response(ui.sprite(), mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=31536000, immutable"})
@app.after_request
def cache_statici(r):
    """3.65.0: CSS e script comuni con ?v=<versione> si tengono in cache; senza versione restano come prima (si ricontrollano)."""
    if request.endpoint == "static" and request.args.get("v") and r.status_code == 200:
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return r
@app.post("/csp-report")
def csp_report():
    """Violazioni della CSP mandate dal browser: una riga nel log (al massimo 100 l'ora), senza l'indirizzo completo della pagina."""
    now = time.time()
    if now - _CSP_LOG["t"] > 3600: _CSP_LOG.update(t=now, n=0)
    if _CSP_LOG["n"] < 100:
        _CSP_LOG["n"] += 1
        try: d = (json.loads(request.get_data(cache=False, as_text=True)[:20000] or "{}") or {}).get("csp-report") or {}
        except ValueError: d = {}
        page = urllib.parse.urlsplit(str(d.get("document-uri", ""))).path[:120]
        print(f"csp: bloccato {str(d.get('blocked-uri', '?'))[:160]} ({str(d.get('violated-directive') or d.get('effective-directive') or '?')[:60]}) in {page}", flush=True)
    return Response(status=204)
FAILS = {}   # ip -> [orari dei tentativi falliti]: oltre 10 in 10 minuti l'ip aspetta
def me(): return session.get("user") if session.get("user") and accounts.get(session["user"]) else None
# 3.53.0: CF-Connecting-IP si crede solo se la richiesta arriva da un proxy di casa (cloudflared è un container: indirizzo
# 172.16.0.0/12). Prima lo si credeva da chiunque: dalla LAN bastava cambiarlo a ogni tentativo per non essere mai fermati.
# TRUSTED_PROXIES: reti separate da virgola.
TRUSTED_PROXIES = [ipaddress.ip_network(x.strip(), strict=False) for x in os.environ.get("TRUSTED_PROXIES", "172.16.0.0/12,127.0.0.1/32").split(",") if x.strip()]
def _trusted_proxy(addr):
    try: a = ipaddress.ip_address((addr or "").strip())
    except ValueError: return False
    return any(a in n for n in TRUSTED_PROXIES)
def _ip():
    ra = request.remote_addr
    cf = (request.headers.get("CF-Connecting-IP") or "").strip()
    return cf if cf and _trusted_proxy(ra) else ra
def _recent(key):
    now = time.time(); r = FAILS[key] = [t for t in FAILS.get(key, []) if now - t < 600]; return r
def _throttled(user=None):
    """Oltre 10 tentativi falliti in 10 minuti dallo stesso indirizzo, o (3.53.0) sullo stesso nome utente da qualunque
    indirizzo, si aspetta."""
    return len(_recent(_ip())) >= 10 or bool(user and len(_recent("utente:" + user)) >= 10)
def _fail(user=None):
    FAILS.setdefault(_ip(), []).append(time.time())
    if user: FAILS.setdefault("utente:" + user, []).append(time.time())
    time.sleep(1)
def _safe_next(n): return n if n and n.startswith("/") and not n.startswith("//") else "/"
# 3.34.0: scadenza della sessione controllata dal server. Prima il cookie firmato valeva per sempre: con «Ricordami» Flask
# lo rinnovava a ogni pagina (30 giorni dall'ultima visita, quindi mai, usandola spesso) e senza «Ricordami» il browser
# che riapre le schede lo teneva. Ora: senza «Ricordami» si esce dopo SESSION_IDLE di inattività; con «Ricordami»
# SESSION_REMEMBER dopo l'accesso, anche se la si usa ogni giorno. Le sessioni di prima (senza orario) vanno rifatte.
SESSION_IDLE = datetime.timedelta(hours=1)
SESSION_REMEMBER = datetime.timedelta(days=30)
@app.before_request
def session_expiry():
    if not session.get("user"): return None
    now = time.time(); t0 = session.get("login_ts", 0); seen = session.get("seen_ts", 0)
    if session.permanent: dead = now - t0 > SESSION_REMEMBER.total_seconds()
    else: dead = not t0 or now - seen > SESSION_IDLE.total_seconds()
    if dead:
        session.clear()
        if request.endpoint not in ("static", "healthz", "svc_summary"): flash(_("Sessione scaduta: accedi di nuovo"))
        return None
    if now - seen > 60: session["seen_ts"] = now   # niente cookie nuovo a ogni richiesta
    return None
LOGIN_FREE = ("csp_report", "posture_summary", "privacy", "login", "login_2fa", "recover", "prefs", "healthz", "svc_summary", "static", "rf_sso", "rf_weather", "rf_geocode", "rf_map", "oidc_start", "oidc_callback")
@app.before_request
def require_login():
    # 3.45.0 (A2 dell'audit del 5/12/2026): prima, se nessun profilo aveva una password (anche per un profiles.json rovinato,
    # letto come vuoto) tutte le pagine erano aperte a chiunque. Ora: file illeggibile → 503; nessuna password → entra solo la
    # procedura guidata di un'installazione nuova (che chiede il codice scritto nel log del container), il resto risponde 503.
    if request.endpoint in ("static", "healthz", "icons_svg"): return None
    if accounts.broken(): return Response(_("I profili di iCloud Control non si leggono (state/profiles.json): accesso chiuso finché il file non torna leggibile."), 503, mimetype="text/plain")
    if not accounts.any_password():
        if setup_wizard.active():
            if request.endpoint in setup_wizard.PUBLIC or (request.endpoint or "").startswith("setup"): return None
            return redirect(url_for("setup_step", step="welcome"))
        return Response(_("Nessun profilo ha una password: accesso chiuso. Imposta GUI_RESET_PASSWORD nel template e riavvia il container."), 503, mimetype="text/plain")
    if request.endpoint in LOGIN_FREE: return None
    if not me(): return redirect(url_for("login", next=request.full_path if request.method == "GET" else "/"))
    # Ruoli (3.4): l'amministratore vede tutto; l'utente solo il proprio container iCloud e il proprio profilo.
    if accounts.is_admin(me()): return None
    if request.endpoint in ("new", "admin", "admin_profile", "admin_profile_new", "admin_notify", "admin_notify_test", "admin_notify_test_email", "admin_reindex", "admin_geocode", "admin_weatherkit", "shipments_setup", "shipments_csr"): abort(403)
    name = (request.view_args or {}).get("name")
    if request.endpoint and request.endpoint.startswith("u_") and name != _own_icloud(): abort(403)
    return None
# ---- colonna a sinistra (3.24): «Vista unica» o una persona, in ogni scheda; la scelta resta passando da una scheda all'altra
SIDE_ENDPOINTS = {"home", "files", "mail", "calendar", "contacts", "reminders", "notes", "photos", "search", "account", "shipments"}
def _tab_url(path):
    p = session.get("psel", "")
    return path + ("?person=" + urllib.parse.quote(p) if p else "")
@app.before_request
def remember_person():
    if request.endpoint in SIDE_ENDPOINTS and "person" in request.args:
        v = request.args.get("person", "")
        if v == "" or v in allowed_persons(): session["psel"] = v
def _icloud_label_of_me():
    own = _own_icloud(); u = cfg()["users"].get(own) if own else None
    return u.get("label", own) if u else ""
def _own_icloud():
    """Utente iCloud del profilo: quello il cui container è iclouddr-<profilo>."""
    return _icloud_of(me()) if me() else ""
def _complete_login(name, remember):
    session.clear(); session["user"] = name; session.permanent = remember; session["login_ts"] = session["seen_ts"] = time.time()
    FAILS.pop(_ip(), None); accounts.update(name, last_login=time.time())
# ---- Raccoglitore di famiglia (3.37.0): entrare con la stessa identità e il meteo per la sua barra in alto (raccoglitore.py)
import raccoglitore as RF
@app.get("/sso")
def rf_sso():
    if not RF.key(): abort(404)
    try:
        name, to = RF.check_token(request.args.get("t", ""))
        if not accounts.get(name): raise ValueError("profilo inesistente")
    except ValueError as e:
        print(f"raccoglitore: accesso rifiutato ({e}) da {_ip()}", flush=True)
        flash(_("Il collegamento dal Raccoglitore non vale più: entra con la password o riprova dal Raccoglitore."))
        return redirect(url_for("login"))
    _complete_login(name, False)
    print(f"raccoglitore: accesso di {name} da {_ip()}", flush=True)
    return redirect(_safe_next(to))
@app.get("/api/ext/v1/weather")
def rf_weather():
    if not RF.key(): abort(404)
    if not RF.check_request(request.headers.get("X-Raccoglitore-Firma", ""), "GET", request.path, request.query_string.decode()): abort(403)
    try:
        lat, lon = request.args.get("lat", ""), request.args.get("lon", "")
        v = weather_at(float(lat), float(lon)) if lat and lon else weather()
    except ValueError:
        abort(400)
    if not v: return jsonify({"ok": False}), 503
    keep = ("place", "temp", "feels", "hum", "wind", "text", "icon", "source", "attribution", "sunrise", "sunset")
    return jsonify({"ok": True, **{k: v.get(k) for k in keep if k in v}, "days": (v.get("days") or [])[:5]})
# 3.39.0: Apple Mappe per i viaggi del Raccoglitore (applemaps.py): coordinate dei luoghi e immagine della mappa dell'itinerario.
# Stessa firma del meteo; senza chiave MapKit configurata rispondono 404.
import applemaps as AM
def _rf_signed():
    if not RF.key() or not AM.ready(): abort(404)
    if not RF.check_request(request.headers.get("X-Raccoglitore-Firma", ""), "GET", request.path, request.query_string.decode()): abort(403)
@app.get("/api/ext/v1/geocode")
def rf_geocode():
    _rf_signed()
    q = request.args.get("q", "").strip()
    if not q or len(q) > 200: abort(400)
    try: g = AM.geocode(q, request.args.get("kind", ""))
    except Exception as e:
        print(f"raccoglitore: geocodifica non riuscita ({type(e).__name__})", flush=True); return jsonify({"ok": False}), 503
    return (jsonify({"ok": True, **g}) if g else (jsonify({"ok": False}), 404))
@app.get("/api/ext/v1/map")
def rf_map():
    _rf_signed()
    try:
        pts = AM.parse_points(request.args.get("pts", ""))
        path = AM.parse_points(request.args["path"], AM.MAX_PATH) if request.args.get("path") else None
        lines = AM.parse_lines(request.args["lines"]) if request.args.get("lines") else None
        png = AM.snapshot(pts, request.args.get("size", "600x360"), request.args.get("scheme", "light"), request.args.get("line", "1") == "1", path=path, lines=lines)
    except ValueError: abort(400)
    except Exception as e:
        print(f"raccoglitore: mappa non riuscita ({type(e).__name__})", flush=True); return jsonify({"ok": False}), 503
    from flask import Response
    return Response(png, mimetype="image/png", headers={"Cache-Control": "no-store"})
# ---- Pocket ID (3.38.0): accesso con la passkey (OIDC, vedi oidc.py). Da fuori casa (icloud.manieridimambro.it, via
# Cloudflare) solo Pocket ID, come nel Raccoglitore: password, codice e recupero restano dall'indirizzo di rete (casa o VPN).
import ipaddress
import oidc as OIDC
def _internal_host(host):
    h = (host or "").strip().lower()
    h = h[1:].split("]", 1)[0] if h.startswith("[") else h.rsplit(":", 1)[0] if h.count(":") == 1 else h
    try: ipaddress.ip_address(h); return True
    except ValueError: return h in ("", "localhost") or "." not in h or h.endswith((".local", ".lan", ".home.arpa"))
def from_outside():
    """Cloudflare mette sempre CF-Ray e CF-Connecting-IP e da Internet non si possono togliere; in casa e in VPN si arriva
    dall'indirizzo di rete, senza. Un nome pubblico senza quelle intestazioni conta comunque come fuori."""
    return bool(request.headers.get("Cf-Ray") or request.headers.get("Cf-Connecting-Ip")) or not _internal_host(request.host)
def pocket_only(): return OIDC.conf() if from_outside() else None
def _oidc_redirect_uri():
    proto = "https" if from_outside() else request.scheme   # da Cloudflare il tunnel arriva in http, ma il browser è in https
    return f"{proto}://{request.host}/login/pocket-id/callback"
def _login_page(nxt, status=200):
    c = OIDC.conf()
    return render_template("login.html", next=nxt, oidc=c, pocket_only=bool(c and from_outside())), status
@app.get("/login/pocket-id")
def oidc_start():
    """Verso Pocket ID: per entrare (profilo già collegato) o, con «link=1» da un profilo già entrato, per collegarlo."""
    c = OIDC.conf()
    if not c: abort(404)
    linking = request.args.get("link") == "1"
    if linking and not me(): return redirect(url_for("login", next="/account"))
    try: url, st = OIDC.start(c, _oidc_redirect_uri())
    except OIDC.OIDCError as e:
        print(f"pocket id: {e}", flush=True); flash(_("Pocket ID non risponde: riprova fra poco."))
        return redirect(url_for("account")) if linking else _login_page(_safe_next(request.args.get("next")), 502)
    st.update(next=_safe_next(request.args.get("next")), remember=request.args.get("remember") == "on", link=me() if linking else "")
    session["oidc"] = st
    return redirect(url)
@app.get("/login/pocket-id/callback")
def oidc_callback():
    c = OIDC.conf()
    if not c: abort(404)
    st = session.pop("oidc", None); linking = bool(st and st.get("link"))
    if not linking and _throttled(): flash(_("Troppi tentativi: riprova fra qualche minuto")); return _login_page("/", 429)
    try: claims = OIDC.finish(c, st, request.args.to_dict())
    except OIDC.OIDCError as e:
        print(f"pocket id: accesso non riuscito ({e}) da {_ip()}", flush=True)
        if linking: flash(_("Collegamento con Pocket ID non riuscito: riprova.")); return redirect(url_for("account"))
        _fail(); flash(_("Accesso con Pocket ID non riuscito: riprova.")); return _login_page(_safe_next((st or {}).get("next")), 400)
    who = claims.get("preferred_username") or claims.get("name") or claims.get("email") or ""
    if linking:
        if me() != st["link"]: return redirect(url_for("login", next="/account"))
        try: accounts.link_oidc(me(), claims["sub"], who)
        except ValueError: flash(_("Questo utente di Pocket ID è già collegato a un altro profilo.")); return redirect(url_for("account"))
        print(f"pocket id: {me()} collegato a {who}", flush=True); flash(_("Pocket ID collegato: dalla prossima volta entri con la passkey.")); return redirect(url_for("account"))
    name = accounts.by_oidc_sub(claims["sub"])
    if not name:
        print(f"pocket id: utente {who} senza profilo collegato, da {_ip()}", flush=True); _fail()
        flash(_("Questo utente di Pocket ID non è collegato a nessun profilo di iCloud Control: chiedi all'amministratore."))
        return _login_page(st["next"], 403)
    _complete_login(name, bool(st.get("remember")))
    print(f"pocket id: accesso di {name} da {_ip()}", flush=True)
    return redirect(st["next"])
@app.route("/login", methods=["GET", "POST"])
def login():
    nxt = _safe_next(request.values.get("next", "/"))
    if pocket_only():
        if request.method == "POST": print(f"login: password da fuori rifiutata ({_ip()})", flush=True); abort(403)
        return _login_page(nxt)
    if request.method == "POST":
        name = request.form.get("user", "").strip().lower(); remember = request.form.get("remember") == "on"
        if _throttled(name): flash(_("Troppi tentativi: riprova fra qualche minuto")); return _login_page(nxt, 429)
        if accounts.check_password(name, request.form.get("password", "")):
            p = accounts.get(name)
            if p.get("totp_on"):
                session.clear(); session["pending"] = name; session["pending_remember"] = remember; session["pending_ts"] = time.time()
                return redirect(url_for("login_2fa", next=nxt))
            _complete_login(name, remember); return redirect(nxt)
        _fail(name); flash(_("Utente o password errati"))
    return _login_page(nxt)
@app.route("/login/2fa", methods=["GET", "POST"])
def login_2fa():
    nxt = _safe_next(request.values.get("next", "/")); name = session.get("pending")
    if pocket_only(): session.clear(); return redirect(url_for("login", next=nxt))
    if not name or time.time() - session.get("pending_ts", 0) > 300: session.clear(); flash(_("Accedi di nuovo")); return redirect(url_for("login", next=nxt))
    if request.method == "POST":
        if _throttled(name): flash(_("Troppi tentativi: riprova fra qualche minuto")); return render_template("login_2fa.html", next=nxt), 429
        code = request.form.get("code", "")
        if accounts.verify_totp(accounts.get(name).get("totp", ""), code):
            _complete_login(name, session.get("pending_remember", False)); return redirect(nxt)
        if accounts.use_recovery_code(name, code):
            left = len(accounts.get(name).get("recovery", []))
            _security_alert(f"🔑 iCloud Control: {name} è entrato con un codice di recupero (ne restano {left}).")
            _complete_login(name, session.get("pending_remember", False))
            flash(_("Sei entrato con un codice di recupero: ne restano {a0}. Se hai perso il telefono, genera codici nuovi o disattiva il 2FA da «Il mio profilo».", a0=left)); return redirect(nxt)
        _fail(name); flash(_("Codice non valido"))
    return render_template("login_2fa.html", next=nxt, user=name)
@app.post("/logout")
def logout(): session.clear(); return redirect(url_for("login"))
@app.post("/prefs")
def prefs():
    """Tema (sistema/chiaro/scuro) e lingua: nel profilo se si è entrati, sempre anche in un cookie (vale per la pagina di accesso)."""
    th = request.form.get("theme"); lg = request.form.get("lang"); resp = redirect(_safe_next(request.form.get("back", "/")))
    if th in ui.THEMES:
        resp.set_cookie("icloudcontrol_theme", th, max_age=3 * 365 * 86400, samesite="Lax", httponly=True, secure=request.is_secure)
        if me(): accounts.update(me(), theme=th)
    if lg in ui.LANGS:
        resp.set_cookie("icloudcontrol_lang", lg, max_age=3 * 365 * 86400, samesite="Lax", httponly=True, secure=request.is_secure)
        if me(): accounts.update(me(), lang=lg)
    return resp
@app.route("/password")
def password(): return redirect(url_for("account"))
@app.route("/account", methods=["GET", "POST"])
def account():
    name = me() or accounts.ADMIN; p = accounts.get(name) or {}
    if request.method == "POST":
        f = request.form; act = f.get("action")
        if act == "password":
            if p.get("pw") and not accounts.check_password(name, f.get("current", "")): _fail(); flash(_("La password attuale non è corretta"))
            elif len(f.get("new", "")) < 8: flash(_("La nuova password deve avere almeno 8 caratteri"))
            elif f.get("new") != f.get("confirm"): flash(_("Le due password nuove non coincidono"))
            else: accounts.set_password(name, f["new"]); flash(_("Password cambiata"))
        elif act == "totp_start":
            session["totp_new"] = accounts.new_secret()
        elif act == "totp_confirm":
            sec = session.get("totp_new", "")
            if accounts.verify_totp(sec, f.get("code", "")):
                accounts.update(name, totp=sec, totp_on=True); session.pop("totp_new", None); flash(_("Verifica in due passaggi attivata"))
                return render_template("codes.html", codes=accounts.new_recovery_codes(name), name=name)
            else: flash(_("Codice non valido: controlla l'ora del telefono e riprova"))
        elif act == "totp_off":
            if accounts.check_password(name, f.get("current", "")): accounts.update(name, totp="", totp_on=False); flash(_("Verifica in due passaggi disattivata"))
            else: _fail(); flash(_("Password non corretta"))
        elif act == "totp_cancel": session.pop("totp_new", None)
        elif act == "recovery_new":
            if accounts.check_password(name, f.get("current", "")): return render_template("codes.html", codes=accounts.new_recovery_codes(name), name=name)
            _fail(); flash(_("Password non corretta"))
        elif act == "tg_send":
            chat = f.get("chat", "").strip()
            if not re.fullmatch(r"\d{4,15}", chat): flash(_("La chat privata è un numero (es. 141880239): i gruppi non vanno bene per il recupero"))
            elif not tg_token(): flash(_("Manca il token del bot"))
            else:
                code = f"{secrets.randbelow(10**6):06d}"; session["tg_new"] = {"chat": chat, "code": code, "exp": time.time() + 600}
                telegram(chat, f"🔐 iCloud Control: codice per collegare questa chat al profilo {name}: {code}"); flash(_("Ti ho mandato un codice su Telegram: scrivilo qui sotto"))
        elif act == "tg_confirm":
            t = session.get("tg_new") or {}
            if t and time.time() < t["exp"] and f.get("code", "").strip() == t["code"]: accounts.update(name, telegram=t["chat"]); session.pop("tg_new", None); flash(_("Chat Telegram collegata: potrai usarla per recuperare l'accesso"))
            else: flash(_("Codice non valido o scaduto"))
        elif act == "tg_remove": accounts.update(name, telegram=""); flash(_("Chat Telegram scollegata"))
        elif act == "oidc_unlink": accounts.unlink_oidc(name); flash(_("Pocket ID scollegato da questo profilo"))
        return redirect(url_for("account"))
    sec = session.get("totp_new"); qr = accounts.totp_qr_svg(accounts.totp_uri(name, sec)) if sec else ""
    admin = accounts.is_admin(name) if me() else not accounts.any_password()
    users = cfg()["users"]
    targets = list(users) if admin else [x for x in [_icloud_of(name)] if x]
    person = request.args.get("person", "")
    if person: targets = [n for n in targets if users[n].get("label", n) == person] or targets
    links = user_views([(n, users[n]) for n in targets])
    return render_template("account.html", name=name, p=accounts.get(name) or {}, oidc=OIDC.conf(), totp_new=sec, qr=qr, icloud=_icloud_of(name), tg_pending=bool(session.get("tg_new")),
                           links=links, is_admin_page=admin, person=person, **(_admin_ctx() if admin else {}))
# ---- recupero accesso (3.0): codice a 6 cifre alla chat Telegram privata del profilo, valido 10 minuti, 5 tentativi.
# La risposta al primo passo è sempre la stessa, così dalla pagina non si capisce quali profili esistono.
RECOVER = {}   # profilo -> {"code": hash, "exp": ts, "tries": n}
def _security_alert(text):
    try:
        chat = notify_chat(cfg())
        if chat: telegram(chat, text)
    except Exception: pass
@app.route("/recover", methods=["GET", "POST"])
def recover():
    f = request.form; step = f.get("step", "start")
    if pocket_only(): return redirect(url_for("login"))   # il recupero da casa o in VPN: da fuori si entra con la passkey
    if request.method == "POST" and _throttled(): flash(_("Troppi tentativi: riprova fra qualche minuto")); return render_template("recover.html", step="start"), 429
    if request.method == "POST" and step == "start":
        name = f.get("user", "").strip().lower(); p = accounts.get(name)
        if p and p.get("telegram") and tg_token():
            code = f"{secrets.randbelow(10**6):06d}"; RECOVER[name] = {"code": generate_password_hash(code), "exp": time.time() + 600, "tries": 0}
            telegram(p["telegram"], f"🔐 iCloud Control: codice di recupero per {name}: {code} (valido 10 minuti). Se non l'hai chiesto tu, ignoralo e avvisa l'amministratore.")
        else: _fail()
        flash(_("Se il profilo ha una chat Telegram collegata, il bot ti ha appena mandato un codice.")); return render_template("recover.html", step="finish", user=name)
    if request.method == "POST" and step == "finish":
        name = f.get("user", "").strip().lower(); r = RECOVER.get(name)
        if not r or time.time() > r["exp"] or r["tries"] >= 5: RECOVER.pop(name, None); flash(_("Codice scaduto: ricomincia")); return render_template("recover.html", step="start")
        r["tries"] += 1
        if not check_password_hash(r["code"], f.get("code", "").strip()): _fail(); flash(_("Codice non valido")); return render_template("recover.html", step="finish", user=name)
        if f.get("new") and (len(f["new"]) < 8 or f["new"] != f.get("confirm")): flash(_("Password nuova: almeno 8 caratteri e uguale nei due campi")); return render_template("recover.html", step="finish", user=name)
        done = []
        if f.get("new"): accounts.set_password(name, f["new"]); done.append("password cambiata")
        if f.get("totp_off") == "on": accounts.update(name, totp="", totp_on=False, recovery=[]); done.append("verifica in due passaggi disattivata")
        shown = [_(x) for x in done]
        RECOVER.pop(name, None)
        if not done: flash(_("Codice giusto, ma non hai chiesto niente: scegli una password nuova o spegni il 2FA")); return render_template("recover.html", step="start")
        _security_alert(f"🔐 iCloud Control: recupero dell'accesso per {name} ({', '.join(done)}).")
        flash(_("Fatto: {a0}. Ora puoi entrare.", a0=", ".join(shown))); return redirect(url_for("login"))
    return render_template("recover.html", step="start")
def _icloud_of(profile):
    try: return next((n for n, u in cfg()["users"].items() if u.get("container") == f"iclouddr-{profile}"), "")
    except Exception: return ""
@app.context_processor
def page_ctx():
    from urllib.parse import urlencode
    n = me(); return {"qs": lambda **kw: request.path + "?" + urlencode({**request.args.to_dict(), **{k: v for k, v in kw.items()}}), "reset_set": bool(GUI_RESET), "me": n, "me_admin": bool(n and accounts.is_admin(n)), "own_icloud": _own_icloud(), "side_persons": allowed_persons() if me() or not accounts.any_password() else [], "tab": _tab_url, "SIDE_ENDPOINTS": SIDE_ENDPOINTS, "local_tz": os.environ.get("TZ", "UTC"), "fmt_ts": lambda t: datetime.datetime.fromtimestamp(t).strftime("%d/%m/%Y %H:%M") if t else "mai", "bell": bell_state, "side_state": side_state, "build": build_label, "auto_trail": auto_trail}

# 3.65.1: versione accanto al titolo (Simone: «accanto alla scritta iCloud Control metti la versione della build di iCloud Control e
# la versione della build di iCloud DR […] scritto ovviamente molto piccolo»). La versione di iclouddr viene dai container veri
# (tag dell'immagine o etichetta OCI) con lo stesso «docker inspect» delle altre pagine, una volta ogni 10 minuti.
_BUILD = {"t": 0.0, "v": ""}
def _ver_key(s): return tuple(int(x) if x.isdigit() else -1 for x in s.split("."))
def build_label():
    if _BUILD["t"] and time.time() - _BUILD["t"] < 600: return _BUILD["v"]
    vs = set()
    try:
        for n, u in cfg().get("users", {}).items():
            if utype(u) != "iclouddrive": continue
            c = (inspect(u["container"]) or {}).get("Config") or {}
            v = image_version(c.get("Image"))
            s = ".".join(map(str, v)) if v else ((c.get("Labels") or {}).get("org.opencontainers.image.version") or "")
            if re.match(r"^\d+(\.\d+)*$", s): vs.add(s)
    except Exception: pass
    _BUILD.update(t=time.time(), v=APP_VERSION + (" · iclouddr " + "/".join(sorted(vs, key=_ver_key)) if vs else ""))
    return _BUILD["v"]
# 3.65.1: percorso a briciole (scheda › persona › elemento), base del gesto «Indietro» su iPhone e iPad. Un solo livello = niente.
TRAIL_TABS = {"home": ("Riepilogo", "/"), "files": ("Files", "/files"), "mail": ("Posta", "/mail"), "shipments": ("Spedizioni", "/shipments"),
              "calendar": ("Calendario", "/calendar"), "contacts": ("Contatti", "/contacts"), "reminders": ("Promemoria", "/reminders"),
              "notes": ("Note", "/notes"), "photos": ("Foto", "/photos"), "search": ("Cerca", "/search")}
TRAIL_KIND = {"mail": "mail", "note": "notes", "contact": "contacts", "event": "calendar", "reminder": "reminders", "file": "files", "photo": "photos"}
def make_trail(tab, person=None, last=None):
    if tab not in TRAIL_TABS: return []
    label, url = TRAIL_TABS[tab]; t = [(_(label), url)]
    if person and person in allowed_persons(): t.append((person, url + "?person=" + urllib.parse.quote(person)))
    if last: t.append((last, None))
    return t if len(t) > 1 else []
def auto_trail():
    # Files ha già il suo percorso (persona › cartelle) con data-up sul livello di sopra
    return make_trail(request.endpoint, request.args.get("person", "")) if request.endpoint in TRAIL_TABS and request.endpoint != "files" else []

def cfg(): return json.load(open(CFG))
def save(c): json.dump(c, open(CFG, "w"), indent=2, ensure_ascii=False)
# 3.45.0 (C1 dell'audit del 5/12/2026): nessun comando passa più dalla shell di questo container. Prima sh() usava shell=True e
# dexec() metteva il comando fra virgolette doppie (json.dumps): un Apple ID come x$(…) veniva eseguito qui, da root e con il
# socket di Docker, cioè root sul NAS. Ora sh() vuole un elenco di argomenti e dexec() passa il comando a «sh -c» DENTRO il
# container iclouddr; i valori variabili (Apple ID, cartella della sessione) arrivano come argomenti posizionali ($1, $2).
_DOCKER_CHANGE = {"start", "stop", "restart", "kill", "rm", "create", "run", "update", "rename", "compose"}
APPLE_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}|\+?[0-9]{6,15}")
def valid_apple(a):
    """Apple ID accettato: un indirizzo email o un numero di telefono, niente spazi, virgolette, $, ; o a capo."""
    return isinstance(a, str) and len(a) <= 254 and bool(APPLE_RE.fullmatch(a))
def sh(args, timeout=60, merge=False, input=None):
    """Esegue un programma senza shell. args: elenco di argomenti (una stringa è un errore). merge: stderr unito a stdout."""
    if isinstance(args, str): raise TypeError("sh() vuole un elenco di argomenti, non una stringa")
    args = [str(a) for a in args]
    if len(args) > 1 and args[0] == "docker" and args[1] in _DOCKER_CHANGE: _INSPECT.clear()   # 3.35.1: stato nuovo dopo un avvio/arresto
    if merge:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout, input=input)
        return r.returncode, (r.stdout or "").strip(), ""
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, input=input); return r.returncode, r.stdout.strip(), r.stderr.strip()
def sh_grep(args, pattern, timeout=60):
    """args | grep -E pattern, senza shell (i log dei container sono grandi: il filtro resta a grep). Ritorna come sh()."""
    p1 = subprocess.Popen([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        r = subprocess.run(["grep", "-E", "--", pattern], stdin=p1.stdout, capture_output=True, text=True, timeout=timeout)
    finally:
        p1.stdout.close()
        try: p1.wait(10)
        except subprocess.TimeoutExpired: p1.kill()
    return r.returncode, r.stdout.strip(), r.stderr.strip()
def dexec(c, cmd, timeout=60, args=()):
    """Comando di shell DENTRO il container c; args diventano $1, $2… (mai dentro il testo del comando)."""
    return sh(["docker", "exec", c, "sh", "-c", cmd, "sh", *args], timeout)
_INSPECT = {}   # 3.35.1: la stessa pagina chiedeva fino a 4 volte lo stesso container (20 ms a volta): risposta tenuta 3 s
def inspect(c, fresh=False):
    hit = _INSPECT.get(c)
    if hit and not fresh and time.time() - hit[0] < 3: return copy.deepcopy(hit[1])
    rc, out, _ = sh(["docker", "inspect", "--type", "container", c]); v = json.loads(out)[0] if rc == 0 and out else None
    _INSPECT[c] = (time.time(), v); return copy.deepcopy(v)
def env_of(info): return dict(e.split("=", 1) for e in info["Config"]["Env"] if "=" in e)
def mounts(info): return {m["Destination"]: m["Source"] for m in info.get("Mounts", [])}
def conf_path(info):
    src = mounts(info).get("/config");  # percorso host → nel nostro container (mount di appdata)
    if not src: return None
    return host_to_local(src) + "/icloudpd.conf"
# ---- cartelle (3.33.0): nessun percorso di casa nel codice. iCloud Control legge i propri mount dal socket Docker (docker inspect
# di sé stesso) e traduce da solo fra percorsi dell'host e del container: valgono sia i mount /appdata, /photos, /documents delle
# installazioni precedenti sia il mount unico /mnt/user del template nuovo. Le destinazioni scelte nella procedura guidata stanno in
# config.json («destinations»); senza, sono le cartelle host montate su /documents, /photos e /appdata.
DEST_KEYS = ("documents", "photos", "appdata")
_SELF = {"t": 0, "v": None}
def self_mounts():
    """[(cartella host, cartella nel container)] dei mount di iCloud Control, dalla sorgente più lunga; in cache 5 minuti."""
    if _SELF["v"] is not None and time.time() - _SELF["t"] < 300: return _SELF["v"]
    info = None
    for ref in (os.environ.get("SELF_CONTAINER", ""), os.environ.get("HOST_CONTAINERNAME", ""), os.environ.get("HOSTNAME", "")):
        if ref and not info:
            try: info = inspect(shlex.quote(ref))
            except Exception: info = None
    v = sorted(((m["Source"].rstrip("/"), m["Destination"].rstrip("/")) for m in (info or {}).get("Mounts", [])
                if m.get("Type", "bind") == "bind" and m.get("Source", "").rstrip("/") and m.get("Destination") != "/var/run/docker.sock"), key=lambda x: -len(x[0]))
    _SELF.update(t=time.time(), v=v); return v
def destinations():
    """{documents, photos, appdata}: cartelle host di destinazione dei container iclouddr nuovi."""
    c = cfg(); d = dict(c.get("destinations") or {}); p = c.get("paths", {})
    for k in DEST_KEYS:
        if not d.get(k):
            loc = p.get(k, "/" + k).rstrip("/"); d[k] = next((s for s, t in self_mounts() if t == loc), "")
    if not d.get("appdata"):
        # 3.54.0: appdata non è più montata intera, solo le cartelle iclouddr-*: la cartella madre è quella della loro /config
        for u in c.get("users", {}).values():
            src = mounts(inspect(u.get("container", "")) or {}).get("/config", "")
            if src: d["appdata"] = os.path.dirname(src.rstrip("/")); break
    return d
def data_mounts():
    """I mount dei dati (senza /app e /templates, che non sono destinazioni)."""
    return [(s, t) for s, t in self_mounts() if t not in ("/app", "/templates") and not t.startswith(("/app/", "/templates/"))]
def reachable(host):
    """True se la cartella host è dentro uno dei mount dei dati di iCloud Control (e quindi la si può creare e leggere da qui)."""
    return bool(host) and any(host == s or host.startswith(s + "/") for s, _t in data_mounts())
def local_root(kind):
    """Cartella locale (nel container) di documents/photos/appdata; ripiego sui vecchi mount fissi."""
    h = destinations().get(kind, ""); return host_to_local(h) if h and reachable(h) else cfg().get("paths", {}).get(kind, "/" + kind)
def read_conf(path):
    d = {}
    try:
        for line in open(path):
            if "=" in line and not line.startswith("#"): k, v = line.rstrip("\n").split("=", 1); d[k] = v
    except FileNotFoundError: pass
    return d
def write_conf(path, updates):
    lines = open(path).read().splitlines() if os.path.exists(path) else []; seen = set()
    for i, l in enumerate(lines):
        k = l.split("=", 1)[0]
        if k in updates: lines[i] = f"{k}={updates[k]}"; seen.add(k)
    for k, v in updates.items():
        if k not in seen: lines.append(f"{k}={v}")
    open(path, "w").write("\n".join(lines) + "\n")
# 3.54.0 (passo 2 del piano): iCloud Control scrive nella cartella dei modelli di Unraid, e un modello decide come Unraid
# ricrea quel container. Si scrivono solo i modelli dei container iclouddr (my-iclouddr-<nome>.xml), mai quello di
# iCloud Control o di altri container; i valori arrivano sempre con html.escape.
TPL_CONTAINER_RE = re.compile(r"iclouddr-[a-z0-9][a-z0-9_.-]{0,40}")
def tpl_path(c):
    if not TPL_CONTAINER_RE.fullmatch(c or ""): raise ValueError(f"modello non ammesso: {c!r}")
    return os.path.join(cfg()["paths"]["templates"], f"my-{c}.xml")
def tpl_set(c, key, value):
    if not TPL_CONTAINER_RE.fullmatch(c or "") or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,60}", key or ""): return False
    p = tpl_path(c)
    if not os.path.exists(p): return False
    s = open(p).read()
    pat = re.compile(r'(<Config [^>]*Target="%s"[^>]*?)(/>|>[^<]*</Config>)' % re.escape(key))
    if pat.search(s): s = pat.sub(lambda m: m.group(1) + f">{html.escape(str(value))}</Config>", s, count=1)
    else: s = s.replace("</Container>", f'  <Config Name="{key}" Target="{key}" Default="" Mode="" Description="" Type="Variable" Display="advanced" Required="false" Mask="false">{html.escape(str(value))}</Config>\n</Container>')
    open(p, "w").write(s); return True
# Ogni messaggio del bot e della GUI inizia con il mittente (5/11/2026): in casa scrivono anche HA, Unraid, Proxmox, Uptime Kuma.
TG_PREFIX = os.environ.get("TELEGRAM_PREFIX", "ICLOUD:").strip()
def telegram(chat, text):
    if TG_PREFIX and not text.startswith(TG_PREFIX): text = f"{TG_PREFIX} {text}"
    # shlex.quote e non json.dumps: json.dumps scriveva emoji e a capo come \ud83d… e \n letterali (visti su Telegram l'8/11/2026)
    TOKEN = tg_token()
    # 3.45.0: niente shell e token fuori dalla riga di comando (visibile con ps): curl legge l'indirizzo da stdin (-K -)
    if TOKEN and chat: sh(["curl", "-s", "-o", "/dev/null", "-K", "-", "-X", "POST", "-d", f"chat_id={chat}", "--data-urlencode", f"text={text}"], 20,
                          input=f'url = "https://api.telegram.org/bot{TOKEN}/sendMessage"\n')
# ---- notifiche automatiche (2.6): chat, tipi e ore silenziose dalle variabili del template. Le risposte ai comandi del bot e della GUI
# non passano di qui e arrivano sempre subito. Nelle ore silenziose gli avvisi si accodano in /app/state/notify_queue.json e
# partono tutti insieme in un solo messaggio appena finiscono.
NOTIFY_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
NOTIFY_RESTART = os.environ.get("NOTIFY_AUTOHEAL_RESTART", "1") != "0"; NOTIFY_GAVE_UP = os.environ.get("NOTIFY_AUTOHEAL_GAVE_UP", "1") != "0"
# 3.41.0: gli stessi avvisi automatici anche per email (server in mailer.py, destinatari qui o in Amministrazione › Notifiche).
NOTIFY_EMAIL = os.environ.get("NOTIFY_EMAIL", "").strip()
QUIET = os.environ.get("NOTIFY_QUIET_HOURS", "23:00-07:30").strip(); NQ_FILE = os.path.join(APP_DIR, "state", "notify_queue.json")
# Dalla 3.0 le stesse impostazioni si cambiano anche dalla scheda Amministrazione (/app/state/settings.json): quelle salvate lì
# hanno la precedenza, le variabili del template restano i valori iniziali.
SETTINGS_FILE = os.path.join(APP_DIR, "state", "settings.json")
def nset():
    try: s = json.load(open(SETTINGS_FILE)).get("notify", {})
    except (FileNotFoundError, ValueError): s = {}
    return {"chat": s.get("chat", NOTIFY_CHAT), "restart": s.get("restart", NOTIFY_RESTART), "gave_up": s.get("gave_up", NOTIFY_GAVE_UP), "quiet": s.get("quiet", QUIET),
            "services": s.get("services", True), "email": s.get("email", NOTIFY_EMAIL)}
def save_nset(v):
    try: d = json.load(open(SETTINGS_FILE))
    except (FileNotFoundError, ValueError): d = {}
    d["notify"] = v; os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True); json.dump(d, open(SETTINGS_FILE, "w"), indent=1, ensure_ascii=False)
def notify_chat(c): return nset()["chat"] or c.get("default_chat_id", "")
def in_quiet(now=None):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})", nset()["quiet"].strip())
    if not m: return False
    a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4]); now = now or datetime.datetime.now(); t = now.hour * 60 + now.minute
    return a <= t < b if a <= b else (t >= a or t < b)
def _nq():
    try: return json.load(open(NQ_FILE))
    except (FileNotFoundError, ValueError): return []
def notify_emails(): return MAIL.parse_recipients(nset().get("email", ""))[0] if MAIL.ready() else []
def notify_mail(text):
    """Copia per email di un avviso automatico. Subito anche nelle ore silenziose: la posta non suona di notte."""
    to = notify_emails()
    if to: MAIL.send_bg(to, MAIL.subject_for(text), text + "\n\n— iCloud Control", log=lambda m: print(m, flush=True))
def notify(c, text):
    notify_mail(text)
    chat = notify_chat(c)
    if not chat: return
    if in_quiet():
        q = (_nq() + [{"ts": time.time(), "text": text}])[-50:]; os.makedirs(os.path.dirname(NQ_FILE), exist_ok=True); json.dump(q, open(NQ_FILE, "w"), ensure_ascii=False)
    else: telegram(chat, text)
def notify_flush(c):
    q = _nq()
    if not q or in_quiet() or not notify_chat(c): return
    body = "\n\n".join(f"{datetime.datetime.fromtimestamp(x['ts']).strftime('%H:%M')} {x['text']}" for x in q)
    telegram(notify_chat(c), ("🌙 Avvisi della notte (iCloud Control):\n\n" + body)[:4000]); os.remove(NQ_FILE)
def cookie_name(c): return dexec(c, 'ls /config | grep -E "^[a-z0-9]+(com|it)$" | head -1')[1]
def auth_running(c): return dexec(c, "pgrep -f authenticate.exp >/dev/null")[0] == 0
def start_auth(c):
    ck = cookie_name(c)
    dexec(c, f"rm -f /config/{ck} /config/{ck}.session; mkdir -p /tmp/icloudpd; : > /tmp/icloudpd/expect_input.txt; chmod 666 /tmp/icloudpd/expect_input.txt; nohup /usr/bin/expect /opt/authenticate.exp >/tmp/icloudpd/reauth.log 2>&1 &")
def send_code(c, code): dexec(c, f"printf '%s\\n' '{code}' >> /tmp/icloudpd/expect_input.txt")

def utype(u): return u.get("type", "icloudpd")
def host_to_local(path):
    """Percorso dell'host → percorso dentro questo container, dai mount veri (vedi self_mounts)."""
    for host, local in self_mounts():
        if path == host or path.startswith(host + "/"): return local + path[len(host):]
    return path
def yaml_section_get(path, section, key, default=""):
    """Valore di `key` dentro la sezione di primo livello `section` di config.yaml (es. photos → sync_interval)."""
    cur = None
    try:
        for line in open(path):
            top = re.match(r"^([A-Za-z_]+):\s*$", line)
            if top: cur = top.group(1); continue
            m = re.match(r"\s+%s:\s*(.*?)\s*$" % re.escape(key), line)
            if m and cur == section: return m.group(1).strip().strip('"')
    except FileNotFoundError: pass
    return default
def every(sec):
    try: s = int(sec)
    except (TypeError, ValueError): return ""
    return _("ogni {a0} min", a0=s // 60) if s < 3600 else _("ogni {a0} h", a0=round(s / 3600, 1)).replace(".0 ", " ")
def yaml_get(path, key, default=""):
    try:
        for line in open(path):
            m = re.match(r"\s*%s:\s*(.*?)\s*$" % re.escape(key), line)
            if m: return m.group(1).strip().strip('"')
    except FileNotFoundError: pass
    return default
def yaml_set(path, key, value):
    lines = open(path).read().splitlines(); done = False
    for i, l in enumerate(lines):
        m = re.match(r"(\s*)%s:\s*" % re.escape(key), l)
        if m: lines[i] = f"{m.group(1)}{key}: {value}"; done = True; break
    if not done: lines.append(f"  {key}: {value}")
    open(path, "w").write("\n".join(lines) + "\n")
def drive_days(local_config):
    """Giorni alla scadenza del cookie di fiducia Apple (X-APPLE-WEBAUTH-HSA-TRUST, ~90 giorni, rinnovato dall'app finche' la sessione vive)."""
    d = os.path.join(local_config, "session_data")
    try: files = [os.path.join(d, f) for f in os.listdir(d) if not f.endswith(".session")]
    except FileNotFoundError: return ""
    for f in files:
        for line in open(f, errors="ignore"):
            m = re.match(r'Set-Cookie3: X-APPLE-WEBAUTH-HSA-TRUST=.*?expires="([^"]+)Z"', line)
            if m:
                exp = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                return str(int((exp - datetime.datetime.utcnow()).total_seconds() // 86400))
    return ""
_AUTH = {}
def d_auth_running(c, fresh=False):   # [i]: altrimenti pgrep trova anche la shell di sh -c (sempre «in corso», fino alla 3.32)
    hit = _AUTH.get(c)   # 3.35.1: tenuto 10 s (un docker exec costa 50 ms per persona a ogni pagina)
    if hit and not fresh and time.time() - hit[0] < 10: return hit[1]
    v = dexec(c, 'pgrep -f "[i]cloud --username" >/dev/null')[0] == 0; _AUTH[c] = (time.time(), v); return v
NEW_SESS = "/config/session_new"   # 3.35.4: accesso forzato in una cartella a parte; la sessione buona resta in uso finché Apple non accetta il codice
# 3.57.0: un solo accesso alla volta. Il 17/12/2026 due «Rinnova» ravvicinati hanno avviato due `icloud --username` sullo stesso
# container. La guardia è un comando a sé (3.57.1): nello stesso `sh -c` del lancio, pgrep trovava il testo del comando stesso
# e diceva sempre «già in corso». /tmp/2fa.lock si crea con mkdir (atomico: di due avvii insieme ne passa uno), vale 1 minuto
# e si toglie a fine comando; se `icloud --username` gira già, non parte niente.
D_AUTH_LOCK = "/tmp/2fa.lock"
D_AUTH_GUARD = (f'if pgrep -f "[i]cloud --username" >/dev/null; then echo GIA_IN_CORSO; exit 0; fi; '
                f'if [ -d {D_AUTH_LOCK} ] && [ -z "$(find {D_AUTH_LOCK} -maxdepth 0 -mmin -1 2>/dev/null)" ]; then rm -rf {D_AUTH_LOCK}; fi; '
                f'mkdir {D_AUTH_LOCK} 2>/dev/null || {{ echo GIA_IN_CORSO; exit 0; }}; echo PARTENZA')
D_AUTH_KILL = f'pkill -f "[i]cloud --username" 2>/dev/null; rm -rf /tmp/2fa.fifo {D_AUTH_LOCK}; true'
def d_start_auth(c, apple, force=False):
    """Avvia `icloud --username` nel container. False se ce n'è già uno in corso (3.57.0): non ne parte un secondo."""
    if not valid_apple(apple): raise ValueError("Apple ID non valido")   # 3.45.0: ultima difesa, i chiamanti lo controllano prima
    sd = NEW_SESS if force else "/config/session_data"
    prep = f"rm -rf {NEW_SESS}; " + (f"mkdir -p {NEW_SESS}; chown abc:users {NEW_SESS}; " if force else "")
    _AUTH.pop(c, None)
    if "GIA_IN_CORSO" in (dexec(c, D_AUTH_GUARD)[1] or ""): return False
    dexec(c, prep + "rm -f /tmp/2fa.fifo /tmp/2fa.log; mkfifo -m 666 /tmp/2fa.fifo; nohup sh -c 'exec 3<>/tmp/2fa.fifo; su-exec abc icloud"
             " --username=\"$1\" --session-directory=\"$2\" <&3 >/tmp/2fa.log 2>&1; echo EXIT=$? >>/tmp/2fa.log; rm -rf /tmp/2fa.fifo /tmp/2fa.lock' sh \"$1\" \"$2\""
             " >/dev/null 2>&1 &", args=(apple, sd))
    return True
def d_finish(c):
    """Dopo un codice accettato: se l'accesso era forzato, la sessione nuova prende il posto di quella vecchia (copia in session_data.bak)."""
    dexec(c, D_FINISH)
D_FINISH = f"ls {NEW_SESS}/* >/dev/null 2>&1 || exit 0; rm -rf /config/session_data.bak; cp -a /config/session_data /config/session_data.bak; cp -p {NEW_SESS}/* /config/session_data/; chown -R abc:users /config/session_data; rm -rf {NEW_SESS}"
KEYRING_FILE = "/config/python_keyring/keyring_pass.cfg"   # portachiavi in chiaro di icloudpy dentro iclouddr (XDG_DATA_HOME=/config)
KEYRING_SYSTEM = "icloudpy://icloud-password"
_PWTRY = {}
def d_set_password(c, apple, pw):
    """3.35.5: la persona ha cambiato la password dell'Apple ID. La nuova va nel portachiavi del container passando da stdin (mai
    sulla riga di comando, mai nei file o nei log di iCloud Control), poi parte un accesso forzato in session_new: se Apple chiede
    il codice la password è giusta (il codice arriva dopo il controllo della password); se la rifiuta torna quella di prima.
    Ritorna (stato, messaggio): "code" | "valid" | "error" | "running"."""
    if not pw or len(pw) > 256 or any(ch in pw for ch in "\r\n"): return "error", _("Password non valida")
    if not valid_apple(apple): return "error", _("Apple ID non valido: correggilo nelle impostazioni della persona")
    now = time.time(); t = _PWTRY[c] = [x for x in _PWTRY.get(c, []) if now - x < 600]
    if len(t) >= 5: return "error", _("Troppi tentativi: riprova fra qualche minuto")
    t.append(now)
    dexec(c, f'{D_AUTH_KILL}; [ -f {KEYRING_FILE} ] && cp -p {KEYRING_FILE} {KEYRING_FILE}.prev; true')
    py = f"import sys,keyring; keyring.set_password({KEYRING_SYSTEM!r}, sys.argv[1], sys.stdin.readline().rstrip(chr(10)))"
    r = subprocess.run(["docker", "exec", "-i", c, "su-exec", "abc", "python3", "-c", py, apple], input=pw + "\n", capture_output=True, text=True, timeout=60)
    restore = f'{D_AUTH_KILL}; rm -rf {NEW_SESS}; [ -f {KEYRING_FILE}.prev ] && mv -f {KEYRING_FILE}.prev {KEYRING_FILE}; true'
    if r.returncode != 0:
        dexec(c, restore); return "error", _("Non riesco a salvare la password nel container: {a0}", a0=(r.stderr or r.stdout)[-200:])
    if not d_start_auth(c, apple, force=True):
        dexec(c, restore); return "running", _("C'è già un accesso Apple in corso: aspetta un minuto e riprova")
    st, out = d_auth_outcome(c)
    if st == "unavailable":   # 3.57.0: Apple non ha guardato la password; la nuova resta salvata (non ancora verificata)
        dexec(c, f"rm -f {KEYRING_FILE}.prev")
        return "unavailable", _("Password salvata, ma Apple al momento rifiuta l'accesso (servizio non disponibile): non l'ha ancora verificata e non manda codici. Riprova «Rinnova accesso Apple» più tardi")
    if st in ("error", "password"):
        dexec(c, restore); return "error", _("Apple non ha accettato la password: resta quella di prima")
    if st == "running":
        return "running", _("Apple non ha ancora risposto: se arriva il codice a 6 cifre scrivilo in «Invia codice», altrimenti riprova")
    dexec(c, f"rm -f {KEYRING_FILE}.prev")
    if st == "valid":
        d_finish(c); sh(["docker", "restart", c], 120); return "valid", _("Password aggiornata: Apple l'ha accettata senza chiedere il codice")
    return "code", _("Password accettata da Apple: ora arriva il codice a 6 cifre sui dispositivi dell'Apple ID, scrivilo in «Invia codice»")
_FORCE = {}   # container → ora dell'ultimo «ancora valido»: un secondo rinnovo entro 2 minuti chiede comunque un codice nuovo
FORCE_S = 120
def d_force_wanted(c):
    t = _FORCE.pop(c, None); return bool(t and time.time() - t < FORCE_S)
def d_send_code(c, code): dexec(c, f"printf '%s\\n' '{code}' > /tmp/2fa.fifo")
# 3.57.0: Apple che rifiuta il SERVIZIO (503 all'avvio dell'accesso SRP, 16-17/12/2026 per Sofia) non è una password sbagliata.
# iclouddr ≥ 0.4.7 lo dice con «ICLOUDDR: Apple al momento rifiuta l'accesso» ed esce con 75; le immagini precedenti scrivono
# «Failed to initiate srp» o il codice 5xx, poi cancellano la password e restano ferme su «Enter iCloud password».
D_UNAVAILABLE = re.compile(r"ICLOUDDR: Apple al momento rifiuta|Failed to initiate srp|Service (Temporarily )?Unavailable|\(5\d\d\)|EXIT=75\b", re.I)
D_NEEDS_PASSWORD = re.compile(r"Enter iCloud password")
def d_auth_state(out):
    """Stato dal testo di /tmp/2fa.log (vedi d_auth_outcome); None se non c'è ancora un esito."""
    if re.search(r"-->|validation code|verification code|Two-(step|factor) authentication required", out, re.I): return "code"
    if D_UNAVAILABLE.search(out): return "unavailable"
    if D_NEEDS_PASSWORD.search(out): return "password"
    if re.search(r"Bad username or password|Failed to verify|RuntimeError", out): return "error"
    if "EXIT=" in out: return "valid" if "EXIT=0" in out else "error"
    return None
def d_auth_outcome(c, wait=30):
    """3.35.3: esito dei primi secondi di `icloud --username`. Se la sessione è ancora fidata il comando entra, esce con 0 in
    ~8 s e Apple NON manda alcun codice (prima la GUI, l'app e il bot dicevano comunque «Apple invia il codice»).
    "valid" = nessun codice da aspettare · "code" = Apple l'ha chiesto · "error" = rifiutato · "running" = ancora nessun esito ·
    3.57.0: "password" = nel container manca la password (il comando la chiede: si inserisce con d_set_password) ·
    "unavailable" = Apple rifiuta il servizio (503…): nessun codice, riprovare più tardi. In questi due casi il comando, che
    resterebbe fermo sul prompt della password, viene chiuso."""
    out = ""
    for _i in range(wait):
        time.sleep(1)
        out = ANSI.sub("", dexec(c, "tail -c 2000 /tmp/2fa.log 2>/dev/null")[1] or "")
        st = d_auth_state(out)
        if st in ("password", "unavailable"): dexec(c, D_AUTH_KILL); _AUTH.pop(c, None)
        if st: return st, out
    return "running", out
class _DMsg:
    """3.57.0: testi per gli esiti senza codice, tradotti al momento (GUI, app; il bot ha i suoi in bot.sh)."""
    def __getitem__(self, k):
        return {"running": _("c'è già un accesso Apple in corso: inserisci il codice se è arrivato, oppure aspetta un minuto e riprova"),
                "password": _("nel container manca la password dell'Apple ID e Apple la chiede prima di mandare il codice. Inseriscila con «Aggiorna password» (Profilo e amministrazione): subito dopo arriva il codice"),
                "unavailable": _("Apple al momento rifiuta l'accesso (servizio non disponibile): non è un problema di password e non arriva nessun codice. La password salvata resta com'è: riprova più tardi")}[k]
D_MSG = _DMsg()
def d_valid_msg(u, again):
    """Testo per «sessione ancora valida»: con la data di scadenza del cookie di fiducia, se si legge, e come rinnovare comunque
    (again = nome del pulsante). Apple rifiuta il rinnovo della fiducia senza codice (trust_session → 403, provato il 30/11/2026)."""
    _FORCE[u["container"]] = time.time()
    return _d_valid_text(u) + ". " + _("Per rinnovarlo comunque (codice nuovo, la scadenza riparte da oggi) premi di nuovo «{a0}» entro 2 minuti.", a0=again)
FORCE_DAYS = 14   # 3.35.6: sotto questa soglia il primo «Rinnova» chiede subito il codice (iclouddr prova da solo il rinnovo senza codice a 14 giorni, Apple può rifiutarlo)
def d_days(u):
    try:
        return int(drive_days(host_to_local(mounts(inspect(u["container"], fresh=True) or {}).get("/config", ""))))
    except (TypeError, ValueError, KeyError):
        return None
def d_force(u):
    """Accesso forzato (codice nuovo) se richiesto col secondo tocco o se la fiducia scade fra FORCE_DAYS giorni o meno."""
    d = d_days(u); return d_force_wanted(u["container"]) or (d is not None and d <= FORCE_DAYS)
def _d_valid_text(u):
    d = d_days(u)
    when = (datetime.date.today() + datetime.timedelta(days=d)).strftime("%d/%m/%Y") if d is not None else ""
    return (_("Accesso Apple ancora valido fino al {a0} ({a1} giorni): Apple non chiede il codice, non serve fare nulla", a0=when, a1=d) if when
            else _("Accesso Apple ancora valido: Apple non chiede il codice, non serve fare nulla"))

# ---- log e giri di sincronizzazione
ANSI = re.compile(r"\x1b\[[0-9;]*m"); TS = re.compile(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")
NOISE = re.compile(r"ObjectNotFoundException|Could not find document|File not found in iCloud Drive|not found on server\. Skipping")   # errori innocui ripetuti a ogni giro
CYCLES = (("Drive", "Syncing drive...", "Drive synced"), ("Foto", "Syncing photos...", "Photos synced"))   # righe di inizio/fine giro di mandarons/icloud-drive
def log_ts(line):
    m = TS.match(line)
    return datetime.datetime.strptime(m.group(1).replace("T", " "), "%Y-%m-%d %H:%M:%S") if m else None
def ago(t):
    if not t: return ""
    m = int((datetime.datetime.now() - t).total_seconds() // 60)
    return _("adesso") if m < 1 else _("{a0} min fa", a0=m) if m < 120 else _("{a0} h {a1} min fa", a0=m // 60, a1=f"{m % 60:02d}") if m < 2880 else _("{a0} giorni fa", a0=m // 1440)
def container_logs(c, n=300):
    rc, out, err = sh(["docker", "logs", "--tail", int(n), c], 60, merge=True)
    return [ANSI.sub("", l) for l in (out or err).splitlines()]
def last_activity(c):
    for l in reversed(container_logs(c, 20)):
        t = log_ts(l)
        if t: return t
    return None
# I log dei container iclouddr arrivano a 50 MB (decine di migliaia di avvisi «file già scaricato» al giorno): docker logs li rilegge
# tutti a ogni chiamata. Una sola lettura filtrata per container, tenuta 15 s (le azioni rapide la invalidano).
DRIVE_PAT = "|".join(re.escape(x) for _, a, b in CYCLES for x in (a, b)) + "|Downloading|completed|2FA|Retrying login"
_log_cache = {}
def drive_log_lines(c):
    hit = _log_cache.get(c); now = time.time()
    if hit and now - hit[0] < 15: return hit[1]
    # 3.35.1: dopo la prima lettura (72 ore, ~250 ms) si chiedono a Docker solo le righe nuove dall'ultima volta
    inc = bool(hit and now - hit[0] < 3600)
    rc, out, _ = sh_grep(["docker", "logs", "--since", int(hit[0]) - 2 if inc else "72h", c], DRIVE_PAT, 60)
    new = ANSI.sub("", out).splitlines()
    if inc and rc == 0:
        recent = set(hit[1][-300:]); lines = hit[1] + [l for l in new if l not in recent]
        cut = datetime.datetime.now() - datetime.timedelta(hours=72)
        lines = [l for l in lines if (log_ts(l) or cut) >= cut]
    else: lines = new
    _log_cache[c] = (now, lines); return lines
def sync_cycles(c, interval):
    """Per ogni giro (Drive, Foto): in corso da quando, fine e durata dell'ultimo completo, e se sembra bloccato
    (in corso da più del doppio dell'ultimo giro completo, minimo un'ora)."""
    out = "\n".join(drive_log_lines(c))
    res = []
    for kind, start, end in CYCLES:
        since = last = None
        for l in out.splitlines():
            t = log_ts(l)
            if not t: continue
            if start in l: since = t
            elif end in l and since: last = (since, t); since = None
        if not (since or last): continue
        dur = int((last[1] - last[0]).total_seconds() // 60) if last else None
        running = int((datetime.datetime.now() - since).total_seconds() // 60) if since else None
        stalled = running is not None and running > max(60, 2 * (dur or 0))
        res.append({"kind": kind, "running_min": running, "since": since.strftime("%H:%M") if since else "", "last_end": ago(last[1]) if last else "",
                    "last_min": dur, "stalled": stalled})
    return res

# 3.56.0: spazio occupato nel cloud (Simone il 16/12/2026: «integra in icloud control lo stato di occupazione dei vari servizi
# icloud drive, gdrive, onedrive»). Lo legge iclouddr ≥ 0.4.6 e lo scrive in pim-status.json: «spazio» (piano iCloud, con la
# sessione Apple, una volta al giorno) e accounts[id]["spazio"] (Google e OneDrive via OAuth, posta IMAP; ogni 6 ore).
SPACE_NAMES = {"icloud": "iCloud", "google": "Google", "onedrive": "OneDrive", "posta": "Posta"}
SPACE_PARTS = {"photos": ("Foto e video", "var(--c2)"), "docs": ("iCloud Drive e documenti", "var(--c1)"), "backup": ("Backup", "var(--c7)"),
               "mail": ("Posta", "var(--c3)"), "messages": ("Messaggi", "var(--c6)"), "drive": ("Google Drive", "var(--c1)"),
               "gmail_foto": ("Gmail e Google Foto", "var(--c4)"), "onedrive": ("OneDrive", "var(--c1)"), "cestino": ("Cestino", "#aeaeb2")}
SPACE_FAMILY = "#8e8e93"
def space_level(sp):
    """«bad» pieno o dal 95%, «warn» quasi pieno (anche per il servizio stesso) o dall'85%, altrimenti «ok»."""
    tot, used = sp.get("totale") or 0, sp.get("usato") or 0
    pct = 100 * used / tot if tot else 0
    if sp.get("pieno") or pct >= 95: return "bad"
    if sp.get("quasi_pieno") or pct >= 85: return "warn"
    return "ok"
def space_items(ps, accs):
    """(chiave, etichetta, email, spazio) di una persona: prima il piano iCloud, poi gli account collegati con lo spazio letto."""
    out = []
    sp = (ps or {}).get("spazio")
    if sp and sp.get("totale"): out.append(("icloud", "iCloud", "", sp))
    st = (ps or {}).get("accounts") or {}
    for a in accs:
        x = (st.get(a.get("id")) or {}).get("spazio") or {}
        if x.get("totale") and not x.get("nd"): out.append((a["id"], a.get("label") or SPACE_NAMES.get(x.get("servizio"), ""), a.get("email") or "", x))
    return out
def cloud_rows(person, ps, accs, pim_on=True):
    """Righe «Spazio nel cloud» della scheda: nome, usato/totale, percentuale, livello, segmenti (nome, byte, colore), dettagli per la (i)."""
    rows = []
    for key, lab, email, sp in space_items(ps, accs):
        tot, used = sp["totale"], sp.get("usato") or 0
        srv = sp.get("servizio") or ""
        parts = [(_(SPACE_PARTS.get(t.get("chiave"), (t.get("nome") or t.get("chiave") or "", "var(--c5)"))[0]), t["byte"],
                  SPACE_PARTS.get(t.get("chiave"), ("", "var(--c5)"))[1]) for t in sp.get("per_tipo") or [] if t.get("byte")]
        fam = sp.get("famiglia") or {}
        if fam.get("byte"): parts.append((_("Altri della famiglia"), fam["byte"], SPACE_FAMILY))
        if not parts: parts = [(SPACE_NAMES.get(srv, lab), used, "var(--c1)")]
        free = max(tot - max(used, sum(b for _n, b, _c in parts)), 0)
        det = [_("{a0} usati su {a1} ({a2}%), liberi {a3}.", a0=_fmt_size(used), a1=_fmt_size(tot), a2=round(100 * used / tot), a3=_fmt_size(free))]
        if srv == "icloud" and fam.get("membri"):
            names, seen = [f"{person} {_fmt_size(sum(t['byte'] for t in sp.get('per_tipo') or []))}"], {person}
            for mb in fam["membri"]:   # 3.56.1: la stessa persona può avere più ID Apple nel piano (Daniela: personale e di lavoro)
                nm = mb["nome"] or "—"
                names.append(f"{_('{a0} (altro ID Apple)', a0=nm) if nm in seen else nm} {_fmt_size(mb['byte'])}"); seen.add(nm)
            det.append(_("Piano iCloud+ condiviso in famiglia: {a0}.", a0=" · ".join(names)))
        elif srv == "google": det.append(_("Lo spazio di Google è uno solo per Gmail, Google Drive e Google Foto: quando è pieno non arrivano più email."))
        det.append(" · ".join(f"{n} {_fmt_size(b)}" for n, b, _c in parts) + ".")
        if sp.get("when"): det.append(_("Letto {a0}.", a0=ago(datetime.datetime.fromtimestamp(sp["when"]))))
        err = ((ps or {}).get("accounts") or {}).get(key, {}).get("spazio_errore") if key != "icloud" else ""
        if err: det.append(_("Ultima lettura non riuscita: {a0}", a0=re.sub(r"^\w+: ", "", err).strip()[:200]))
        rows.append({"key": key, "name": lab, "sub": SPACE_NAMES.get(srv, "") if SPACE_NAMES.get(srv, "") not in lab else "", "email": email,
                     "used": used, "total": tot, "pct": round(100 * used / tot), "level": space_level(sp), "parts": parts, "free": free, "info": " ".join(det)})
    if pim_on and not (ps or {}).get("spazio"):   # iCloud non ancora letto (iclouddr < 0.4.6 o sessione Apple scaduta)
        rows.insert(0, {"key": "icloud", "name": "iCloud", "sub": "", "total": 0, "parts": [], "info": "",
                        "note": _("si legge al prossimo giro di note e promemoria") if (ps or {}).get("ok") is not False else _("non letto: serve la sessione Apple valida")})
    return rows
def user_view(name, u):
    if utype(u) == "iclouddrive": return drive_view(name, u)
    return photos_view(name, u)
def apple_ko(local):
    """3.57.0: /config/accesso-apple.json di iclouddr ≥ 0.4.7, presente finché Apple rifiuta il servizio all'accesso (503…):
    da quando, ultimo e prossimo tentativo (l'attesa cresce da 30 minuti a 6 ore), codice HTTP. None se Apple risponde."""
    try:
        d = json.load(open(os.path.join(local, "accesso-apple.json")))
        f = lambda t: datetime.datetime.fromtimestamp(float(t)).strftime("%d/%m %H:%M") if t else ""
        return {"dal": f(d["dal"]), "ultimo": f(d.get("ultimo")), "prossimo": f(d.get("prossimo")),
                "tentativi": int(d.get("tentativi") or 0), "codice": d.get("codice") or ""}
    except (FileNotFoundError, ValueError, TypeError, KeyError, OSError):
        return None
def session_mark(local):
    """3.58.0: impronta del trust token della sessione Apple, calcolata come session_mark() di iclouddr (pim.py): 8 cifre dello SHA-256."""
    import glob, hashlib
    for f in sorted(glob.glob(os.path.join(local, "session_data", "*.session"))):
        try: t = json.load(open(f)).get("trust_token")
        except (OSError, ValueError, AttributeError): continue
        if t: return hashlib.sha256(str(t).encode()).hexdigest()[:8]
    return None
def session_expired(local, ps):
    """3.58.0: il modulo PIM ha trovato la sessione Apple scaduta e da allora non è stata rinnovata (stessa impronta).
    I giorni del cookie di fiducia possono restare molti anche quando Apple non accetta più la sessione (Sofia, 17/12/2026)."""
    return bool(ps and ps.get("sessione_scaduta") and ps.get("sessione") and ps.get("sessione") == session_mark(local))
# 3.58.0: campanelle di stato. Livelli dal meno al più grave: spento, in attesa, a posto, in corso, avviso, errore.
LV_ORDER = ("off", "pause", "wait", "ok", "run", "warn", "bad")   # 3.63.0: «pause», drive messo in pausa
def lv_worst(levels):
    levels = [l for l in levels if l]
    return max(levels, key=LV_ORDER.index) if levels else "off"
def lv_service(sv):
    """Livello di un servizio della scheda (riga con on/err/warn/running/waiting)."""
    if not sv.get("on"): return "off"
    if sv.get("paused"): return "pause"   # 3.63.0: in pausa per scelta, non è un problema
    if sv.get("err"): return "bad"
    if sv.get("warn"): return "warn"
    if sv.get("running"): return "run"
    if sv.get("waiting"): return "wait"
    return "ok"
def lv_session(v):
    """Livello e testo della sessione Apple (2FA) di un container iclouddr."""
    pl = v.get("label", "")
    if v.get("auth"): return "run", _("Accesso Apple in corso: il codice a 6 cifre arriva sui dispositivi di {a0}", a0=pl)
    ko = v.get("apple_ko")
    if ko: return "bad", _("Dal {a0} Apple rifiuta l'accesso (errore {a1}): iclouddr riprova da solo, il prossimo tentativo verso il {a2}. Non è un problema di password.", a0=ko["dal"], a1=ko["codice"] or "HTTP", a2=ko["prossimo"] or "—")
    if v.get("session_expired"): return "bad", _("Apple non accetta più la sessione di {a0}: premi «Rinnova accesso Apple» (servono la password dell'Apple ID e il codice a 6 cifre)", a0=pl)
    try: d = int(v.get("days"))
    except (TypeError, ValueError): return "wait", _("Scadenza della sessione Apple non ancora nota")
    if d < 0: return "bad", _("Sessione Apple scaduta: premi «Rinnova accesso Apple»")
    if d <= 14: return "warn", _("La sessione Apple scade fra {a0} giorni: rinnovala con «Rinnova accesso Apple»", a0=d)
    return "ok", _("Sessione Apple valida ancora {a0} giorni", a0=d)
def lv_account(a):
    """Livello e testo di un account collegato (Profilo e amministrazione)."""
    if a.get("running"): return "run", _("Giro in corso da {a0}", a0=a["running"])
    if a.get("relinked"): return "wait", _("Collegato di nuovo: in attesa del primo giro")
    if a.get("error"): return "bad", a["error"]
    if a.get("warn"): return "warn", _("{a0} file troppo grandi da scaricare da Google Drive", a0=a["warn"])
    if not any(a.get(k) for k in ("mail", "calendar", "contacts", "ics", "drive", "onenote")): return "off", _("Nessun servizio attivo")
    if a.get("st"): return "ok", _("Tutto in ordine")
    return "wait", _("In attesa del primo giro")
# 3.63.0: «metti un selettore per mettere in pausa la sync dei drive». iclouddr ≥ 0.4.8 legge /config/pausa.json
# {"icloud": <da quando>, "accounts": {"<id>": <da quando>}} e salta i giri di iCloud Drive o del Drive dell'account
# (Google Drive, OneDrive). Foto, posta, calendari, contatti, note e OneNote continuano.
PAUSA_MIN = (0, 4, 8)
def pausa_load(local):
    try: d = json.load(open(os.path.join(local, "pausa.json")))
    except (OSError, ValueError): d = {}
    if not isinstance(d, dict): d = {}
    acc = d.get("accounts") if isinstance(d.get("accounts"), dict) else {}
    try: ic = float(d.get("icloud") or 0)
    except (TypeError, ValueError): ic = 0
    return {"icloud": ic, "accounts": {k: float(v) for k, v in acc.items() if isinstance(v, (int, float)) and v}}
def pausa_set(local, key, on):
    """Mette in pausa (on) o riprende iCloud Drive (key "icloud") o il Drive dell'account key. Tiene la data della prima pausa."""
    d = pausa_load(local); now = time.time()
    if key == "icloud": d["icloud"] = (d["icloud"] or now) if on else 0
    elif on: d["accounts"][key] = d["accounts"].get(key) or now
    else: d["accounts"].pop(key, None)
    p = os.path.join(local, "pausa.json"); tmp = p + ".tmp"
    with open(tmp, "w") as f: json.dump(d, f)
    os.chmod(tmp, 0o644)
    try: os.chown(tmp, 99, 100)
    except OSError: pass
    os.replace(tmp, p); return d
def image_version(image):
    """(0, 4, 8) da «ghcr.io/sidimam/iclouddr:0.4.8»; None per latest, un digest o un tag che non è una versione."""
    m = re.search(r":v?(\d+)\.(\d+)\.(\d+)(?:@|$)", image or "")
    return tuple(int(x) for x in m.groups()) if m else None
def can_pause(image):
    if not (image or "").startswith("ghcr.io/sidimam/iclouddr"): return False
    ver = image_version(image); return ver is None or ver >= PAUSA_MIN
def pausa_txt(ts):
    return _("In pausa dal {a0}: la sincronizzazione riprende quando togli la pausa", a0=datetime.datetime.fromtimestamp(ts).strftime("%d/%m %H:%M"))
def drive_view(name, u):
    c = u["container"]; info = inspect(c); v = {"name": name, "type": "iclouddrive", "label": u.get("label", name), "container": c, "chat_id": u.get("chat_id", ""), "exists": info is not None, "apple_id": u.get("apple_id", "")}
    if not info: return v
    m = mounts(info); conf_host = m.get("/config", ""); local = host_to_local(conf_host); y = os.path.join(local, "config.yaml")
    ports = info.get("HostConfig", {}).get("PortBindings", {}).get("8080/tcp") or []
    v.update(apple_id=yaml_get(y, "username", u.get("apple_id", "")), sync_interval=yaml_get(y, "sync_interval", ""), remove_obsolete=yaml_get(y, "remove_obsolete", "false"),
             drive_host=m.get("/icloud/drive", ""), config_host=conf_host, running=info["State"]["Running"], health=info["State"].get("Health", {}).get("Status", ""), image=info["Config"]["Image"],
             webui_port=(ports[0].get("HostPort") if ports else ""), days=drive_days(local))
    v["apple_ko"] = apple_ko(local)
    v["can_pause"] = can_pause(v.get("image")); v["pausa"] = pausa_load(local) if v["can_pause"] else {"icloud": 0, "accounts": {}}
    if v["running"]:
        v["auth"] = d_auth_running(c)
        last = next((l for l in reversed(drive_log_lines(c)) if re.search("Downloading|completed|2FA|Retrying login|Syncing drive", l)), "")
        v["last"] = re.sub(r"^.*?:: (INFO|WARNING|ERROR) :: \S+ :: \S+ :: \d+ :: ", "", last)[:140]
        v["cycles"] = sync_cycles(c, v["sync_interval"]); t = last_activity(c); v["activity"] = ago(t)
        # nessuna riga di log da più di due intervalli di sincronizzazione (+10 min) e nessun giro in corso: anche questo è un blocco
        quiet = t and (datetime.datetime.now() - t).total_seconds() > 2 * int(v["sync_interval"] or 1800) + 600
        v["stalled"] = any(x["stalled"] for x in v["cycles"]) or bool(quiet and not any(x["running_min"] is not None for x in v["cycles"]))
    v["autoheal"] = ah_view(c); v["autoheal_on"] = AH_ON
    try:   # modulo PIM dell'immagine sidimam/iclouddr: stato dell'ultimo giro (note, promemoria)
        ps = json.load(open(os.path.join(local, "pim-status.json")))
        v["pim"] = {"ok": ps.get("ok"), "when": ago(datetime.datetime.fromtimestamp(ps.get("finished") or ps.get("started"))),
                    "seconds": ps.get("seconds"), "note": (ps.get("note") or {}).get("note"), "protette": (ps.get("note") or {}).get("protette"),
                    "promemoria": (ps.get("promemoria") or {}).get("promemoria"), "liste": (ps.get("promemoria") or {}).get("liste"),
                    "error": ps.get("error"), "dest": m.get("/icloud/pim", "")}
        v["session_expired"] = session_expired(local, ps)
    except (FileNotFoundError, ValueError, TypeError): v["pim"] = None
    # «Cosa scarica»: una riga per servizio iCloud, attivo o no, con cartella, frequenza e ultimo giro.
    cyc = {x["kind"]: x for x in v.get("cycles") or []}
    def cyc_txt(kind):
        g = cyc.get(kind)
        if not g: return ""
        if g["running_min"] is not None: return _("in corso da {a0} min", a0=g["running_min"])
        return _("ultimo giro {a0}", a0=g["last_end"])
    photo_paths = [src for dst, src in sorted(m.items()) if dst.startswith("/icloud/photos")]
    pim = v["pim"]; pim_on = "/icloud/pim" in m
    # 3.31.0: icona e nome di ogni servizio portano alla sua sezione, già filtrata sulla persona (e sull'account)
    L = v["label"]
    def go(path, acc_folder=None):
        q = {"person": L}
        if acc_folder: q["acct"] = f"{L}/{acc_folder}"
        return path + "?" + urllib.parse.urlencode(q)
    pz = v.get("pausa") or {"icloud": 0, "accounts": {}}
    svc = [{"name": "iCloud Drive", "icon": "folder", "badge": "b-blue", "on": True, "paths": [m.get("/icloud/drive", "")], "href": go("/files"),
            "freq": every(v.get("sync_interval")), "last": cyc_txt("Drive"), "running": (cyc.get("Drive") or {}).get("running_min") is not None, "warn": bool(v.get("stalled")) and not pz["icloud"],
            "info": pausa_txt(pz["icloud"]) if pz["icloud"] else _("tutto il Drive: Scrivania, Documenti, Download e cartelle delle app"),
            "pause_key": "icloud" if v.get("can_pause") else "", "paused": pz["icloud"]},
           {"name": _("Foto"), "icon": "photo", "badge": "b-orange", "on": bool(photo_paths), "paths": photo_paths, "href": go("/photos"),
            "freq": every(yaml_section_get(y, "photos", "sync_interval")) if photo_paths else "", "last": cyc_txt("Foto"), "running": (cyc.get("Foto") or {}).get("running_min") is not None,
            "info": "" if photo_paths else _("non attivo")}]
    note_dir = (m.get("/icloud/pim", "") + "/Note") if pim_on else ""
    svc += [{"name": _("Note"), "icon": "doc", "badge": "b-orange", "on": bool(pim_on and pim), "paths": [note_dir] if pim_on else [], "href": go("/notes"),
             "freq": every(env_of(info).get("PIM_INTERVAL", "86400")) if pim_on else "", "last": _("ultimo giro {a0}", a0=pim["when"]) if pim else "",
             "info": (_("{a0} note", a0=pim["note"]) if pim and pim.get("ok") else (pim or {}).get("error") or "") if pim_on else _("non attivo: serve l'immagine sidimam/iclouddr"),
             "err": bool(pim and not pim.get("ok"))},
            {"name": _("Promemoria"), "icon": "check", "badge": "b-red", "on": bool(pim_on and pim), "paths": [m.get("/icloud/pim", "") + "/Promemoria"] if pim_on else [], "href": go("/reminders"),
             "freq": every(env_of(info).get("PIM_INTERVAL", "86400")) if pim_on else "", "last": _("ultimo giro {a0}", a0=pim["when"]) if pim else "",
             "info": (_("{a0} promemoria in {a1} liste", a0=pim["promemoria"], a1=pim["liste"]) if pim and pim.get("ok") else "") if pim_on else _("non attivo: serve l'immagine sidimam/iclouddr"),
             "err": bool(pim and not pim.get("ok"))}]
    # account collegati e loro stato
    accs = acc_load(u) if pim_on or "/icloud/persona" in m else []
    st_acc = {}
    try: st_acc = json.load(open(os.path.join(local, "pim-status.json"))).get("accounts", {})
    except (FileNotFoundError, ValueError): pass
    person = m.get("/icloud/persona", "")
    v["can_accounts"] = bool(env_of(info) and info["Config"]["Image"].startswith("ghcr.io/sidimam/iclouddr") and (person or pim_on))
    v["person_dir"] = person
    v["accounts"] = []
    for a in accs:
        stt, relinked = OL.fresh_status(a, st_acc.get(a["id"], {}))
        v["accounts"].append({**{k: a.get(k) for k in ("id", "type", "label", "email", "mail", "calendar", "contacts", "ics", "exclude", "imap_host", "imap_port",
                                                        "drive", "onenote", "caldav", "carddav")},
                              "has_pw": bool(a.get("password")), "type_name": ACC_TYPES.get(a.get("type"), a.get("type")), "oauth": _oauth_view(a, stt),
                              "folder": acc_folder(a), "dir": (person + "/" + acc_folder(a)) if person else stt.get("dir", ""), "st": stt, "error": stt.get("error"), "relinked": relinked,
                              "warn": ((stt.get("drive") or {}).get("troppo_grandi") or len((stt.get("drive") or {}).get("avvisi") or [])) if a.get("drive") else 0,   # 3.50.0
                              "running": (ago(datetime.datetime.fromtimestamp(stt["running"]["since"])) if stt.get("running") else "")})
    def svc_err(a, key):
        """Errore del solo servizio key (mail/calendar/contacts) con iclouddr ≥ 0.2.13, altrimenti quello dell'account."""
        if a.get("running"): return ""
        errs = a["st"].get("errors")
        e = (errs.get(key) or errs.get("account") or "") if isinstance(errs, dict) else (a.get("error") or "")
        e = re.sub(r"^\w+Error: ", "", e).replace("channel c: ", ""); e = re.sub(r"(IMAP warning: [^.]*?(?= IMAP warning| Error:|$)\s*)+", "", e).replace("Error: ", "")
        return e.strip()[:200]
    def _count_now(a, key):
        if key != "mail" or not a.get("dir"): return ""
        n = 0
        for dp, _d, fs in os.walk(host_to_local(a["dir"] + "/Posta")):
            if dp.endswith(("/cur", "/new")): n += len(fs)
        return " · " + _("{a0} messaggi finora", a0=n) if n else ""
    def agg(key, flag, unit_key, unit_fmt):
        rows = [a for a in v["accounts"] if a.get(flag) or (key == "calendar" and a.get("ics"))]
        if not rows: return False, [], "", _("non ancora attivo: aggiungi un account qui sotto")
        parts = []; last = 0
        for a in rows:
            r = a["st"].get(key) or {}
            if a.get("running") and not r: parts.append(f'{a["label"]}: ' + _("prima copia in corso da {a0}", a0=a["running"].replace(_("fa"), "").strip()) + _count_now(a, key))
            elif a["error"] and not r: parts.append(f'{a["label"]}: ' + _("errore"))
            elif r: parts.append(f'{a["label"]}: ' + unit_fmt(r) + ((" · " + _("ultimo giro non riuscito: {a0}", a0=svc_err(a, key))) if svc_err(a, key) else "")); last = max(last, r.get("when") or 0)
            else: parts.append(f'{a["label"]}: ' + _("in attesa del primo giro"))
        return True, [a["dir"] + "/" + unit_key for a in rows if a["dir"]], (_("ultimo giro {a0}", a0=ago(datetime.datetime.fromtimestamp(last))) if last else ""), " · ".join(parts)
    for key, flag, folder, name, icon_, badge, freq, fmt in (
            ("mail", "mail", "Posta", _("Posta"), "send", "b-blue", env_of(info).get("PIM_MAIL_INTERVAL", "900"), lambda r: _("{a0} messaggi", a0=r.get("messaggi", 0))),
            ("calendar", "calendar", "Calendario", _("Calendario"), "doc", "b-red", env_of(info).get("PIM_DAV_INTERVAL", "3600"), lambda r: _("{a0} eventi", a0=r.get("eventi", 0)) + (f' + {r["link_ics"]} ICS' if r.get("link_ics") else "")),
            ("contacts", "contacts", "Contatti", _("Contatti"), "users", "b-gray", env_of(info).get("PIM_CONTACTS_INTERVAL", "86400"), lambda r: _("{a0} contatti", a0=r.get("contatti", 0)))):
        on, paths, last, txt = agg(key, flag, folder, fmt)
        svc.append({"name": name, "icon": icon_, "badge": badge, "on": on, "paths": paths, "freq": every(freq) if on else "", "last": last, "info": txt,
                    "href": go({"mail": "/mail", "calendar": "/calendar", "contacts": "/contacts"}[key]),
                    "err": any(svc_err(a, key) for a in v["accounts"] if a.get(flag) or (key == "calendar" and a.get("ics")))})
    v["services"] = svc
    # 3.16: vista «pannello iCloud» → Account › servizio › percorso. Apple = iCloud Drive, Foto, Note, Promemoria del container
    # più posta/calendari/contatti dell'account iCloud; ogni altro account (Gmail, Outlook, IMAP) ha i suoi servizi e percorsi.
    def acc_rows(a):
        rows = []
        for key, flag, sub, name_, icon_, badge, unit in (("mail", "mail", "Posta", _("Posta"), "send", "b-blue", lambda r: _("{a0} messaggi", a0=r.get("messaggi", 0))),
                                                         ("calendar", "calendar", "Calendario", _("Calendario"), "doc", "b-red", lambda r: _("{a0} eventi", a0=r.get("eventi", 0))),
                                                         ("contacts", "contacts", "Contatti", _("Contatti"), "users", "b-gray", lambda r: _("{a0} contatti", a0=r.get("contatti", 0))),
                                                         ("drive", "drive", "Google Drive" if a.get("type") == "gmail" else "One Drive", "Google Drive" if a.get("type") == "gmail" else "One Drive", "folder", "b-blue", lambda r: _("{a0} file", a0=r.get("file", 0))),
                                                         ("onenote", "onenote", "One Drive/OneNote", "OneNote", "doc", "b-indigo", lambda r: _("{a0} pagine", a0=r.get("pagine", 0)))):
            if key in ("drive", "onenote") and not (a.get("oauth") or {}).get("on"): continue   # 3.46.0: solo con OAuth
            on = bool(a.get(flag) or (key == "calendar" and a.get("ics"))); r = a["st"].get(key) or {}
            se = svc_err(a, key) if on else ""
            info = (_("prima copia in corso da {a0}", a0=a["running"].replace(_("fa"), "").strip()) if a.get("running") and not r else
                    se if se and not r else (unit(r) + (" · " + _("ultimo giro non riuscito: {a0}", a0=se) if se else "") + (" · " + _("{a0} troppo grandi, vedi Avvisi", a0=r.get("troppo_grandi") or len(r["avvisi"])) if key == "drive" and r.get("avvisi") and not se else "")) if r else _("in attesa del primo giro") if on else _("non attivo"))
            rows.append({"name": name_, "icon": icon_, "badge": badge, "on": on, "paths": [a["dir"] + "/" + sub] if a.get("dir") and on else [],
                         "last": _("ultimo giro {a0}", a0=ago(datetime.datetime.fromtimestamp(r["when"]))) if r.get("when") else "", "info": info,
                         "freq": every(env_of(info_ct).get(*{"mail": ("PIM_MAIL_INTERVAL", "900"), "contacts": ("PIM_CONTACTS_INTERVAL", "86400"), "drive": ("PIM_DRIVE_INTERVAL", "3600"), "onenote": ("PIM_DRIVE_INTERVAL", "3600")}.get(key, ("PIM_DAV_INTERVAL", "3600")))) if on else "",
                         "href": go({"mail": "/mail", "calendar": "/calendar", "contacts": "/contacts", "drive": "/files", "onenote": "/files"}[key], a.get("folder")),
                         "err": bool(se), "warn": bool(key == "drive" and on and r.get("avvisi") and not se),
                         "running": bool(on and a.get("running") and not r), "waiting": bool(on and not r and not a.get("running") and not se)})
            if key == "drive" and on and v.get("can_pause"):   # 3.63.0
                pt = pz["accounts"].get(a["id"]) or 0
                rows[-1].update(pause_key=a["id"], paused=pt)
                if pt: rows[-1]["info"] = pausa_txt(pt)
        return rows
    info_ct = info; groups = []
    icl = [a for a in v["accounts"] if a.get("type") == "icloud"]
    groups.append({"kind": "apple", "title": "Apple · iCloud", "email": v.get("apple_id") or (icl[0]["email"] if icl else ""), "badge": "b-gray", "icon": "cloud",
                   "rows": svc[:4] + [r for a in icl[:1] for r in acc_rows(a)], "acc": icl[0] if icl else None})
    for a in v["accounts"]:
        if a in icl[:1]: continue
        groups.append({"kind": a.get("type"), "title": a.get("type_name") if a.get("type") != "icloud" else "Apple · iCloud", "email": a.get("email"),
                       "badge": {"gmail": "b-red", "outlook": "b-blue"}.get(a.get("type"), "b-teal"), "icon": "send", "rows": acc_rows(a), "acc": a})
    # 3.58.0: campanella per servizio, per account e per la sessione Apple. Con la sessione Apple non valida Drive, Foto, note e
    # promemoria sono fermi anche se il loro ultimo giro era riuscito.
    v["sess_lv"], v["sess_txt"] = lv_session(v)
    v["parcel"] = parcel_view(v["label"])
    for g in groups:
        for r in g["rows"]:
            r["lv"] = lv_service(r); r["lv_txt"] = " · ".join(x for x in (r.get("info"), r.get("last")) if x) or (_("Attivo") if r["on"] else _("Non attivo"))   # 3.59.2: mai vuoto
            if r["lv"] == "pause": r["lv_txt"] = pausa_txt(r["paused"])
            if any(r is x for x in svc[:4]) and r["on"] and v["sess_lv"] == "bad": r["lv"], r["lv_txt"] = "bad", v["sess_txt"]
        g["lv"] = lv_worst([r["lv"] for r in g["rows"]])
        bad = [f'{r["name"]}: {r["lv_txt"]}' for r in g["rows"] if r["lv"] in ("bad", "warn")]
        g["lv_txt"] = "\n".join(bad) if bad else (_("Tutto in ordine") if g["lv"] in ("ok", "run", "wait") else _("Nessun servizio attivo"))
    for a in v["accounts"]: a["lv"], a["lv_txt"] = lv_account(a)
    v["acct_lv"] = lv_worst([a["lv"] for a in v["accounts"]])
    v["acct_txt"] = "\n".join(f'{a["label"]}: {a["lv_txt"]}' for a in v["accounts"] if a["lv"] in ("bad", "warn")) or _("Tutto in ordine")
    v["acct_groups"] = groups
    libs = immich_cfg().get("libs") or {}
    v["photo_libs"] = [{"host": src, "label": os.path.basename(src.rstrip("/")), "key": bool((libs.get(src) or {}).get("key")),
                        "added": _fmt_date((libs.get(src) or {}).get("added")) if (libs.get(src) or {}).get("added") else ""} for src in photo_paths]
    try: shared = set(shared_albums()) if photo_paths else set()
    except Exception: shared = set()
    for l in v["photo_libs"]:   # 3.31.0: una libreria condivisa (es. Famiglia) apre quella, le altre le foto della persona
        l["href"] = "/photos?" + urllib.parse.urlencode({"person": l["label"] if l["label"] in shared else L})
    dd = (disk_load().get("data") or {}).get(v["label"]) or {}
    v["storage"] = [(KIND_NAMES[k], dd[k], KIND_SLOT[k]) for k in KIND_SLOT if dd.get(k)]; v["storage_total"] = sum(dd.values())
    try: ps_all = json.load(open(os.path.join(local, "pim-status.json")))
    except (OSError, ValueError): ps_all = {}
    v["cloud"] = cloud_rows(v["label"], ps_all, accs, pim_on and v.get("pim") is not None)
    return v
def photos_view(name, u):
    c = u["container"]; info = inspect(c); v = {"name": name, "type": "icloudpd", "label": u.get("label", name), "container": c, "chat_id": u.get("chat_id", ""), "exists": info is not None}
    if not info: return v
    e = env_of(info); conf = read_conf(conf_path(info) or "") ; g = lambda k, d="": conf.get(k) or e.get(k) or d
    v.update(apple_id=g("apple_id"), photo_library=g("photo_library", "PrimarySync"), photo_album=g("photo_album"), folder_structure=g("folder_structure"),
             tg_chat=g("telegram_chat_id"), notification_days=g("notification_days"), running=info["State"]["Running"], health=info["State"].get("Health", {}).get("Status", ""),
             photos_host=mounts(info).get("/home/user/iCloud", ""), config_host=mounts(info).get("/config", ""), image=info["Config"]["Image"])
    if v["running"]:
        v["days"] = dexec(c, "cat /config/DAYS_REMAINING 2>/dev/null")[1]; v["auth"] = auth_running(c)
        rc, last, _ = sh_grep(["docker", "logs", "--since", "72h", c], "Downloaded /|Check successful|New files detected|Waiting for", 30); last = (last.splitlines() or [""])[-1]; v["last"] = re.sub(r"^\S+ \S+ +\w+ +", "", ANSI.sub("", last))[:120]
        v["activity"] = ago(last_activity(c))
    return v

@app.route("/users")
def index():
    """Dalla 3.24 la scheda Utenti è dentro il Riepilogo: vista unica con tutte le schede, o una persona con i dettagli."""
    p = request.args.get("person", "") or session.get("psel", "")
    return redirect(url_for("home", person=p) if p else url_for("home"))
@app.post("/u/<name>/auth")
def u_auth(name):
    c = cfg(); u = c["users"].get(name) or abort(404)
    if utype(u) == "iclouddrive":
        if not u.get("apple_id"): flash(_("{a0}: manca l'Apple ID in config.json", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
        if not valid_apple(u["apple_id"]): flash(_("{a0}: l'Apple ID salvato non è valido, correggilo nelle impostazioni della persona", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
        force = d_force(u)
        if not d_start_auth(u["container"], u["apple_id"], force): flash(f"{name}: " + D_MSG["running"]); return redirect(url_for("account") + f"#acc-{name}")
        st, out = d_auth_outcome(u["container"])
        if st in ("password", "unavailable"): flash(f"{name}: " + D_MSG[st]); return redirect(url_for("account") + f"#acc-{name}")
        if st == "valid" and force: d_finish(u["container"]); sh(["docker", "restart", u['container']], 120); flash(f"{name}: " + _d_valid_text(u)); return redirect(url_for("account") + f"#acc-{name}")
        if st == "valid": flash(f"{name}: " + d_valid_msg(u, _("Rinnova accesso Apple"))); return redirect(url_for("account") + f"#acc-{name}")
        if st == "error": flash(_("{a0}: accesso Apple non riuscito ({a1})", a0=name, a1=out.replace("EXIT=", "")[-160:].strip())); return redirect(url_for("account") + f"#acc-{name}")
    else: start_auth(u["container"])
    telegram(u.get("chat_id") or c.get("default_chat_id"), f"🔐 {name}: riautenticazione avviata dalla GUI. Apple invia il codice a 6 cifre; rispondi con: #{name} 123456")
    flash(_("Rinnovo dell'accesso Apple avviato su {a0}: inserisci il codice Apple qui sotto o in Telegram con #{a1} 123456", a0=u['container'], a1=name)); return redirect(url_for("account") + f"#acc-{name}")
def parcel_people():
    """3.59.0: chi può avere una chiave di Parcel: le persone con la posta copiata, quelle delle schede iCloud e chi ne ha già una."""
    return set(SH.mail_persons()) | {u.get("label", n) for n, u in cfg()["users"].items() if utype(u) == "iclouddrive"} | set(SH.parcel_persons())
def parcel_view(person):
    """3.59.0: stato di Parcel di una persona per Profilo e per l'app, con livello della campanella. Mai la chiave."""
    p = SH.parcel_status(person)
    lv = "off" if not p["on"] else "ok" if p["ok"] else "bad" if p["ok"] is False else "wait"
    txt = (_("Ultima lettura: {a0} consegne, {a1} già note, {a2} nuove", a0=p["n"], a1=p["merged"], a2=p["new"]) if p["ok"] else
           _("Ultima lettura non riuscita: {a0}", a0=p["why"]) if p["ok"] is False else _("Chiave salvata: lettura al prossimo giro")) if p["on"] else _("Nessuna chiave")
    return {**p, "lv": lv, "lv_txt": txt}
@app.post("/u/<name>/parcel")
def u_parcel(name):
    """3.59.0: chiave API di Parcel della persona (Profilo e amministrazione). Chi non è amministratore cambia solo la sua (before_request)."""
    u = cfg()["users"].get(name) or abort(404); who = u.get("label", name); back = url_for("account") + f"#acc-{name}"
    if request.form.get("action") == "remove":
        SH.remove_parcel_key(who); flash(_("Chiave di Parcel di {a0} rimossa", a0=who)); return redirect(back)
    k = request.form.get("parcel_key", "").strip()
    if not k: flash(_("Incolla la chiave API generata su web.parcelapp.net")); return redirect(back)
    try: SH.save_parcel_key(k, who)
    except RuntimeError as e: flash(_("Chiave non salvata: {a0}", a0=_(str(e)))); return redirect(back)
    flash(_("Chiave di Parcel di {a0} salvata: le consegne arrivano al prossimo giro", a0=who)); return redirect(back)
@app.post("/u/<name>/password")
def u_password(name):
    c = cfg(); u = c["users"].get(name) or abort(404)
    if utype(u) != "iclouddrive" or not u.get("apple_id"): flash(_("{a0}: manca l'Apple ID in config.json", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
    st, msg = d_set_password(u["container"], u["apple_id"], request.form.get("pw", ""))
    if st == "code": telegram(u.get("chat_id") or c.get("default_chat_id"), f"🔐 {name}: password Apple aggiornata dalla GUI. Apple invia il codice a 6 cifre; rispondi con: #{name} 123456")
    flash(f"{name}: {msg}"); return redirect(url_for("account") + f"#acc-{name}")
@app.post("/u/<name>/code")
def u_code(name):
    c = cfg(); u = c["users"].get(name) or abort(404); code = re.sub(r"\D", "", request.form.get("code", ""))
    if len(code) != 6: flash(_("Codice non valido: servono 6 cifre")); return redirect(url_for("account") + f"#acc-{name}")
    drive = utype(u) == "iclouddrive"
    if not (d_auth_running(u["container"]) if drive else auth_running(u["container"])): flash(_("{a0}: nessuna autenticazione in corso, prima «Rinnova accesso Apple»", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
    (d_send_code if drive else send_code)(u["container"], code)
    if drive:
        time.sleep(20); rc, out, _e = dexec(u["container"], "cat /tmp/2fa.log 2>/dev/null | tail -3")   # 3.54.1: «_» qui copriva la traduzione → 500
        if "EXIT=0" in out and not re.search(r"failed|invalid|error", out, re.I): d_finish(u["container"]); sh(["docker", "restart", u['container']], 120); flash(_("{a0}: sessione Apple rinnovata, container riavviato", a0=name))
        else: flash(_("{a0}: esito non ancora confermato ({a1}) — ricontrolla tra poco o riprova «Rinnova accesso Apple»", a0=name, a1=out[-120:]))
        return redirect(url_for("account") + f"#acc-{name}")
    flash(_("Codice consegnato a {a0}: verifica tra ~30 s nei giorni rimanenti", a0=u['container'])); return redirect(url_for("account") + f"#acc-{name}")
@app.post("/u/<name>/<action>")
def u_power(name, action):
    """Azioni rapide sul container: avvia, ferma, riavvia (il riavvio fa partire subito un giro di sincronizzazione)."""
    if action not in ("start", "stop", "restart"): abort(404)
    u = cfg()["users"].get(name) or abort(404); rc, out, err = sh(["docker", action, u["container"]], 120); _log_cache.pop(u["container"], None)
    done = {"start": _("{a0} avviato"), "stop": _("{a0} fermato"), "restart": _("{a0} riavviato: il giro di sincronizzazione riparte subito")}[action]
    flash(done.format(a0=u['container']) if rc == 0 else _("{a0}: docker {a1} non riuscito ({a2})", a0=u['container'], a1=action, a2=err[-200:]))
    back = request.form.get("back", ""); return redirect(back if back.startswith("/") and not back.startswith("//") else url_for("index"))
@app.route("/u/<name>/logs")
def u_logs(name):
    u = cfg()["users"].get(name) or abort(404); c = u["container"]; info = inspect(c) or abort(404)
    n = min(max(int(request.args.get("n", 300) or 300), 50), 5000); show_noise = request.args.get("all") == "1"; only_err = request.args.get("err") == "1"; q = request.args.get("q", "").strip()
    lines = container_logs(c, n); hidden = 0; rows = []
    for l in lines:
        if not show_noise and NOISE.search(l): hidden += 1; continue
        lvl = "bad" if re.search(r"\bERROR\b|Traceback|Exception", l) else "warn" if re.search(r"\bWARNING\b", l) else ""
        if only_err and lvl != "bad": continue
        if q and q.lower() not in l.lower(): continue
        rows.append((lvl, l))
    v = user_view(name, u)
    return render_template("logs.html", u=v, rows=rows, n=n, hidden=hidden, show_noise=show_noise, only_err=only_err, q=q, refresh=request.args.get("refresh", ""), now=datetime.datetime.now().strftime("%H:%M:%S"))
@app.route("/u/<name>/logs.txt")
def u_logs_txt(name):
    u = cfg()["users"].get(name) or abort(404)
    return "\n".join(container_logs(u["container"], 5000)) + "\n", 200, {"Content-Type": "text/plain; charset=utf-8", "Content-Disposition": f'attachment; filename="{u["container"]}.log"'}
# ---- account collegati (3.5): posta, calendario e contatti per persona, sincronizzati dal modulo PIM di sidimam/iclouddr.
# Il file /config/pim-accounts.json del container iclouddr (600, utente abc 99:100) contiene anche le password per app:
# la GUI non le mostra mai, le sostituisce solo se ne viene scritta una nuova.
ACC_TYPES = {"icloud": "iCloud", "gmail": "Gmail", "outlook": "Outlook", "other": "Altro (IMAP)"}
ICLOUDDR_DEFAULT_IMAGE = "ghcr.io/sidimam/iclouddr:0.4.7"   # immagine dei container nuovi e versione attesa nel livello di sicurezza
ACC_FOLDERS = {"icloud": "iCloud", "gmail": "Gmail", "outlook": "Outlook"}   # cartella fissa per servizio (3.8.3)
def acc_folder(a): return a.get("folder") or ACC_FOLDERS.get(a.get("type")) or a.get("label") or "Account"
def _acc_path(u):
    info = inspect(u["container"]) or {}
    return os.path.join(host_to_local(mounts(info).get("/config", "")), "pim-accounts.json")
def acc_load(u):
    try: return json.load(open(_acc_path(u))).get("accounts", [])
    except (FileNotFoundError, ValueError): return []
def acc_save(u, accs):
    p = _acc_path(u); tmp = p + ".tmp"
    with open(tmp, "w") as f: json.dump({"accounts": accs}, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    try: os.chown(tmp, 99, 100)
    except OSError: pass
    os.replace(tmp, p)
def _acc_from_form(f, old=None):
    t = f.get("type", (old or {}).get("type", "icloud")); t = t if t in ACC_TYPES else "other"
    a = dict(old or {}); a.update(type=t, label=(f.get("label") or "").strip() or ACC_TYPES[t].split(" ")[0], email=f.get("email", "").strip(),
        mail=f.get("mail") == "on", calendar=f.get("calendar") == "on", contacts=f.get("contacts") == "on",
        ics=[x.strip() for x in f.get("ics", "").splitlines() if x.strip().startswith("http")],
        exclude=[x.strip() for x in f.get("exclude", "").split(",") if x.strip()],
        imap_host=f.get("imap_host", "").strip(), imap_port=f.get("imap_port", "").strip(),
        drive=f.get("drive") == "on" and t in OL.TYPE, onenote=f.get("onenote") == "on" and t == "outlook")
    # 3.46.0: indirizzi CalDAV/CardDAV. Il modulo li mostra già compilati con quelli standard del servizio: si salva solo
    # un indirizzo diverso (quelli standard li conosce iclouddr, e per Gmail valgono solo con OAuth).
    for k in ("caldav", "carddav"):
        v = (f.get(k) or "").strip()
        if v and not v.startswith("https://"): v = ""
        a.pop(k, None)
        if v and v != DAV_PRESETS.get(t, {}).get(k): a[k] = v
    if (a.get("oauth") or {}).get("provider") and a["oauth"]["provider"] != OL.TYPE.get(t):   # tipo cambiato: il collegamento non vale più
        a.pop("oauth", None); a.pop("auth", None)
    if f.get("password") and not (t == "outlook" or a.get("auth") == "oauth"): a["password"] = f["password"]
    a["label"] = re.sub(r'[\\/:*?"<>|]', "_", a["label"])[:40]
    return a
DAV_PRESETS = {"icloud": {"caldav": "https://caldav.icloud.com/", "carddav": "https://contacts.icloud.com/"},
               "gmail": {"caldav": "https://apidata.googleusercontent.com/caldav/v2/", "carddav": "https://www.googleapis.com/carddav/v1/principals/{email}/lists/"}}
def _back(default):
    b = request.form.get("back", ""); return b if b.startswith("/") and not b.startswith("//") else default
@app.post("/u/<name>/accounts/add")
def u_acc_add(name):
    u = cfg()["users"].get(name) or abort(404); accs = acc_load(u); a = _acc_from_form(request.form)
    base = re.sub(r"[^a-z0-9]+", "-", a["label"].lower()).strip("-") or a["type"]; aid = base; i = 2
    while any(x["id"] == aid for x in accs): aid = f"{base}-{i}"; i += 1
    a["id"] = aid
    # cartella: il nome del servizio (iCloud, Gmail, Outlook); se è già usata da un altro account della persona, l'etichetta
    used = {acc_folder(x).lower() for x in accs}
    a["folder"] = ACC_FOLDERS.get(a["type"]) if ACC_FOLDERS.get(a["type"], "").lower() not in used and a["type"] in ACC_FOLDERS else a["label"]
    if a["folder"].lower() in used: flash(_("Esiste già un account con la cartella {a0}: scegli un'altra etichetta", a0=a["folder"])); return redirect(_back(url_for("account") + f"#acc-{name}"))
    accs.append(a); acc_save(u, accs); _pim_kick(u)
    flash(_("Account {a0} aggiunto: la prima sincronizzazione parte entro un minuto", a0=a["label"])); return redirect(_back(url_for("account") + f"#acc-{name}"))
@app.post("/u/<name>/accounts/<aid>/save")
def u_acc_save(name, aid):
    u = cfg()["users"].get(name) or abort(404); accs = acc_load(u)
    for i, x in enumerate(accs):
        if x["id"] == aid: accs[i] = _acc_from_form(request.form, x); break
    else: abort(404)
    acc_save(u, accs); _pim_kick(u); flash(_("Account {a0} salvato", a0=accs[i]["label"])); return redirect(url_for("account") + f"#acc-{name}")
@app.post("/u/<name>/accounts/<aid>/delete")
def u_acc_delete(name, aid):
    u = cfg()["users"].get(name) or abort(404); accs = acc_load(u)
    acc_save(u, [x for x in accs if x["id"] != aid]); flash(_("Account rimosso: i file già scaricati restano nella cartella")); return redirect(url_for("account") + f"#acc-{name}")
# ---- OAuth per Outlook e Gmail (3.46.0, oauth_link.py; iclouddr ≥ 0.4.0) ------------------------------------------------
import oauth_link as OL
def _oauth_view(a, stt):
    """Stato del collegamento OAuth di un account per la pagina (mai i token)."""
    o = a.get("oauth") or {}; prov = OL.TYPE.get(a.get("type"))
    if not prov: return {}
    r = (stt or {}).get("oauth") or {}
    v = {"provider": prov, "name": OL.PROVIDERS[prov]["name"], "ready": OL.ready(prov), "on": a.get("auth") == "oauth" and bool(o.get("refresh_token")),
         "account": o.get("account", ""), "manage": OL.PROVIDERS[prov]["manage"], "public": OL.conf()["public_url"],
         "here": bool(OL.public_host()) and has_request_context() and request.host.lower() == OL.public_host()}
    if v["on"]:
        v["since"] = _fmt_date(o["connected_at"]) if o.get("connected_at") else ""
        v["ricollega"] = bool(r.get("ricollega"))
        v["refreshed"] = ago(datetime.datetime.fromtimestamp(r["refreshed"])) if r.get("refreshed") else ""
    return v
def _acc_find(name, aid):
    u = cfg()["users"].get(name) or abort(404); accs = acc_load(u)
    i = next((i for i, x in enumerate(accs) if x["id"] == aid), None)
    if i is None: abort(404)
    return u, accs, i
@app.post("/u/<name>/accounts/<aid>/oauth/start")
def u_oauth_start(name, aid):
    u, accs, i = _acc_find(name, aid); a = accs[i]; prov = OL.TYPE.get(a.get("type")); back = url_for("account") + f"#acc-{name}"
    if not prov: abort(400)
    if not OL.ready(prov): flash(_("Prima l'amministratore deve registrare l'app {a0} (Amministrazione › Account collegati con OAuth)", a0=OL.PROVIDERS[prov]["name"])); return redirect(back)
    if request.host.lower() != OL.public_host():
        flash(_("Il collegamento si avvia solo dall'indirizzo pubblico: apri {a0} ed entra lì", a0=OL.conf()["public_url"])); return redirect(back)
    return redirect(OL.start(prov, me(), name, aid, a.get("email", "")))
@app.get("/oauth/<provider>/callback")
def oauth_callback(provider):
    if provider not in OL.PROVIDERS: abort(404)
    q = request.args
    req = OL.PENDING.get(q.get("state", "")) or {}; back = url_for("account") + (f"#acc-{req['person']}" if req.get("person") else "")
    if q.get("error"):
        OL.PENDING.pop(q.get("state", ""), None)
        flash(_("Collegamento non fatto: {a0} ha risposto «{a1}»", a0=OL.PROVIDERS[provider]["name"], a1=(q.get("error_description") or q["error"])[:200])); return redirect(back)
    try: req, tok, email_, missing = OL.finish(provider, q.get("state"), q.get("code", ""), me())
    except ValueError as e: flash(str(e)); return redirect(back)
    except Exception as e: flash(_("Collegamento non riuscito: {a0}", a0=type(e).__name__)); return redirect(back)
    name, aid = req["person"], req["aid"]; back = url_for("account") + f"#acc-{name}"
    if not accounts.is_admin(me()) and name != _own_icloud(): abort(403)
    u, accs, i = _acc_find(name, aid); a = accs[i]
    if OL.TYPE.get(a.get("type")) != provider: abort(400)
    if a.get("email") and email_ and a["email"].lower() != email_.lower():
        OL.revoke(provider, tok.get("refresh_token"))
        flash(_("Hai dato il consenso con {a0}, ma l'account è {a1}: collegamento annullato. Riprova scegliendo {a1}.", a0=email_, a1=a["email"])); return redirect(back)
    c = OL.conf()[provider]
    a.update(auth="oauth", email=a.get("email") or email_, oauth={"provider": provider, "client_id": c["client_id"], "client_secret": c["client_secret"],
             "refresh_token": tok["refresh_token"], "connected_at": time.time(), "account": email_, "connected_by": me()})
    had_pw = bool(a.pop("password", None))   # con OAuth la password per app non serve più e non resta salvata
    if provider == "microsoft": a.setdefault("drive", True); a.setdefault("onenote", True)
    else: a.setdefault("drive", True)
    acc_save(u, accs); _pim_kick(u)
    msg = _("{a0} collegato con {a1}: il primo giro parte entro un minuto", a0=a.get("label"), a1=OL.PROVIDERS[provider]["name"])
    if missing: msg += " · " + _("permessi non concessi: {a0} (quei servizi daranno errore; ricollega per concederli)", a0=", ".join(sorted(missing)))
    if had_pw and provider == "google": msg += " · " + _("la password per app non è più salvata: cancellala anche da myaccount.google.com/apppasswords")
    flash(msg); return redirect(back)
@app.post("/u/<name>/accounts/<aid>/oauth/disconnect")
def u_oauth_disconnect(name, aid):
    u, accs, i = _acc_find(name, aid); a = accs[i]; o = a.pop("oauth", None) or {}; a.pop("auth", None); back = url_for("account") + f"#acc-{name}"
    prov = o.get("provider") or OL.TYPE.get(a.get("type"))
    rt = o.get("refresh_token")
    st_file = os.path.join(os.path.dirname(_acc_path(u)), "pim-state", aid, "oauth.json")
    try:
        with open(st_file) as f: rt = json.load(f).get("refresh_token") or rt   # quello ruotato da iclouddr
    except (OSError, ValueError): pass
    done = OL.revoke(prov, rt) if prov else False
    try: os.remove(st_file)
    except OSError: pass
    acc_save(u, accs)
    flash(_("Account scollegato: i file già scaricati restano.") + " " + (_("Accesso revocato presso {a0}.", a0=OL.PROVIDERS[prov]["name"]) if done else
          _("Per rimuovere del tutto l'accesso apri {a0}.", a0=OL.PROVIDERS[prov]["manage"]) if prov else ""))
    return redirect(back)
@app.post("/admin/oauth")
def admin_oauth():
    _admin_only(); f = request.form; d = OL.conf(); to = url_for("account") + "#amministrazione"
    pu = f.get("public_url", "").strip().rstrip("/")
    if pu and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", pu): flash(_("L'indirizzo pubblico deve essere https://nome (senza percorso)")); return redirect(to)
    d["public_url"] = pu
    for p in OL.PROVIDERS:
        cid, sec = f.get(f"{p}_client_id", "").strip(), f.get(f"{p}_client_secret", "").strip()
        if cid and not re.fullmatch(r"[A-Za-z0-9._-]{8,200}", cid): flash(_("ID client {a0} non valido", a0=OL.PROVIDERS[p]["name"])); return redirect(to)
        bad = OL.check_client(p, cid, sec)   # 3.47.3: ID o segreto dell'altro fornitore, «Secret ID» al posto del «Value»
        if bad: flash(_(bad)); return redirect(to)
        d[p]["client_id"] = cid
        if sec: d[p]["client_secret"] = sec
        if not cid: d[p].pop("client_secret", None)
    exp = f.get("microsoft_secret_expires", "").strip()
    if exp and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", exp): flash(_("Scadenza del segreto: usa il formato AAAA-MM-GG")); return redirect(to)
    d["microsoft"]["secret_expires"] = exp
    OL.save(d)
    # ID e segreto nuovi anche negli account già collegati (iclouddr li usa per rinnovare l'accesso)
    n = 0
    for name_, u in cfg()["users"].items():
        if utype(u) != "iclouddrive": continue
        accs = acc_load(u); ch = False
        for a in accs:
            o = a.get("oauth") or {}; c = d.get(o.get("provider"), {})
            if o and c.get("client_id") and (o.get("client_id"), o.get("client_secret")) != (c["client_id"], c.get("client_secret")):
                o.update(client_id=c["client_id"], client_secret=c.get("client_secret", "")); ch = True; n += 1
        if ch: acc_save(u, accs)
    flash(_("Impostazioni OAuth salvate") + (" · " + _("{a0} account aggiornati", a0=n) if n else "")); return redirect(to)
# avvisi (Telegram/email con il prefisso di iCloud Control): da ricollegare, errori che durano, collegamento Google oltre i 7
# giorni, segreto Microsoft in scadenza. Ognuno una volta sola finché la situazione non cambia.
OAUTH_ALERTS = os.path.join(APP_DIR, "state", "oauth-alerts.json")
def oauth_check(now=None):
    now = now or time.time()
    try: old = json.load(open(OAUTH_ALERTS))
    except (FileNotFoundError, ValueError): old = {}
    new = {}; c = cfg(); out = []
    for name, u in c.get("users", {}).items():
        if utype(u) != "iclouddrive": continue
        person = u.get("label", name)
        try: st = json.load(open(os.path.join(os.path.dirname(_acc_path(u)), "pim-status.json"))).get("accounts", {})
        except (OSError, ValueError): st = {}
        for a in acc_load(u):
            if a.get("auth") != "oauth" or not a.get("oauth"): continue
            o = a["oauth"]; r = OL.fresh_status(a, st.get(a["id"]) or {})[0]; ro = r.get("oauth") or {}; key = f"{name}/{a['id']}"; prov = OL.PROVIDERS[o["provider"]]["name"]
            if ro.get("ricollega"):
                new[key + "/ricollega"] = old.get(key + "/ricollega") or now
                if key + "/ricollega" not in old: out.append(f"🔑 {person}: l'account {a.get('label')} ({prov}) va ricollegato: l'accesso è scaduto o è stato revocato. iCloud Control › Il mio profilo › Account collegati › «Collega».")
            elif r.get("errors"):
                first = old.get(key + "/errore") or now; new[key + "/errore"] = first
                if now - first >= 6 * 3600 and not old.get(key + "/errore-avvisato"):
                    out.append(f"⚠️ {person}: {a.get('label')} ({prov}) non riesce a sincronizzare da 6 ore: " + "; ".join(f"{k}: {v}" for k, v in r["errors"].items())[:500])
                    new[key + "/errore-avvisato"] = now
                elif old.get(key + "/errore-avvisato"): new[key + "/errore-avvisato"] = old[key + "/errore-avvisato"]
            # 3.54.3: niente più «✅ il collegamento Google funziona ancora dopo 8 giorni» (Simone, 14/12/2026: «questo tipo di
            # avviso non mi serve»). Gli avvisi dicono solo cosa c'è da fare; un collegamento scaduto arriva comunque da «ricollega».
    left = OL.secret_days_left()
    if left is not None and any((a.get("oauth") or {}).get("provider") == "microsoft" for u in c.get("users", {}).values() if utype(u) == "iclouddrive" for a in acc_load(u)):
        for soglia in (30, 7):
            k = f"ms-segreto-{OL.conf()['microsoft'].get('secret_expires')}-{soglia}"
            if left <= soglia:
                new[k] = old.get(k) or now
                if k not in old: out.append(f"⏳ Il segreto client dell'app Microsoft scade fra {max(left, 0)} giorni: creane uno nuovo (Entra › Certificati e segreti) e incollalo in iCloud Control › Amministrazione.")
    os.makedirs(os.path.dirname(OAUTH_ALERTS), exist_ok=True); json.dump(new, open(OAUTH_ALERTS, "w"))
    for t in out: notify(c, t)
    return out
def oauth_loop():
    time.sleep(120)
    while True:
        try: oauth_check()
        except Exception as e: print(f"avvisi OAuth: {e}", flush=True)
        time.sleep(900)
# ---- 3.50.0: avvisi e stato di salute. Campanella accanto a «Esci» (verde, gialla, rossa) e pagina /avvisi con la presa visione.
# Si raccolgono da ciò che iCloud Control legge già (docker inspect, sessione Apple, pim-status.json di iclouddr, segreto
# Microsoft), al massimo una volta al minuto; presa visione e colore in alerts.py.
import alerts as AV
ALERTS_ACK = os.path.join(APP_DIR, "state", "alerts-ack.json")
_ALERTS = {"t": 0, "v": []}
SVC_LABEL = {"mail": "posta", "calendar": "calendario", "contacts": "contatti", "drive": "Drive", "onenote": "OneNote", "account": "account"}
TOO_LARGE = "too large to be exported"
def _m(msg, **kw):
    """Testo da tradurre quando si mostra (nella lingua di chi guarda): {"m": testo italiano, "a": parametri}."""
    return {"m": msg, "a": kw}
def tr(x):
    if isinstance(x, dict) and "m" in x: return _(x["m"], **{k: tr(v) for k, v in (x.get("a") or {}).items()})
    return "" if x is None else str(x)   # 3.51.1: anche i numeri (prima «{a2} file» restava vuoto)
app.jinja_env.globals["tr"] = tr
def _clean_err(e):
    return re.sub(r"^\w+Error: ", "", e or "").strip()[:400]
def collect_alerts(fresh=False):
    if not fresh and time.time() - _ALERTS["t"] < 60: return _ALERTS["v"]
    out = []; c = cfg(); ms_used = False; space_seen = set()
    for name, u in c.get("users", {}).items():
        person = u.get("label", name); cont = u.get("container", ""); href = f"/account#acc-{name}"
        base = {"person": person, "user": name, "href": href}
        info = inspect(cont) if cont else None
        if not info:
            out.append({**base, "id": f"{name}/container", "level": "error", "title": _m("Container {a0} non trovato", a0=cont or "—"),
                        "text": _m("Niente si scarica per {a0} finché il container non c'è: crealo da Unraid (Docker › Aggiungi container › modello {a1}).", a0=person, a1=u.get("container", ""))}); continue
        if not info["State"].get("Running"):
            out.append({**base, "id": f"{name}/fermo", "level": "error", "title": _m("Container {a0} fermo", a0=cont),
                        "text": _m("Niente si scarica per {a0} finché il container è fermo: avvialo da Unraid o dalla scheda della persona.", a0=person)}); continue
        if info["State"].get("Health", {}).get("Status") == "unhealthy":
            out.append({**base, "id": f"{name}/salute", "level": "warn", "title": _m("Container {a0} non in salute", a0=cont),
                        "text": _m("Il controllo di salute di Docker non riesce: guarda i log della persona.")})
        if utype(u) != "iclouddrive": continue
        local = host_to_local(mounts(info).get("/config", ""))
        days = drive_days(local)
        if days != "" and int(days) <= 3:
            out.append({**base, "id": f"{name}/sessione", "level": "error" if int(days) <= 0 else "warn",
                        "title": _m("Sessione Apple di {a0} scaduta", a0=person) if int(days) <= 0 else _m("Sessione Apple di {a0} in scadenza", a0=person),
                        "text": _m("Rinnovala con «Rinnova accesso Apple» nella scheda della persona: il codice arriva sui suoi dispositivi Apple."),
                        "note": _m("mancano {a0} giorni", a0=max(int(days), 0))})
        try: ps = json.load(open(os.path.join(local, "pim-status.json")))
        except (OSError, ValueError): ps = {}
        # 3.62.0: anche l'accesso Apple rifiutato (503…) e la sessione non più accettata, così la persona è segnalata subito.
        ko = apple_ko(local)
        if ko:
            out.append({**base, "id": f"{name}/apple-rifiuta", "level": "error", "title": _m("Apple rifiuta l'accesso di {a0}", a0=person),
                        "text": _m("Dal {a0} Apple risponde con l'errore {a1}: iclouddr riprova da solo, il prossimo tentativo verso il {a2}. Non è un problema di password.", a0=ko["dal"], a1=ko["codice"] or "HTTP", a2=ko["prossimo"] or "—"),
                        "note": _m("{a0} tentativi", a0=ko["tentativi"])})
        elif session_expired(local, ps):
            out.append({**base, "id": f"{name}/sessione-rifiutata", "level": "error", "title": _m("Apple non accetta più la sessione di {a0}", a0=person),
                        "text": _m("Premi «Rinnova accesso Apple» nella scheda della persona: servono la password dell'Apple ID e il codice a 6 cifre.")})
        if ps and ps.get("ok") is False and ps.get("error"):
            out.append({**base, "id": f"{name}/pim", "level": "error", "title": _m("Note e promemoria di {a0} non aggiornati", a0=person), "text": _m("{a0}", a0=_clean_err(ps["error"]))})
        for key, lab, _e, sp in space_items(ps, acc_load(u)):   # 3.56.0: spazio quasi pieno (si fa qualcosa: liberare o cambiare piano)
            tot, used = sp["totale"], sp.get("usato") or 0; pct = 100 * used / tot
            full = bool(sp.get("pieno") or pct >= 98)
            if not (full or pct >= 90 or sp.get("quasi_pieno")): continue
            fam = key == "icloud" and (sp.get("famiglia") or {}).get("membri")
            plan = ("icloud-famiglia", tot) if fam else (name, key)
            if plan in space_seen: continue
            space_seen.add(plan)
            what = (_m("iCloud della famiglia") if fam else _m("{a0} di {a1}", a0=lab, a1=person))
            out.append({**base, "id": "famiglia/icloud/spazio" if fam else f"{name}/{key}/spazio", "level": "error" if full else "warn", "kind": "spazio",
                        "title": _m("Spazio {a0} pieno", a0=what) if full else _m("Spazio {a0} quasi pieno", a0=what),
                        "text": _m("Libera spazio o passa a un piano più grande: quando lo spazio è pieno non arrivano più email e non si salvano file e foto nuovi."),
                        "note": _m("{a0}% · {a1} di {a2}", a0=round(pct), a1=_fmt_size(used), a2=_fmt_size(tot))})
        for a in acc_load(u):
            stt, relinked = OL.fresh_status(a, (ps.get("accounts") or {}).get(a["id"]) or {})
            if (a.get("oauth") or {}).get("provider") == "microsoft": ms_used = True
            if relinked: continue
            lab = a.get("label") or a.get("email") or a["id"]; key = f"{name}/{a['id']}"
            if a.get("auth") == "oauth" and (stt.get("oauth") or {}).get("ricollega"):
                out.append({**base, "id": key + "/ricollega", "level": "error", "title": _m("{a0} di {a1} va ricollegato", a0=lab, a1=person),
                            "text": _m("L'accesso è scaduto o è stato revocato: Il mio profilo › Account collegati › «Collega».")})
            errs = stt.get("errors") if isinstance(stt.get("errors"), dict) else ({"account": stt["error"]} if stt.get("error") else {})
            for k, e in errs.items():
                big = TOO_LARGE in (e or "").lower()   # iclouddr ≤ 0.4.2: il limite di Google arrivava come errore, senza i dettagli
                out.append({**base, "id": f"{key}/{k}/" + ("troppo-grandi" if big else "errore"), "level": "warn" if big else "error",
                            "title": (_m("{a0} di {a1}: file troppo grandi da scaricare", a0=lab, a1=person) if big else
                                      _m("{a0} di {a1}: {a2} non si sincronizza", a0=lab, a1=person, a2=_m(SVC_LABEL.get(k, k)))),
                            "text": _m("{a0}{a1}", a0=_clean_err(e), a1=_m(" I dettagli dei file arrivano con iclouddr 0.4.3.") if big else "")})
            r = stt.get("drive") or {}
            if a.get("drive") and r.get("avvisi") and "drive" not in errs:
                n = r.get("troppo_grandi") or len(r["avvisi"])
                out.append({**base, "id": f"{key}/drive/troppo-grandi", "level": "warn", "kind": "troppo_grande",
                            "title": _m("{a0} di {a1}: {a2} file troppo grandi da scaricare", a0=lab, a1=person, a2=n),
                            "text": _m("Google esporta i suoi documenti (Documenti, Fogli, Presentazioni) solo fino a 10 MB di file convertito: questi restano solo su Google Drive. Gli altri file si scaricano normalmente."),
                            "items": [{k2: x.get(k2) for k2 in ("nome", "percorso", "file", "creato", "modificato", "dimensione", "formato", "link")} for x in r["avvisi"]]})
    left = OL.secret_days_left()
    if ms_used and left is not None and left <= 30:
        out.append({"person": None, "user": "", "href": "/admin#oauth", "id": "sistema/ms-segreto", "level": "error" if left <= 0 else "warn",
                    "title": _m("Segreto dell'app Microsoft scaduto") if left <= 0 else _m("Segreto dell'app Microsoft in scadenza"),
                    "text": _m("Creane uno nuovo in Entra › Certificati e segreti e incollalo in Amministrazione › OAuth."), "note": _m("mancano {a0} giorni", a0=max(left, 0))})
    _ALERTS.update(t=time.time(), v=out)
    try: AV.prune(ALERTS_ACK, out)
    except OSError as e: print(f"avvisi: {e}", flush=True)
    return out
def visible_alerts(fresh=False):
    """Avvisi che il profilo può vedere: tutti per l'amministratore, quelli della propria persona per gli altri."""
    try: al = collect_alerts(fresh)
    except Exception as e:
        print(f"avvisi: {type(e).__name__}: {e}", flush=True); return []
    if accounts.is_admin(me()): return al
    mine = set(allowed_persons()); return [a for a in al if a.get("person") in mine]
def bell_state():
    if not me(): return None
    open_, _seen = AV.split(visible_alerts(), AV.load(ALERTS_ACK))
    return {"level": AV.level(open_), "n": len(open_)}
def side_state():
    """3.62.0: «se c'è un problema segnalalo subito sul nome account». Per ogni persona della colonna a sinistra il problema più
    grave fra gli avvisi che il profilo vede: gli errori sempre (anche dopo la presa visione: il problema resta), gli avvisi
    arancioni solo finché non se ne è presa visione. {persona: {"level": "bad"|"warn", "text": primo titolo, "all": tutti}}."""
    if not me(): return {}
    return person_problems(visible_alerts(), AV.load(ALERTS_ACK))
def person_problems(alerts, acks):
    """3.63.0: lo stato di side_state() per una lista di avvisi già filtrata (anche per l'app, che non ha la sessione web)."""
    open_, seen = AV.split(alerts, acks)
    out = {}
    for a in [x for x in open_] + [x for x in seen if x.get("level") == "error"]:
        p = a.get("person")
        if not p: continue
        lv = "bad" if a.get("level") == "error" else "warn"
        d = out.setdefault(p, {"level": "warn", "items": []})
        if lv == "bad": d["level"] = "bad"
        d["items"].append((lv, tr(a["title"])))
    for d in out.values():
        d["items"].sort(key=lambda x: x[0] != "bad"); d["text"] = d["items"][0][1]; d["all"] = "\n".join(t for _l, t in d["items"]); d["n"] = len(d["items"])
    return out
def _alert_size(n):
    if not n: return ""   # Google non dà la dimensione dei suoi documenti nativi (Documenti, Fogli, Presentazioni)
    for u in ("byte", "KB", "MB", "GB"):
        if n < 1024 or u == "GB": return (f"{n:.0f} {u}" if u in ("byte", "KB") else f"{n:.1f} {u}".replace(".", ","))
        n /= 1024
def _alert_date(t):
    try: return datetime.datetime.fromisoformat((t or "").replace("Z", "+00:00")).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError: return "—"
@app.route("/avvisi")
def alerts_page():
    open_, seen = AV.split(visible_alerts(fresh=request.args.get("aggiorna") == "1"), AV.load(ALERTS_ACK))
    for a in open_ + seen:
        a["rows"] = a.get("items") or []   # «items» nel template sarebbe il metodo del dict
        for x in a["rows"]:
            x["size_txt"] = _alert_size(x.get("dimensione")); x["created_txt"] = _alert_date(x.get("creato")); x["modified_txt"] = _alert_date(x.get("modificato"))
            x["path_txt"] = "Il mio Drive" + ("/" + x["percorso"] if x.get("percorso") else "")
            x["link_ok"] = (x.get("link") or "").startswith("https://docs.google.com/") or (x.get("link") or "").startswith("https://drive.google.com/")
    return render_template("alerts.html", open_alerts=open_, seen_alerts=seen, level=AV.level(open_))
@app.route("/avvisi/presa-visione", methods=["POST"])
def alerts_ack():
    al = visible_alerts(); ids = request.form.getlist("id")
    if request.form.get("tutti"): ids = [a["id"] for a in AV.split(al, AV.load(ALERTS_ACK))[0]]
    n = AV.ack(ALERTS_ACK, al, ids, me() or "")
    flash(_("Presa visione: {a0} avvisi", a0=n) if n != 1 else _("Presa visione dell'avviso")); return redirect("/avvisi")
@app.route("/avvisi/riapri", methods=["POST"])
def alerts_unack():
    vis = {a["id"] for a in visible_alerts()}
    AV.unack(ALERTS_ACK, [i for i in request.form.getlist("id") if i in vis]); flash(_("Avviso riaperto")); return redirect("/avvisi")
def _pim_kick(u):
    """Chiede al modulo PIM di ripartire subito (file /config/pim-run-now, lo controlla ogni 30 s)."""
    p = os.path.join(os.path.dirname(_acc_path(u)), "pim-run-now")
    try:
        open(p, "w").close(); os.chown(p, 99, 100)
    except OSError: pass
@app.post("/u/<name>/drive-pausa")
def u_drive_pause(name):
    """3.63.0: interruttore «In pausa» di un drive nella scheda della persona (key = "icloud" o l'id dell'account)."""
    u = cfg()["users"].get(name) or abort(404); info = inspect(u["container"]) or abort(404)
    key = request.form.get("key", ""); on = request.form.get("on") in ("on", "1", "true")
    ok, msg = drive_pause_apply(name, u, info, key, on)
    flash(msg); return redirect(url_for("account") + f"#acc-{name}")
def drive_pause_apply(name, u, info, key, on):
    """(ok, messaggio) per la GUI e per l'app."""
    if utype(u) != "iclouddrive" or not can_pause(info["Config"]["Image"]): return False, _("Serve iclouddr 0.4.8 o successivo per mettere in pausa i drive")
    accs = {a["id"]: a for a in acc_load(u)}
    if key != "icloud" and not (key in accs and accs[key].get("drive")): return False, _("Drive non trovato")
    local = host_to_local(mounts(info).get("/config", ""))
    if not local: return False, _("Cartella di configurazione non trovata")
    pausa_set(local, key, on)
    what = "iCloud Drive" if key == "icloud" else ("Google Drive" if accs[key].get("type") == "gmail" else "OneDrive")   # 3.63.1: il drive, non l'account
    who = u.get("label", name)
    print(f"pausa drive: {who} · {what} · {'in pausa' if on else 'ripreso'} · da {me() or 'app'}", flush=True)
    if not on and key != "icloud": _pim_kick(u)   # Google Drive e OneDrive ripartono subito
    if on: return True, _("{a0} di {a1} in pausa: i giri si saltano finché non togli la pausa", a0=what, a1=who)
    if key == "icloud":
        try: mins = max(1, int(yaml_get(os.path.join(local, "config.yaml"), "sync_interval", "1800")) // 60)
        except ValueError: mins = 30
        return True, _("{a0} di {a1} ripreso: riparte al prossimo giro, entro {a2} minuti", a0=what, a1=who, a2=mins)
    return True, _("{a0} di {a1} ripreso: riparte nei prossimi minuti, dopo gli altri giri della persona", a0=what, a1=who)
@app.post("/u/<name>/sync")
def u_sync(name):
    u = cfg()["users"].get(name) or abort(404); _pim_kick(u); flash(_("Sincronizzazione chiesta: parte entro un minuto")); back = request.form.get("back", ""); return redirect(back if back.startswith("/") and not back.startswith("//") else url_for("index"))
# 3.52.0 (punto 4 dell'audit del 5/12/2026): i permessi di un profilo «Utente» seguono l'etichetta (nome) della sua persona
# (allowed_persons, filtri di posta, file e foto). Prima poteva rinominarla come un'altra persona e vederne i dati: ora
# l'etichetta la cambia solo un amministratore, e due persone non possono averla uguale.
LABEL_ADMIN_ONLY = True
def _new_label(c, name, u, f):
    """(etichetta da salvare, messaggio d'errore o "")."""
    old = u.get("label", name); new = (f.get("label") or "").strip() or old
    if new == old: return old, ""
    if not accounts.is_admin(me()): return old, _("Il nome della persona lo cambia solo un amministratore")
    if any(n != name and (x.get("label", n)).casefold() == new.casefold() for n, x in c.get("users", {}).items()):
        return old, _("C'è già una persona che si chiama {a0}: scegli un altro nome", a0=new)
    return new[:60], ""
@app.post("/u/<name>/settings")
def u_settings(name):
    c = cfg(); u = c["users"].get(name) or abort(404); f = request.form; info = inspect(u["container"]) or abort(404)
    if utype(u) == "iclouddrive":
        new_apple = f.get("apple_id", "").strip()
        if new_apple and not valid_apple(new_apple):   # 3.45.0: solo email o numero di telefono
            flash(_("Apple ID non valido: scrivi l'indirizzo email (o il numero di telefono) dell'account Apple")); return redirect(url_for("account") + f"#acc-{name}")
        y = os.path.join(host_to_local(mounts(info).get("/config", "")), "config.yaml")
        if f.get("sync_interval", "").strip().isdigit(): yaml_set(y, "sync_interval", f["sync_interval"].strip())
        yaml_set(y, "remove_obsolete", "true" if f.get("remove_obsolete") == "on" else "false")
        lab, err = _new_label(c, name, u, f)
        if err: flash(err); return redirect(url_for("account") + f"#acc-{name}")
        u["label"] = lab; u["chat_id"] = f.get("telegram_chat_id", "").strip(); u["apple_id"] = f.get("apple_id", u.get("apple_id", "")).strip() or u.get("apple_id", ""); save(c)
        sh(["docker", "restart", u['container']], 120); flash(_("{a0}: config.yaml aggiornato, container riavviato", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
    upd = {k: f.get(k, "").strip() for k in ("photo_library", "photo_album", "folder_structure", "telegram_chat_id", "notification_days")}
    upd = {k: v for k, v in upd.items() if v != "" or k in ("photo_album",)}
    lab, err = _new_label(c, name, u, f)
    if err: flash(err); return redirect(url_for("account") + f"#acc-{name}")
    write_conf(conf_path(info), upd)
    for k, v in upd.items(): tpl_set(u["container"], k, v)
    u["label"] = lab; u["chat_id"] = f.get("telegram_chat_id", "").strip(); save(c)
    sh(["docker", "restart", u['container']], 120); flash(_("{a0}: impostazioni salvate (conf + template Unraid), container riavviato", a0=name)); return redirect(url_for("account") + f"#acc-{name}")
@app.post("/u/<name>/delete")
def u_delete(name):
    _admin_only()
    c = cfg(); u = c["users"].pop(name, None) or abort(404); c["aliases"] = {a: n for a, n in c["aliases"].items() if n != name}; save(c)
    flash(_("{a0}: rimosso dalla GUI e dal bot (il container {a1} e le sue cartelle restano: gestiscili da Unraid)", a0=name, a1=u['container'])); return redirect(url_for("account"))
@app.route("/new", methods=["GET", "POST"])
def new():
    """Nuovo utente = sempre un container iclouddr (mandarons/icloud-drive: iCloud Drive + foto). I container icloudpd esistenti restano gestibili, ma non se ne creano più."""
    c = cfg()
    if request.method == "GET": return render_template("new.html", cfg=c, preview=person_paths("@@", "x"))
    f = request.form; name = re.sub(r"[^a-z0-9-]", "", f["name"].lower()); short = re.sub(r"[^A-Za-z0-9]", "", f["short"]) or name
    return new_drive(c, f, name, short)
def mkdirs_owned(path, uid=99, gid=100):
    """Crea la cartella e quelle che mancano sopra, dando a uid:gid tutte quelle nuove (anche la cartella della persona,
    dove iclouddr crea le cartelle degli account) e la cartella finale; le cartelle che c'erano già non si toccano."""
    new, p = [], path.rstrip("/")
    while p and not os.path.isdir(p): new.append(p); p = os.path.dirname(p)
    os.makedirs(path, exist_ok=True)
    for x in set(new + [path.rstrip("/")]):
        try: os.chown(x, uid, gid)
        except OSError: pass
def person_paths(label, short, d=None):
    """Cartelle host di una persona nuova (struttura 5/11/2026): <documenti>/<Persona>/iCloud/{iCloud Drive, Note, Promemoria…},
    foto in <foto>/<Persona>/iCloud/Personale, configurazione in <appdata>/iclouddr-<nome breve>."""
    d = d or destinations(); doc = d.get("documents", "").rstrip("/")
    return {"person": f"{doc}/{label}", "pim": f"{doc}/{label}/iCloud", "drive": f"{doc}/{label}/iCloud/iCloud Drive",
            "photos": f"{d.get('photos', '').rstrip('/')}/{label}/iCloud/Personale", "appdata": f"{d.get('appdata', '').rstrip('/')}/iclouddr-{short.lower()}"}
def new_drive(c, f, name, short):
    ok, msg = create_drive(c, f, name, short); flash(msg)
    return redirect(url_for("index") if ok else url_for("new"))
ICLOUDDR_TPL = """<?xml version="1.0"?>
<Container version="2">
  <Name>{cont}</Name>
  <Repository>{image}</Repository>
  <Registry>https://github.com/sidimam/iclouddr/pkgs/container/iclouddr</Registry>
  <Network>bridge</Network>
  <Shell>sh</Shell>
  <Privileged>false</Privileged>
  <Support>https://github.com/sidimam/iclouddr</Support>
  <Project>https://github.com/sidimam/iclouddr</Project>
  <Overview>Scarica iCloud Drive di {label} in {drive}{photos_overview} (solo download). Primo accesso Apple dalla GUI di iCloud Control oppure dal terminale: docker exec -it {cont} accesso-apple</Overview>
  <Category>Backup: Cloud:</Category>
  <WebUI/>
  <Icon>{icon}</Icon>
  <ExtraParams>--label net.unraid.docker.managed=dockerman</ExtraParams>
  <Config Name="Config" Target="/config" Default="{appdata}" Mode="rw" Description="config.yaml, sessione 2FA, log" Type="Path" Display="always" Required="true" Mask="false">{appdata}</Config>
  <Config Name="iCloud Drive" Target="/icloud/drive" Default="{drive}" Mode="rw" Description="Destinazione dei file" Type="Path" Display="always" Required="true" Mask="false">{drive}</Config>
  <Config Name="Config file" Target="ENV_CONFIG_FILE_PATH" Default="/config/config.yaml" Mode="" Description="Senza questa variabile l'app legge /app/config.yaml" Type="Variable" Display="advanced" Required="true" Mask="false">/config/config.yaml</Config>
  <Config Name="PUID" Target="PUID" Default="99" Mode="" Description="" Type="Variable" Display="advanced" Required="false" Mask="false">{uid}</Config>
  <Config Name="PGID" Target="PGID" Default="100" Mode="" Description="" Type="Variable" Display="advanced" Required="false" Mask="false">{gid}</Config>
  <Config Name="TZ" Target="TZ" Default="{tz}" Mode="" Description="" Type="Variable" Display="advanced" Required="false" Mask="false">{tz}</Config>
  <Config Name="Note, promemoria (PIM)" Target="/icloud/pim" Default="{pim}" Mode="rw" Description="Modulo PIM: Note/ (HTML) e Promemoria/ (JSON e testo), sola lettura da iCloud" Type="Path" Display="always" Required="false" Mask="false">{pim}</Config>
  <Config Name="Cartella della persona (account collegati)" Target="/icloud/persona" Default="{person}" Mode="rw" Description="Posta, calendari e contatti degli account collegati: una sottocartella per account" Type="Path" Display="always" Required="false" Mask="false">{person}</Config>
  <Config Name="PIM attivo" Target="PIM_ENABLED" Default="1" Mode="" Description="0 = solo iclouddr originale" Type="Variable" Display="always" Required="false" Mask="false">1</Config>
  <Config Name="Apple ID" Target="APPLE_ID" Default="" Mode="" Description="al primo avvio senza config.yaml il container la genera da qui (iclouddr 0.2.14)" Type="Variable" Display="always" Required="false" Mask="false">{apple}</Config>
  <Config Name="Persona" Target="PERSONA" Default="" Mode="" Description="nome della persona nelle cartelle e nella configurazione generata" Type="Variable" Display="advanced" Required="false" Mask="false">{label}</Config>
  <Config Name="Cartelle da non scaricare" Target="ICLOUD_IGNORE" Default="" Mode="" Description="separate da virgola, solo per la configurazione generata al primo avvio" Type="Variable" Display="advanced" Required="false" Mask="false">{ignore}</Config>
  <Config Name="PIM ogni (secondi)" Target="PIM_INTERVAL" Default="86400" Mode="" Description="intervallo fra un giro e l altro di note e promemoria" Type="Variable" Display="advanced" Required="false" Mask="false">86400</Config>
  <Config Name="Contatti ogni (secondi)" Target="PIM_CONTACTS_INTERVAL" Default="86400" Mode="" Description="intervallo fra un giro e l altro dei contatti" Type="Variable" Display="advanced" Required="false" Mask="false">86400</Config>
{photos_cfg}</Container>
"""
ICLOUDDR_TPL_PHOTOS = """  <Config Name="Foto personali" Target="/icloud/photos/personale/all" Default="{photos}" Mode="rw" Description="Libreria PrimarySync, cartelle %Y/%m" Type="Path" Display="always" Required="false" Mask="false">{photos}</Config>
"""
def create_drive(c, f, name, short):
    """Nuovo container iclouddr (mandarons/icloud-drive + modulo PIM): cartelle, config.yaml, template Unraid, container.
    Ritorna (riuscito, messaggio). Il primo accesso Apple si fa dalla GUI (procedura guidata o scheda della persona) o dal terminale."""
    apple = f.get("apple_id", "").strip(); chat = f.get("chat_id", "").strip()
    label = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", f.get("label", name)).strip(" .") or name
    if not name or not short or not apple or name in c["users"]: return False, _("Dati mancanti o nome già usato")
    if not valid_apple(apple): return False, _("Apple ID non valido: scrivi l'indirizzo email (o il numero di telefono) dell'account Apple")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,40}", short) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,60}", name):
        return False, _("Nome o nome breve non validi (lettere, numeri, . _ -)")
    if chat and not re.fullmatch(r"-?\d{4,20}", chat): return False, _("Chat Telegram non valida")
    pp = person_paths(label, short); d = c.get("defaults", {}); uid, gid = int(d.get("user_id", 99)), int(d.get("group_id", 100))
    tz = os.environ.get("TZ") or d.get("tz") or "UTC"
    dest_host = (f.get("drive_dest", "") or pp["drive"]).strip().rstrip("/")
    photos = f.get("photos") == "on"; photos_host = (f.get("photos_dest", "") or pp["photos"]).strip().rstrip("/")
    ignore = [x.strip() for x in f.get("ignore", "").split(",") if x.strip()]
    cont = f"iclouddr-{short.lower()}"; host_appdata = pp["appdata"]
    if inspect(cont): return False, _("Esiste già un container {a0}: scegli un altro nome breve", a0=cont)
    # Dalla 3.8 i container nuovi usano l'immagine con il modulo PIM: note e promemoria in <persona>/iCloud, account collegati
    # nella cartella della persona.
    image = os.environ.get("ICLOUDDR_IMAGE", ICLOUDDR_DEFAULT_IMAGE)
    person_host = pp["person"]; pim_host = pp["pim"]
    if not host_appdata.startswith("/"): return False, _("Cartella appdata dei container non trovata: indicala in config.json («destinations»)")
    for h in [dest_host, person_host] + ([photos_host] if photos else []):
        if not h.startswith("/") or not reachable(h):
            return False, _("{a0} non è in una cartella che iCloud Control vede ({a1}): scegli una cartella lì sotto o aggiungi il percorso ai mount del suo template", a0=h or "—", a1=", ".join(s for s, _t in data_mounts()) or "—")
    for path in [host_to_local(dest_host), host_to_local(pim_host)] + ([host_to_local(photos_host)] if photos else []):
        mkdirs_owned(path, uid, gid)
    # 3.54.0: appdata non è più montata intera. Se la cartella della persona non si vede da qui, config.yaml la scrive il
    # container al primo avvio da APPLE_ID, PERSONA e ICLOUD_IGNORE (iclouddr ≥ 0.2.14, stessa make_config.py)
    appdata_here = reachable(host_appdata)
    if appdata_here:
        appdata = host_to_local(host_appdata); mkdirs_owned(appdata, uid, gid)
        import iclouddr_config   # configurazione unica (= sidimam/iclouddr unraid/make_config.py): uguale per tutti
        cfg_text = iclouddr_config.make(cont, label, apple, ignore=ignore)
        if not photos: cfg_text = cfg_text.split("photos:\n")[0]
        open(os.path.join(appdata, "config.yaml"), "w").write(cfg_text)
        try: shutil.chown(os.path.join(appdata, "config.yaml"), uid, gid)
        except (LookupError, OSError): pass
    icon = "https://raw.githubusercontent.com/sidimam/icloud-control/main/assets/icloud-drive.png"   # quadrata 256x256 (l'icona dashboard-icons è 797x512 e Unraid la deforma)
    X = html.escape
    tpl = ICLOUDDR_TPL.format(cont=cont, image=X(image), label=X(label), drive=X(dest_host), appdata=X(host_appdata), uid=uid, gid=gid, tz=X(tz), pim=X(pim_host),
                              apple=X(apple), ignore=X(",".join(ignore)),
                              person=X(person_host), icon=icon, photos_overview=f" e le foto personali in {X(photos_host)}" if photos else "",
                              photos_cfg=ICLOUDDR_TPL_PHOTOS.format(photos=X(photos_host)) if photos else "")
    try: open(tpl_path(cont), "w").write(tpl); tpl_ok = True
    except OSError as e: print(f"template Unraid di {cont} non scritto: {e}", flush=True); tpl_ok = False   # fuori da Unraid la cartella dei template può mancare
    if DOCKER_VIA_PROXY:
        # 3.54.0 (passo 3): il proxy del socket non lascia creare container (il corpo della richiesta deciderebbe mount e
        # privilegi). Il modello è pronto: il container lo crea Unraid, e iCloud Control vede la sua cartella appdata solo
        # dopo che la si aggiunge ai suoi mount.
        if not tpl_ok: return False, _("Modello Unraid di {a0} non scritto: controlla la cartella dei modelli", a0=cont)
        c["users"][name] = {"type": "iclouddrive", "container": cont, "label": label, "chat_id": chat, "apple_id": apple}; c.setdefault("aliases", {})[short.lower() + "-drive"] = name; save(c)
        msg = _("Modello {a0} pronto. Crea il container da Unraid: Docker › Aggiungi container › modello «{a0}» › Applica.", a0=cont)
        if not appdata_here:
            msg += " " + _("Poi aggiungi a iCloud Control il percorso {a1} → /appdata/{a0} (Modifica › Aggiungi percorso), così ne legge lo stato.", a0=cont, a1=host_appdata)
        return True, msg + " " + _("Infine il primo accesso Apple dalla scheda della persona o con docker exec -it {a0} accesso-apple.", a0=cont)
    photos_mount = ["-v", photos_host + ":/icloud/photos/personale/all"] if photos else []
    rc, out, err = sh(["docker", "run", "-d", "--name", cont, "--restart", "unless-stopped", "--label", "net.unraid.docker.managed=dockerman",
                       "-e", f"PUID={uid}", "-e", f"PGID={gid}", "-e", f"TZ={tz}", "-e", "ENV_CONFIG_FILE_PATH=/config/config.yaml",
                       "-e", f"APPLE_ID={apple}", "-e", f"PERSONA={label}", "-e", "ICLOUD_IGNORE=" + ",".join(ignore),
                       "-v", host_appdata + ":/config", "-v", dest_host + ":/icloud/drive", *photos_mount,
                       "-v", pim_host + ":/icloud/pim", "-v", person_host + ":/icloud/persona", "-e", "PIM_ENABLED=1",
                       "--label", f"net.unraid.docker.icon={icon}", image], 300)
    if rc != 0: return False, _("docker run fallito: {a0}", a0=err[-300:])
    c["users"][name] = {"type": "iclouddrive", "container": cont, "label": label, "chat_id": chat, "apple_id": apple}; c.setdefault("aliases", {})[short.lower() + "-drive"] = name; save(c)
    return True, _("{a0} creato. Manca il primo accesso Apple: dalla scheda della persona («Primo accesso Apple») oppure dal terminale di Unraid con docker exec -it {a1} accesso-apple. Poi #{a2} auth e #{a2} 123456 funzionano anche dal bot.", a0=cont, a1=cont, a2=name)
# ---- riavvio automatico dei giri bloccati (2.5). mandarons/icloud-drive a volte resta appeso su una connessione morta (CLOSE_WAIT)
# a metà giro: nessuna riga di log, rete e CPU ferme, e non riparte più da solo (visto il 3/11/2026: 13:26→17:19 e 17:19→21:38).
# Ogni AUTOHEAL_CHECK_S secondi, per ogni container iclouddr acceso con un giro in corso: se negli ultimi AUTOHEAL_IDLE_MIN minuti
# ha ricevuto meno di 5 MB, inviato meno di 100 KB (3.56.2) e usato meno di 1 s di CPU, oppure il giro dura da più di max(AUTOHEAL_MAX_CYCLE_H, 3 × l'ultimo) senza
# scaricare (meno di 50 MB negli ultimi AUTOHEAL_IDLE_MIN minuti), il container viene riavviato. Al massimo AUTOHEAL_MAX_RESTARTS riavvii in 6 ore per container, poi un avviso Telegram e basta.
AH_ON = os.environ.get("AUTOHEAL", "1") != "0"; AH_CHECK = int(os.environ.get("AUTOHEAL_CHECK_S", "120"))
AH_IDLE = int(os.environ.get("AUTOHEAL_IDLE_MIN", "10")); AH_MAXH = float(os.environ.get("AUTOHEAL_MAX_CYCLE_H", "4"))
AH_MAXR = int(os.environ.get("AUTOHEAL_MAX_RESTARTS", "3")); AH_FILE = os.path.join(APP_DIR, "state", "autoheal.json")
AH_IDLE_TX = 100_000   # 3.56.2: byte inviati in AUTOHEAL_IDLE_MIN minuti sotto cui un giro può dirsi fermo
_ah_samples = {}   # container -> [(ts, byte ricevuti, µs di CPU, byte inviati)]
_ah_started = {}   # container -> StartedAt dell'ultimo campione
def ah_events():
    try: return json.load(open(AH_FILE))
    except (FileNotFoundError, ValueError): return []
def ah_log(ev):
    evs = (ah_events() + [ev])[-200:]; os.makedirs(os.path.dirname(AH_FILE), exist_ok=True); json.dump(evs, open(AH_FILE, "w"), ensure_ascii=False, indent=1)
def ah_counters(c):
    """(byte ricevuti dal container, µs di CPU del solo programma iclouddr src/main.py, byte inviati dal container). Il traffico
    e la CPU del modulo PIM o un filo di keep-alive non devono far sembrare vivo un giro appeso (visto il 5/11/2026: ~1 KB/s in
    arrivo con il giro fermo da 2 h). I byte inviati (3.56.2) distinguono un elenco lento da un giro appeso: chi elenca manda una
    richiesta ogni 1-2 s (~1 MB in 10 min), chi aspetta su una connessione morta manda solo qualche ACK."""
    import shlex
    cmd = "cat /proc/net/dev; for p in /proc/[0-9]*; do grep -qs src/main.py $p/cmdline && cat $p/stat; done"
    rc, out, _ = dexec(c, cmd, 30)
    eth = next((l.split(":", 1)[1].split() for l in out.splitlines() if l.strip().startswith("eth0:")), None)
    try: rx, tx = (int(eth[0]), int(eth[8])) if eth else (None, None)
    except (IndexError, ValueError): rx = tx = None
    cpu = 0; found = False
    for l in out.splitlines():
        if ") " in l and l.split(" ", 1)[0].isdigit():
            f = l.rsplit(") ", 1)[1].split()
            try: cpu += (int(f[11]) + int(f[12])) * 10000; found = True   # tick di 10 ms → µs
            except (IndexError, ValueError): pass
    return (rx, cpu, tx) if rx is not None and found else None
def ah_check(name, u, c):
    ct = u["container"]; info = inspect(ct)
    if not info or not info["State"]["Running"]: _ah_samples.pop(ct, None); return
    started = info["State"].get("StartedAt", "")
    if _ah_started.get(ct) != started: _ah_samples.pop(ct, None); _ah_started[ct] = started   # ripartito: contatori da zero
    if d_auth_running(ct): return   # riautenticazione in corso: non toccare
    _log_cache.pop(ct, None); cyc = [x for x in sync_cycles(ct, 0) if x["running_min"] is not None]
    now = time.time(); k = ah_counters(ct)
    smp = _ah_samples.setdefault(ct, [])
    if k: smp.append((now, *k))
    smp[:] = [x for x in smp if now - x[0] <= AH_IDLE * 60 + AH_CHECK]
    if not cyc: return
    reason = None; run = max(x["running_min"] for x in cyc)
    long_ = max(AH_MAXH * 60, 3 * max((x["last_min"] or 0) for x in cyc))
    full = len(smp) >= 2 and smp[-1][0] - smp[0][0] >= AH_IDLE * 60
    drx, dcpu, dtx = (smp[-1][1] - smp[0][1], (smp[-1][2] - smp[0][2]) / 1e6, smp[-1][3] - smp[0][3]) if full else (None, None, None)
    if full and (drx < 0 or dcpu < 0 or dtx < 0): _ah_samples.pop(ct, None); return   # contatori azzerati: ricomincia a misurare
    # 3.19.4: oltre il limite si riavvia solo se il giro non sta scaricando: l'8/11 il limite di 4 h ha interrotto un giro di
    # una persona che scaricava gigabyte (una cartella di lavoro appena sincronizzata), e il giro dopo ricominciava da capo.
    if run > long_ and not (full and drx >= 50_000_000): reason = f"giro {cyc[0]['kind']} in corso da {run} min (limite {int(long_)})"
    # 3.56.2: «fermo» solo se il container non manda quasi niente. Il 14 e il 16/12 la regola ha riavviato 6 volte un giro sano
    # di Simone che elencava le cartelle di Drive (una richiesta ogni 1-2 s, Apple lenta): 0,6-1,0 s di CPU e 0,2-3,8 MB
    # ricevuti in 10 min, ma ~1 MB inviato. Ogni riavvio rifaceva l'elenco da zero e il giro non arrivava mai in fondo.
    elif full and run >= AH_IDLE and dcpu < 1 and drx < 5_000_000 and dtx < AH_IDLE_TX:
        reason = f"giro {cyc[0]['kind']} fermo: il programma ha usato {dcpu:.1f} s di CPU in {AH_IDLE} min ({drx // 1000} KB ricevuti, {dtx // 1000} KB inviati)"
    # 3.19.4: tolta la regola «lento e quasi fermo» della 3.19.1 (doppio del solito + < 5 s di CPU e < 20 MB in 10 min). Mentre
    # elenca le cartelle iclouddr aspetta Apple a ogni richiesta e usa 2-4 s di CPU ogni 10 min ANCHE quando lavora: lo stack
    # campionato ogni 15 s l'8/11 mostrava un container su una cartella diversa a ogni campione. La regola riavviava giri sani
    # (3-4 volte al giorno, giro normale 53 min) e ogni riavvio rifaceva il giro da zero. Il blocco vero del 6/11 (risposte
    # di Apple a goccia) lo chiude ora iclouddr ≥ 0.2.8 da solo, dopo 300 s.
    if not reason: return
    recent = [e for e in ah_events() if e.get("container") == ct and e.get("action") == "restart" and now - e.get("ts", 0) < 6 * 3600]
    if len(recent) >= AH_MAXR:
        if not any(e.get("container") == ct and e.get("action") == "gave_up" and now - e.get("ts", 0) < 6 * 3600 for e in ah_events()):
            ah_log({"ts": now, "container": ct, "action": "gave_up", "reason": reason})
            if nset()["gave_up"]: notify(c, f"⚠️ {name}: {ct} si blocca di continuo ({len(recent)} riavvii automatici in 6 ore, ultimo motivo: {reason}). Per 6 ore non lo riavvio più in automatico: guarda iCloud Control (📜 Log).")
        return
    rc, _, err = sh(["docker", "restart", ct], 120); _ah_samples.pop(ct, None); _log_cache.pop(ct, None)
    ah_log({"ts": now, "container": ct, "action": "restart", "reason": reason, "ok": rc == 0})
    print(f"autoheal: {ct} riavviato ({reason})" if rc == 0 else f"autoheal: {ct} riavvio fallito: {err[-200:]}", flush=True)
    if nset()["restart"]: notify(c, f"🔁 {name}: {ct} riavviato in automatico ({reason})." if rc == 0 else f"❌ {name}: riavvio automatico di {ct} non riuscito.")
def ah_loop():
    while True:
        try:
            c = cfg(); notify_flush(c)
            for name, u in c["users"].items():
                if AH_ON and utype(u) == "iclouddrive":
                    try: ah_check(name, u, c)
                    except Exception as e: print(f"autoheal {name}: {e}", flush=True)
        except Exception as e: print(f"autoheal: {e}", flush=True)
        time.sleep(AH_CHECK)
def ah_view(ct):
    evs = [e for e in ah_events() if e.get("container") == ct]
    for e in evs: e["when"] = datetime.datetime.fromtimestamp(e["ts"]).strftime("%d/%m %H:%M")
    # 3.31.0: la sospensione dura finché ci sono AH_MAXR riavvii nelle ultime 6 ore (stessa regola di ah_check); finita quella,
    # la scheda non la mostra più in rosso (prima «sospeso il 11/11» restava per settimane come ultimo evento).
    now = time.time(); rec = sorted(e["ts"] for e in evs if e["action"] == "restart" and now - e["ts"] < 6 * 3600)
    last = evs[-1] if evs else None; paused_until = ""
    if last and last["action"] == "gave_up" and len(rec) >= AH_MAXR:
        paused_until = datetime.datetime.fromtimestamp(rec[-AH_MAXR] + 6 * 3600).strftime("%d/%m %H:%M")
    return {"last": last, "paused_until": paused_until, "n24": sum(1 for e in evs if e["action"] == "restart" and now - e["ts"] < 86400)}

# ---- scheda Amministrazione (3.0): profili, password, 2FA, notifiche. Riservata ai profili con ruolo admin.
def _admin_only():
    if not (me() and accounts.is_admin(me())) and accounts.any_password(): abort(403)
def _admin_ctx():
    """Dati delle sezioni di amministrazione, mostrate dalla 3.23 dentro «Il mio profilo» per i profili admin."""
    ps = accounts.profiles()
    n_adm = sum(1 for p in ps.values() if p.get("role") == "admin")   # 3.49.0: si elimina ogni profilo tranne il proprio e l'ultimo amministratore
    rows = [{"name": n, "p": p, "icloud": _icloud_of(n), "role": accounts.ROLES.get(p.get("role"), p.get("role")),
             "deletable": n != me() and not (p.get("role") == "admin" and n_adm < 2)} for n, p in sorted(ps.items(), key=lambda x: (x[0] != accounts.ADMIN, x[0]))]
    try: idx_by, idx_runs = SI.stats()
    except Exception: idx_by, idx_runs = {}, {}
    idx = sorted(((k[1], KIND_NAMES.get(k[0], k[0]), v) for k, v in idx_by.items()))
    last = max((r["finished"] for r in idx_runs.values()), default=0); errs = [f"{k}: {r['error']}" for k, r in idx_runs.items() if r.get("error")]
    imm = immich_cfg(); hosts = {h: (p, a) for p, a, h in photo_libraries()}
    immich = {"url": imm.get("url"), "libs": [(hosts[h][0], hosts[h][1], bool((imm.get("libs") or {}).get(h, {}).get("key"))) for h in hosts]}
    immich["on"] = any(k for _p, _a, k in immich["libs"]); immich["n"] = sum(1 for _p, _a, k in immich["libs"] if k)
    log_srcs = [("dashboard", "iCloud Control")] + [(n, f"{u.get('label', n)} · {u['container']}") for n, u in cfg()["users"].items()]
    wk = {**WK.conf(), "ready": WK.ready(_team_id()), "team": _team_id(), "key": os.path.exists(WK.KEY)}
    try: sec = posture()
    except Exception as e: sec = None; print(f"sicurezza: {type(e).__name__}: {e}", flush=True)
    return dict(vg=VG.view(), sec=sec, oauth=OL.view(), oauth_host=request.host, wk=wk, immich=immich, log_srcs=log_srcs, rows=rows, n=nset(), mail={"ready": MAIL.ready(), "from": MAIL.conf()["from"]}, default_chat=cfg().get("default_chat_id", ""), roles=accounts.ROLES, geocode=_settings().get("geocode", False),
                           idx=idx, idx_last=ago(datetime.datetime.fromtimestamp(last)) if last else "", idx_errs=errs, idx_db=os.path.getsize(SI.DB) if os.path.exists(SI.DB) else 0, fmt_size=_fmt_size)
@app.route("/admin")
def admin():
    _admin_only(); return redirect(url_for("account") + "#amministrazione")
# Log (3.12): ricerca e filtri sui log della dashboard e dei container iCloud, dalla scheda Amministrazione
LOG_PARTS = {"drive": r"drive|Drive", "photos": r"photo|Photo|foto", "pim": r" PIM ::|pim", "accounts": r"posta|calendario|contatti|mbsync|vdirsyncer|IMAP",
             "index": r"indice|index", "autoheal": r"autoheal|riavvio|restart", "auth": r"2FA|auth|sessione|session|login"}
LOG_SINCE = {"1h": "1h", "6h": "6h", "24h": "24h", "72h": "72h", "7d": "168h"}
@app.route("/admin/logs.json")
def admin_logs():
    _admin_only(); a = request.args
    src = a.get("src", "dashboard")
    if src == "dashboard": ct = os.environ.get("HOSTNAME", "icloud-control")
    else: ct = (cfg()["users"].get(src) or abort(404))["container"]
    since = LOG_SINCE.get(a.get("since", "24h"), "24h"); n = min(max(int(a.get("n", "500") or 500), 50), 5000)
    rc, out, err = sh(["docker", "logs", "--since", since, "--tail", "200000", ct], 90, merge=True)
    lines = [ANSI.sub("", l) for l in (out or err).splitlines()]
    lvl_f = a.get("level", ""); part = LOG_PARTS.get(a.get("part", "")); q = a.get("q", "").strip(); noise = a.get("noise") == "1"
    try: qre = re.compile(q, re.I) if q and a.get("regex") == "1" else None
    except re.error as e: return {"error": _("Espressione non valida: {a0}", a0=str(e)), "lines": [], "total": 0, "hidden": 0}
    rows, hidden = [], 0
    for l in lines:
        if not noise and NOISE.search(l): hidden += 1; continue
        lvl = "bad" if re.search(r"\bERROR\b|ERRORE|Traceback|Exception|CRITICAL", l) else "warn" if re.search(r"\bWARNING\b|WARN|⚠", l) else ""
        if lvl_f == "bad" and lvl != "bad": continue
        if lvl_f == "warn" and not lvl: continue
        if part and not re.search(part, l): continue
        if q and not (qre.search(l) if qre else q.lower() in l.lower()): continue
        rows.append([lvl, l])
    total = len(rows); rows = rows[-n:]
    if a.get("order") == "desc": rows.reverse()
    return {"lines": rows, "total": total, "hidden": hidden, "container": ct, "src_lines": len(lines)}
@app.post("/admin/profile/<name>/<action>")
def admin_profile(name, action):
    _admin_only(); f = request.form
    if not accounts.get(name): abort(404)
    if action == "password":
        if len(f.get("new", "")) < 8: flash(_("La password deve avere almeno 8 caratteri"))
        else: accounts.set_password(name, f["new"]); flash(_("Password di {a0} impostata", a0=name))
    elif action == "totp_off": accounts.update(name, totp="", totp_on=False, recovery=[]); flash(_("Verifica in due passaggi di {a0} disattivata", a0=name))
    elif action == "role":
        role = f.get("role")
        if role not in accounts.ROLES: abort(400)
        if name == accounts.ADMIN and role != "admin": flash(_("Il profilo admin resta amministratore"))
        elif role != "admin" and accounts.admins() == [name]: flash(_("Serve almeno un amministratore"))
        else: accounts.update(name, role=role); flash(_("Ruolo di {a0}: {a1}", a0=name, a1=_(accounts.ROLES[role])))
    elif action == "telegram":
        chat = f.get("chat", "").strip()
        if chat and not re.fullmatch(r"\d{4,15}", chat): flash(_("La chat privata è un numero (es. 141880239)"))
        else: accounts.update(name, telegram=chat); flash(_("Chat Telegram di {a0} salvata", a0=name) if chat else _("Chat Telegram di {a0} rimossa", a0=name))
    elif action == "delete":
        if name == me(): flash(_("Non puoi eliminare il profilo con cui sei entrato"))
        elif not accounts.remove(name): flash(_("Serve almeno un amministratore: questo profilo non si può eliminare"))   # 3.49.0: anche «admin»
        else: flash(_("Profilo {a0} eliminato", a0=name))
    else: abort(404)
    return redirect(url_for("account") + "#amministrazione")
@app.post("/admin/profile/new")
def admin_profile_new():
    _admin_only(); f = request.form; name = f.get("name", "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,31}", name): flash(_("Nome profilo non valido (lettere minuscole, numeri, . _ -)"))
    elif f.get("new") and len(f["new"]) < 8: flash(_("La password deve avere almeno 8 caratteri"))
    elif f.get("role", "user") not in accounts.ROLES: abort(400)
    elif not accounts.add(name, f.get("role", "user"), f.get("new", "")): flash(_("Il profilo {a0} esiste già", a0=name))   # 3.45.0 (M5): «Utente» se non si sceglie
    else: flash(_("Profilo {a0} creato", a0=name) if f.get("new") else _("Profilo {a0} creato: impostagli una password per farlo entrare", a0=name))
    return redirect(url_for("account") + "#amministrazione")
@app.post("/admin/weatherkit")
def admin_weatherkit():
    """3.35.0: chiave Apple WeatherKit per il meteo del Riepilogo (facoltativa, senza resta Open-Meteo)."""
    _admin_only(); f = request.form; to = url_for("account") + "#amministrazione"
    if f.get("action") == "off":
        try: os.remove(WK.CONF)
        except FileNotFoundError: pass
        _WX.update(t=0, v=None); flash(_("Meteo: torna a Open-Meteo")); return redirect(to)
    up = request.files.get("p8")
    try: WK.save(up.read(4097) if up else b"", f.get("key_id", "").strip().upper(), f.get("service_id", "").strip())
    except RuntimeError as e: flash(_("WeatherKit: {a0}", a0=str(e))); return redirect(to)
    if not _team_id(): flash(_("WeatherKit: manca il Team ID (Spedizioni → Configura)")); return redirect(to)
    try:
        W = site_conf(); _weather_apple(W); _WX.update(t=0, v=None); flash(_("WeatherKit attivo: il meteo del Riepilogo viene da Apple"))
    except Exception as e:
        flash(_("Chiave salvata, ma Apple non risponde: {a0}", a0=f"{type(e).__name__} {str(e)[:150]}"))
    return redirect(to)
# ---- Viaggi (3.60.0): il WAF di Cloudflare si apre ai paesi di un viaggio e si richiude alla fine, vedi viaggi.py
import viaggi as VG
def _vg_back(): return redirect(url_for("account") + "#viaggi")
@app.post("/admin/viaggi")
def admin_viaggi():
    _admin_only(); f = request.form; a = f.get("action", "")
    try:
        if a == "add":
            t = VG.add_trip(f.get("start", ""), f.get("end", ""), f.get("countries", ""), f.get("note", ""))
            flash(_("Viaggio salvato: {a0} si aprono dal {a1} al {a2}", a0=", ".join(t["countries"]), a1=_vg_day(VG.window(t)[0]), a2=_vg_day(VG.window(t)[1])))
        elif a == "remove":
            if VG.remove_trip(f.get("id", "")): flash(_("Viaggio rimosso: Cloudflare si allinea fra pochi secondi"))
        elif a in ("close", "reopen"):   # 3.61.0: «Richiudi subito» / «Riapri i viaggi», con allineamento immediato
            VG.set_paused(a == "close"); r = VG.sync(_vg_notify, lambda x: print(x, flush=True))
            flash((_("Regole richiuse: Cloudflare ammette solo {a0}", a0=", ".join(r.get("countries") or [])) if a == "close"
                   else _("Viaggi riaperti: Cloudflare ammette {a0}", a0=", ".join(r.get("countries") or []))) if r.get("ok")
                  else _("Allineamento non riuscito: {a0}", a0=_(r.get("error", ""))))
        elif a == "sync":
            r = VG.sync(_vg_notify, lambda x: print(x, flush=True))
            flash(_("Cloudflare allineato: ammessi {a0}", a0=", ".join(r.get("countries") or [])) if r.get("ok") else _("Allineamento non riuscito: {a0}", a0=_(r.get("error", ""))))
        else: abort(400)
    except (ValueError, VG.CFError) as e:
        flash(_(str(e)))
    return _vg_back()
@app.post("/admin/impostazioni")
def admin_impostazioni():
    """3.60.0: Impostazioni generali, per ora il token API di Cloudflare (usato da Viaggi). Il valore non torna mai in pagina."""
    _admin_only(); f = request.form; a = f.get("action", "")
    try:
        if a == "cf_token":
            z, n = VG.save_token(f.get("token", ""), f.get("zone_id", ""), log=lambda x: print(x, flush=True)); flash(_("Token di Cloudflare salvato: zona {a0}, {a1} regole che filtrano per paese", a0=z, a1=n))
        elif a == "cf_verify":
            z, n, w = VG.verify_token()
            flash(_("Token valido: zona {a0}, {a1} regole che filtrano per paese, modifica verificata", a0=z, a1=n) if w else _("Token valido: zona {a0}, {a1} regole che filtrano per paese", a0=z, a1=n))
        elif a == "cf_token_off":
            VG.remove_token(); flash(_("Token di Cloudflare rimosso"))
        else: abort(400)
    except (ValueError, VG.CFError) as e:
        flash(_(str(e)))
    return redirect(url_for("account") + "#impostazioni")
def _vg_day(d):
    d = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(d)
    return f"{d.day}/{d.month}"
def _vg_notify(text): notify(cfg(), text)
app.jinja_env.globals["vg_day"] = _vg_day
app.jinja_env.filters["flag"] = VG.flag
app.jinja_env.globals["vg_zone"] = lambda z: (z[:6] + "…" + z[-4:]) if re.fullmatch(r"[0-9a-f]{32}", z or "") else (z or "")
@app.post("/admin/notify")
def admin_notify():
    _admin_only(); f = request.form; q = f.get("quiet", "").strip()
    if q and not re.fullmatch(r"\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}", q): flash(_("Ore silenziose: usa il formato 23:00-07:30, oppure lascia vuoto")); return redirect(url_for("account") + "#amministrazione")
    ok, bad = MAIL.parse_recipients(f.get("email", ""))
    if bad: flash(_("Indirizzi email non validi: {a0}", a0=", ".join(bad))); return redirect(url_for("account") + "#amministrazione")
    save_nset({"chat": f.get("chat", "").strip(), "restart": f.get("restart") == "on", "gave_up": f.get("gave_up") == "on", "quiet": q,
               "services": f.get("services") == "on", "email": ", ".join(ok)}); flash(_("Notifiche salvate"))
    return redirect(url_for("account") + "#amministrazione")
@app.post("/admin/notify/test")
def admin_notify_test():
    _admin_only(); chat = notify_chat(cfg())
    if not tg_token() or not chat: flash(_("Manca il token del bot o la chat")); return redirect(url_for("account") + "#amministrazione")
    telegram(chat, f"🧪 Prova di iCloud Control da {me() or 'admin'}: le notifiche arrivano qui."); flash(_("Messaggio di prova inviato"))
    return redirect(url_for("account") + "#amministrazione")
@app.post("/admin/notify/test-email")
def admin_notify_test_email():
    _admin_only(); to = notify_emails()
    if not MAIL.ready(): flash(_("Invio email non configurato: mancano SMTP_HOST o SMTP_FROM")); return redirect(url_for("account") + "#amministrazione")
    if not to: flash(_("Nessun destinatario: scrivi almeno un indirizzo e salva")); return redirect(url_for("account") + "#amministrazione")
    try:
        MAIL.send(to, "iCloud Control: email di prova", f"Prova di iCloud Control da {me() or 'admin'}: gli avvisi automatici arrivano anche a questo indirizzo.\n\n— iCloud Control")
        flash(_("Email di prova inviata a {a0}", a0=", ".join(to)))
    except Exception as e:  # noqa: BLE001
        flash(_("Email non inviata: {a0}", a0=f"{type(e).__name__} {str(e)[:200]}"))
    return redirect(url_for("account") + "#amministrazione")

# ---- ricerca e schede dei dati (3.6): database «iclouddb» (SQLite FTS5) in /app/state/iclouddb.db, vedi search_index.py
import search_index as SI
from flask import send_file, Response
IDX_INTERVAL = int(os.environ.get("INDEX_INTERVAL", "900"))
KIND_NAMES = {"file": "File", "photo": "Foto", "note": "Note", "reminder": "Promemoria", "mail": "Posta", "event": "Calendario", "contact": "Contatti"}
# 3.42.0: icone e colori come nel Raccoglitore di famiglia (crm/colori.py: Note gialle, Promemoria blu, Calendario rosso, Contatti grigio)
KIND_ICONS = {"file": ("folder", "b-blue"), "photo": ("photo", "b-orange"), "note": ("note", "b-yellow"), "reminder": ("list", "b-blue"), "mail": ("mail", "b-blue"), "event": ("calendar", "b-red"), "contact": ("contacts", "b-gray")}
def idx_sources():
    out = []
    for n, u in cfg()["users"].items():
        if utype(u) != "iclouddrive": continue
        info = inspect(u["container"])
        if not info: continue
        m = mounts(info); dh = m.get("/icloud/drive", "")
        ph = m.get("/icloud/persona") or (os.path.dirname(dh) if dh else "")
        photos = [(os.path.basename(src.rstrip("/")) or dst, host_to_local(src), src) for dst, src in sorted(m.items()) if dst.startswith("/icloud/photos")]
        pers = m.get("/icloud/photos/personale/all", "").rstrip("/")   # 3.19.3: foto non iCloud in media/photos/<persona>/Archivio, personali
        if pers.endswith("/iCloud/Personale"):
            arch = pers[:-len("/iCloud/Personale")] + "/Archivio"
            if os.path.isdir(host_to_local(arch)): photos.append(("Archivio", host_to_local(arch), arch))
        out.append({"person": u.get("label", n), "user": n, "drive": (host_to_local(dh), dh) if dh else None, "photos": photos,
                    "person_dir": (host_to_local(ph), ph) if ph else None, "accounts": [acc_folder(a) for a in acc_load(u)]})   # cartella vera dell'account (iCloud, Gmail…), non l'etichetta
    return out
def idx_loop():
    time.sleep(60)
    while True:
        t = time.time()
        try: SI.run(idx_sources(), log=lambda x: print(x, flush=True)); print(f"indice: giro completato in {time.time() - t:.0f} s", flush=True); SI.agg_stale()
        except Exception as e: print(f"indice: {e}", flush=True)
        time.sleep(IDX_INTERVAL)
# ---- elementi condivisi (3.11): li segnala il modulo PIM di iclouddr ≥ 0.2.6 in pim-status.json («condivisi»)
_SHARED = {"t": 0, "v": {}}
def shared_map():
    """{persona: {"note": {file relativo}, "liste": {titolo}, "drive": [percorsi]}}, riletto ogni 2 minuti."""
    if time.time() - _SHARED["t"] < 120: return _SHARED["v"]
    out = {}
    for n, u in cfg()["users"].items():
        if utype(u) != "iclouddrive": continue
        info = inspect(u["container"])
        if not info: continue
        try: c = json.load(open(os.path.join(host_to_local(mounts(info).get("/config", "")), "pim-status.json"))).get("condivisi") or {}
        except (FileNotFoundError, ValueError, TypeError, OSError): continue
        out[u.get("label", n)] = {"note": set(c.get("note") or []), "liste": set(c.get("liste") or []),
                                  "drive": [d.get("path", "") for d in c.get("drive") or [] if d.get("path")]}
    _SHARED.update(t=time.time(), v=out); return out
def is_shared(r):
    """Nota, promemoria (della lista) o file di iCloud Drive (anche dentro una cartella condivisa) condiviso con altri."""
    s = shared_map().get(r.get("person"))
    if not s: return False
    x = r.get("x") or {}; kind = r.get("kind")
    if kind == "note": return x.get("rel") in s["note"]
    if kind == "reminder": return x.get("list") in s["liste"]
    if kind == "file": rel = x.get("rel", ""); return any(rel == p or rel.startswith(p + "/") for p in s["drive"])
    return False
def list_shared(person, name):
    return name in (shared_map().get(person) or {}).get("liste", ())
app.jinja_env.globals.update(is_shared=is_shared, list_shared=list_shared)
# ---- su iCloud o solo sul NAS (3.21): icona su ogni elemento di ogni scheda
# iclouddr ≥ 0.2.9 scrive a fine giro l'elenco dei file e delle foto presenti su iCloud (/config/elenco-icloud-{drive,foto}.json.gz,
# percorsi del container). Con remove_obsolete spento ciò che è stato cancellato da iCloud resta sul NAS: è quello che sta in una
# cartella sincronizzata ma non compare nell'elenco. Fuori dalle cartelle sincronizzate (Lavoro, iPhone, Archivio…) è solo sul NAS.
# Note e promemoria vengono riesportati per intero a ogni giro (sempre su iCloud); posta, calendari e contatti dipendono dall'account
# (iCloud o un altro servizio); un messaggio cancellato sul server resta nel Maildir con il flag T (mbsync: Sync Pull, Expunge None).
_ICL = {"t": 0, "roots": []}
def host_mapper(m):
    """Funzione percorso del container → percorso host per i mount m ({destinazione: sorgente}), dal mount più lungo.
    3.65.0: prima `_host_of` rifaceva max() e rstrip su tutti i mount per ciascuno dei ~200.000 percorsi di un elenco."""
    pre = sorted(((d.rstrip("/"), s.rstrip("/")) for d, s in m.items()), key=lambda x: -len(x[0]))
    def to_host(path):
        for d, s_ in pre:
            if path == d or path.startswith(d + "/"): return s_ + path[len(d):]
        return None
    return to_host
def _host_of(m, path): return host_mapper(m)(path)
_ELENCHI = {}   # file → (mtime, elenco di allinea.load_elenco): 3.65.0, un solo caricatore per icona «su iCloud» e Confronto
def elenco(f, m):
    """elenco-icloud-*.json.gz letto una volta per versione del file (prima lo leggevano due codici diversi, due volte)."""
    try: mt = os.path.getmtime(f)
    except OSError: return None
    hit = _ELENCHI.get(f)
    if hit and hit[0] == mt: return hit[1]
    v = AL.load_elenco(f, host_mapper(m)); _ELENCHI[f] = (mt, v); return v
def _cloud_sets(el):
    """(file, cartelle, quando, varianti) per l'icona di ogni elemento; calcolati la prima volta che servono."""
    if "_sets" not in el:
        files = el["files"]; dirs, alt = set(), {}
        for h in files:
            d = os.path.dirname(h); alt[(d, _stem(h))] = os.path.basename(h)
            while d and d not in dirs and d != "/": dirs.add(d); d = os.path.dirname(d)
        el["_sets"] = (files, dirs, el.get("when"), alt)
    return el["_sets"]
def _stem(h):
    """«IMG_3903__original__….HEIC» e «IMG_3903.HEIC» → «IMG_3903»: stessa foto con un altro schema di nomi."""
    return os.path.basename(h).split("__")[0].split(".")[0]
def icloud_roots():
    """[(radice host, (file, cartelle, quando) | None)] delle cartelle che iclouddr sincronizza da iCloud, dalla più lunga."""
    if time.time() - _ICL["t"] < 60: return _ICL["roots"]
    roots = []
    for n, u in cfg()["users"].items():
        if utype(u) != "iclouddrive": continue
        info = inspect(u["container"])
        if not info: continue
        m = mounts(info); conf = host_to_local(m.get("/config", ""))
        for kind, pre in (("drive", "/icloud/drive"), ("foto", "/icloud/photos")):
            f = os.path.join(conf, f"elenco-icloud-{kind}.json.gz")
            try: el = elenco(f, m)
            except Exception as e: print(f"elenco iCloud {u['container']} {kind}: {e}", flush=True); el = None
            data = _cloud_sets(el) if el else None
            for dst, src in m.items():
                if dst == pre or dst.startswith(pre + "/"): roots.append((src.rstrip("/"), data))
    roots.sort(key=lambda r: -len(r[0])); _ICL.update(t=time.time(), roots=roots); return roots
def cloud_of_host(h, is_dir=False, detail=False):
    """«icloud», «gone» (in una cartella sincronizzata ma non più su iCloud), «extra» (copia in più: su iCloud c'è con un altro
    nome), «local» (fuori da iCloud) o «unknown». Con detail=True restituisce (stato, nome su iCloud o "")."""
    out = lambda st, n="": (st, n) if detail else st
    for root, data in icloud_roots():
        if h == root or h.startswith(root + "/"):
            if data is None: return out("unknown")
            files, dirs, _w, alt = data
            if (h in dirs or h == root) if is_dir else (h in files): return out("icloud")
            other = None if is_dir or "__" not in os.path.basename(h) else alt.get((os.path.dirname(h), _stem(h)))   # solo varianti «nome__…»
            return out("extra", other) if other else out("gone")
    if is_dir and any(root.startswith(h.rstrip("/") + "/") for root, _d in icloud_roots()): return out("icloud")   # contiene la copia di iCloud
    return out("local")
def _local_to_host(p):
    for host, loc in sorted(self_mounts(), key=lambda x: -len(x[1])):
        if p == loc or p.startswith(loc + "/"): return host + p[len(loc):]
    return p
_ACCT = {"t": 0, "v": {}}
def _acc_types():
    if time.time() - _ACCT["t"] > 120:
        v = {}
        for n, u in cfg()["users"].items():
            if utype(u) != "iclouddrive": continue
            for a in acc_load(u): v[(u.get("label", n), acc_folder(a))] = a.get("type") or ""
        _ACCT.update(t=time.time(), v=v)
    return _ACCT["v"]
def cloud_state(r):
    """Stato «su iCloud» di una riga dell'indice: (stato, servizio)."""
    kind = r.get("kind"); x = r.get("x") or {}
    if kind in ("file", "photo"):
        st, other = cloud_of_host(r.get("path") or "", detail=True); return st, (other or "iCloud")
    if kind in ("note", "reminder"): return "icloud", "iCloud"
    acc = r.get("account") or ""; t = _acc_types().get((r.get("person"), acc))
    is_icloud = t == "icloud" or (t is None and acc.lower() == "icloud")
    if kind == "mail":
        fl = os.path.basename(x.get("local") or r.get("path") or "").rsplit(":2,", 1)
        if len(fl) == 2 and "T" in fl[1]: return "gone", acc
    return ("icloud" if is_icloud else "other"), acc
_CLOUD_SVG = {"icloud": '<path d="M7 18h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 9.3 4.4 4.4 0 0 0 7 18z" fill="currentColor" fill-opacity=".18"/>',
              "other": '<path d="M7 18h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 9.3 4.4 4.4 0 0 0 7 18z"/>',
              "unknown": '<path d="M7 18h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 9.3 4.4 4.4 0 0 0 7 18z" stroke-dasharray="2.5 2.2"/>',
              "gone": '<rect x="3.5" y="6" width="17" height="12" rx="2.5"/><path d="M7 14.5h4"/><circle cx="16.5" cy="14.5" r=".9" fill="currentColor"/><path d="M4 4l16 16"/>',
              "local": '<rect x="3.5" y="6" width="17" height="12" rx="2.5"/><path d="M7 14.5h4"/><circle cx="16.5" cy="14.5" r=".9" fill="currentColor"/>',
              "extra": '<path d="M7 18h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 9.3 4.4 4.4 0 0 0 7 18z"/><path d="M12 10.5v5M9.5 13h5"/>'}
def cloud_text(st, svc):
    return {"icloud": _("Su iCloud"), "other": _("Su {a0}, non su iCloud", a0=svc or _("un altro servizio")),
            "unknown": _("Su iCloud? Da verificare: iclouddr scrive l'elenco a fine giro"),
            "gone": _("Solo sul NAS: non è più su iCloud (cancellato là, la copia qui è rimasta)") if svc == "iCloud" or not svc else _("Solo sul NAS: cancellato dal server ({a0})", a0=svc),
            "local": _("Solo sul NAS: non è su iCloud"),
            "extra": _("Copia in più sul NAS: su iCloud c'è con un altro nome ({a0})", a0=svc)}[st]
# 3.65.0: anche le icone «su iCloud / solo su Unraid» (una per riga in Note, Posta, Ricerca) stanno in /icons.svg (st-<stato>);
# colore e allineamento in style.css (.cloud, .c-<stato>). Prima ogni riga aveva il disegno intero: 182 KB su 307 in Note.
ui._P.update({f"st-{k}": f'<g stroke-width="1.9">{v}</g>' for k, v in _CLOUD_SVG.items()})
def cloud_svg(st, title):
    t = html.escape(title)
    return Markup(f'<svg class="ic cloud c-{st}" width="1.05em" height="1.05em" role="img" aria-label="{t}"><title>{t}</title>'
                  f'<use href="/icons.svg?v={ui.ASSET_V}#st-{st}"/></svg>')
def cloud_icon(r):
    try: st, svc = cloud_state(r)
    except Exception: return ""
    return cloud_svg(st, cloud_text(st, svc))
def cloud_label(r):
    try: return cloud_text(*cloud_state(r))
    except Exception: return ""
app.jinja_env.globals.update(cloud_icon=cloud_icon, cloud_label=cloud_label)
# ---- filtri comuni delle schede (3.12): fq nome, fext estensione, fd1/fd2 date, fsort campo, fdir asc/desc
def _fday(s, end=False):
    try: return datetime.datetime.strptime(s, "%Y-%m-%d").timestamp() + (86399 if end else 0)
    except (ValueError, TypeError): return None
def _fdir(a, default):
    key = a.get("fsort") or default
    return key, (a.get("fdir") if a.get("fdir") in ("asc", "desc") else ("asc" if key == "name" else "desc"))
def filt_sql(a, names=("title",), date="date", size="size", ext="ext", default="date", sorts=None):
    """Condizioni e ordinamento SQL dai filtri della pagina."""
    where, args = [], []
    if a.get("fq"): where.append("(" + " or ".join(f"{n} like ?" for n in names) + ")"); args += [f"%{a['fq']}%"] * len(names)
    if a.get("fext") and ext: where.append(f"{ext}=?"); args.append(a["fext"].lower().lstrip("."))
    d1, d2 = _fday(a.get("fd1")), _fday(a.get("fd2"), True)
    if d1: where.append(f"{date} >= ?"); args.append(d1)
    if d2: where.append(f"{date} <= ?"); args.append(d2)
    key, d = _fdir(a, default)
    col = (sorts or {"date": date, "name": f"{names[0]} collate nocase", "size": size}).get(key, date)
    return where, args, f"{col} {d}"
def filt_py(rows, a, name, date=None, size=None, ext=None, default="date", keys=None):
    """Gli stessi filtri su un elenco già in memoria (note, promemoria, contatti)."""
    q = (a.get("fq") or "").lower()
    if q: rows = [r for r in rows if q in (name(r) or "").lower()]
    if a.get("fext") and ext: rows = [r for r in rows if (ext(r) or "") == a["fext"].lower()]
    d1, d2 = _fday(a.get("fd1")), _fday(a.get("fd2"), True)
    if date and (d1 or d2): rows = [r for r in rows if date(r) and (not d1 or date(r) >= d1) and (not d2 or date(r) <= d2)]
    key, d = _fdir(a, default)
    fn = (keys or {}).get(key) or {"name": lambda r: (name(r) or "").lower(), "date": lambda r: date(r) or 0 if date else 0, "size": lambda r: size(r) or 0 if size else 0}.get(key)
    if fn:   # per data, gli elementi senza data vanno in fondo in entrambi i versi
        empty = [r for r in rows if key == "date" and fn(r) in (None, "", 0)]; ids = {id(r) for r in empty}
        rows = sorted((r for r in rows if id(r) not in ids), key=fn, reverse=(d == "desc")) + empty
    return rows
def fts_ids(kind, q):
    """Identificativi degli elementi di quel tipo che contengono il testo (titolo e contenuto, come nella scheda Cerca)."""
    fq = SI.fts_query(q)
    if not fq: return None
    con = SI.connect()
    try: return {r[0] for r in con.execute("select i.id from fts join items i on i.id = fts.rowid where fts match ? and i.kind = ?", (fq, kind))}
    except sqlite3.OperationalError: return set()
    finally: con.close()
def allowed_persons():
    """Persone visibili: tutte per l'amministratore (o senza password), altrimenti solo quella del proprio container."""
    c = cfg()["users"]
    if not accounts.any_password() or accounts.is_admin(me()): return [u.get("label", n) for n, u in c.items()]
    own = _own_icloud(); return [c[own].get("label", own)] if own in c else []
PERSONAL_ALBUMS = {"Personale", "Archivio"}   # Archivio = foto non iCloud della persona (3.19.3); gli altri album di foto (es. Famiglia) sono librerie condivise, visibili a tutta la famiglia
def shared_albums():
    # 3.35.1: dalla cache dei conteggi (SI.agg), come le altre query aggregate delle pagine: prima ~0,5 s e più volte per pagina
    return [r["account"] for r in SI.agg("select distinct account from items where kind='photo' and account is not null order by account") if r["account"] not in PERSONAL_ALBUMS]
def _item(rid):
    con = SI.connect()
    try: r = con.execute("select * from items where id=?", (rid,)).fetchone()
    finally: con.close()
    if not r or (r["person"] not in allowed_persons() and not (r["kind"] == "photo" and r["account"] not in PERSONAL_ALBUMS)): abort(404)
    d = dict(r); d["x"] = json.loads(d.get("extra") or "{}"); return d
def _local_ok(p):
    p = os.path.realpath(p)
    return any(p.startswith(os.path.realpath(r) + "/") for r in ("/documents", "/photos"))
def _mark(snip):
    return Markup(html.escape(snip or "").replace("\x02", "<mark>").replace("\x03", "</mark>"))
@app.route("/search")
def search():
    a = request.args; persons = allowed_persons()
    kinds = [k for k in a.getlist("kind") if k in SI.KINDS] or list(SI.KINDS)
    person = a.get("person", ""); q = a.get("q", "").strip()
    where, args = [f"i.kind in ({','.join('?' * len(kinds))})"], list(kinds)
    sel_persons = [person] if person in persons else persons
    where.append(f"i.person in ({','.join('?' * len(sel_persons))})"); args += sel_persons
    if a.get("account"): where.append("i.account=?"); args.append(a["account"])
    if a.get("ext"): where.append("i.ext=?"); args.append(a["ext"].lower().lstrip("."))
    for fld, op in (("d1", ">="), ("d2", "<=")):
        if a.get(fld):
            try: where.append(f"i.date {op} ?"); args.append(datetime.datetime.strptime(a[fld], "%Y-%m-%d").timestamp() + (86399 if fld == "d2" else 0))
            except ValueError: pass
    for fld, op in (("min_kb", ">="), ("max_kb", "<=")):
        if a.get(fld, "").isdigit(): where.append(f"i.size {op} ?"); args.append(int(a[fld]) * 1024)
    if a.get("frm"): where.append("json_extract(i.extra,'$.from') like ?"); args.append(f"%{a['frm']}%")
    if a.get("to"): where.append("(json_extract(i.extra,'$.to') like ? or json_extract(i.extra,'$.cc') like ?)"); args += [f"%{a['to']}%"] * 2
    if a.get("att") == "1": where.append("json_array_length(json_extract(i.extra,'$.atts')) > 0")
    if a.get("att_name"): where.append("json_extract(i.extra,'$.atts') like ?"); args.append(f"%{a['att_name']}%")
    order = {"date": "i.date desc", "old": "i.date asc", "size": "i.size desc", "name": "i.title collate nocase"}.get(a.get("sort", ""), "")
    if order and a.get("fdir") in ("asc", "desc"): order = order.rsplit(" ", 1)[0] + " " + a["fdir"] if order.endswith(("asc", "desc")) else order + " " + a["fdir"]
    con = SI.connect(); rows = []; total = 0
    try:
        if q:
            fq = SI.fts_query(q)
            sql = f"select i.*, snippet(fts, -1, char(2), char(3), '…', 14) snip, bm25(fts) rank from fts join items i on i.id = fts.rowid where fts match ? and {' and '.join(where)} order by {order or 'rank'} limit 300"
            rows = con.execute(sql, [fq] + args).fetchall()
        else:
            rows = con.execute(f"select i.*, '' snip from items i where {' and '.join(where)} order by {order or 'i.date desc'} limit 300", args).fetchall()
        counts = {r["kind"]: r["n"] for r in SI.agg(f"select kind, count(*) n from items where person in ({','.join('?' * len(sel_persons))}) group by kind", sel_persons)}
        exts = [r["ext"] for r in SI.agg("select ext, count(*) n from items where kind='file' and ext!='' group by ext order by n desc limit 25")]
        accts = [r["account"] for r in SI.agg("select distinct account from items where account is not null order by account")]
    except sqlite3.OperationalError as e:
        flash(_("Ricerca non valida: {a0}", a0=str(e))); counts, exts, accts = {}, [], []
    finally: con.close()
    res = [{**dict(r), "x": json.loads(r["extra"] or "{}"), "snip": _mark(r["snip"])} for r in rows]
    return render_template("search.html", res=res, q=q, kinds=kinds, all_kinds=SI.KINDS, kind_names=KIND_NAMES, kind_icons=KIND_ICONS, persons=persons, person=person,
                           counts=counts, exts=exts, accts=accts, a=a, fmt_date=_fmt_date, fmt_size=_fmt_size)
def _fmt_date(ts, with_time=True):
    if not ts: return ""
    d = datetime.datetime.fromtimestamp(ts); return d.strftime("%d/%m/%Y %H:%M" if with_time and (d.hour, d.minute) != (0, 0) else "%d/%m/%Y")
def _fmt_size(n):
    if n is None: return ""
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024: return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"
@app.route("/item/<int:rid>")
def item(rid):
    d = _item(rid); body = ""
    if d["kind"] == "event" and d["x"].get("tz") and d.get("date"):   # ora dell'evento nel fuso in cui è stato creato
        try: d["tz_time"] = datetime.datetime.fromtimestamp(d["date"], __import__("zoneinfo").ZoneInfo(d["x"]["tz"])).strftime("%d/%m/%Y %H:%M")
        except Exception: pass
    if d["kind"] == "mail" and _local_ok(d["x"].get("local", "")):
        try:
            msg = email.message_from_binary_file(open(d["x"]["local"], "rb"), policy=email.policy.default)
            part = msg.get_body(preferencelist=("plain", "html")); body = part.get_content() if part else ""
            if part and part.get_content_type() == "text/html": d["html_mail"] = True
        except Exception as e: body = f"({e})"
    if d["kind"] in ("file", "photo"):   # anteprima nella pagina
        ext = (d.get("ext") or "").lower()
        d["thumbable"] = ext in IMG_EXT or ext in VID_EXT or ext == "pdf"
        d["preview"] = ("image" if ext in ("jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "bmp", "svg", "tif", "tiff", "dng", "avif") else
                        "pdf" if ext == "pdf" else
                        "video" if ext in ("mp4", "mov", "m4v", "webm", "3gp") else
                        "audio" if ext in ("mp3", "m4a", "aac", "wav", "ogg", "flac") else
                        "text" if ext in ("txt", "md", "csv", "json", "log", "xml", "yaml", "yml", "ini", "conf", "py", "sh", "js", "css", "html", "swift", "go", "ics", "vcf") else "")
        if d["preview"] == "text" and _local_ok(d["x"].get("local", "")):
            try: body = open(d["x"]["local"], "rb").read(200 * 1024).decode("utf-8", "replace")
            except OSError: d["preview"] = ""
    return render_template("item.html", d=d, body=body, page_trail=make_trail(TRAIL_KIND.get(d["kind"]), d.get("person"), d.get("title") or "—"), kind_names=KIND_NAMES, kind_icons=KIND_ICONS, fmt_date=_fmt_date, fmt_size=_fmt_size)
@app.route("/item/<int:rid>/raw")
def item_raw(rid):
    d = _item(rid); p = d["x"].get("local", "")
    if not _local_ok(p) or not os.path.isfile(p): abort(404)
    if d["kind"] == "note" or (d["kind"] == "mail" and request.args.get("html")):
        if d["kind"] == "mail":
            msg = email.message_from_binary_file(open(p, "rb"), policy=email.policy.default); part = msg.get_body(preferencelist=("html",)); content = part.get_content() if part else ""
        else:
            content = open(p, encoding="utf-8", errors="replace").read()
            # le immagini e gli allegati della nota stanno in _allegati/ accanto all'HTML: li serve /item/<id>/asset/
            content = re.sub(r'(src|href)="_allegati/', lambda m: f'{m.group(1)}="/item/{rid}/asset/_allegati/', content)
        r = Response(content, mimetype="text/html")
        # pagina isolata: niente script, niente immagini da Internet (solo quelle allegate alla nota)
        r.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
        return r
    r = send_file(p, as_attachment=request.args.get("dl") == "1", download_name=os.path.basename(p) if d["kind"] != "mail" else (d["title"] or "messaggio")[:60] + ".eml", conditional=True)
    r.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'unsafe-inline'; object-src 'self'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r
@app.route("/item/<int:rid>/asset/<path:sub>")
def item_asset(rid, sub):
    """Immagini e allegati delle note (cartella _allegati accanto all'HTML)."""
    d = _item(rid); base = os.path.dirname(d["x"].get("local", "")); p = os.path.realpath(os.path.join(base, sub))
    if d["kind"] != "note" or not p.startswith(os.path.realpath(base) + "/") or not os.path.isfile(p): abort(404)
    return send_file(p)
@app.route("/item/<int:rid>/att/<int:n>")
def item_att(rid, n):
    d = _item(rid); p = d["x"].get("local", "")
    if d["kind"] != "mail" or not _local_ok(p): abort(404)
    msg = email.message_from_binary_file(open(p, "rb"), policy=email.policy.default)
    parts = [x for x in msg.walk() if x.get_filename()]
    if n >= len(parts): abort(404)
    part = parts[n]; return Response(part.get_payload(decode=True) or b"", mimetype=part.get_content_type(), headers={"Content-Disposition": f'attachment; filename="{part.get_filename()}"'})
# ---- foto, miniature e metadati (3.9)
import hashlib, subprocess as _sp
THUMBS = os.path.join(APP_DIR, "state", "thumbs")
IMG_EXT = {"jpg", "jpeg", "png", "heic", "heif", "tif", "tiff", "webp", "gif", "bmp", "dng", "avif"}
VID_EXT = {"mov", "mp4", "m4v", "avi", "mkv", "3gp", "webm"}
AUD_EXT = {"mp3", "m4a", "aac", "wav", "flac", "ogg"}
_thumb_sem = threading.Semaphore(4)   # al massimo 4 miniature alla volta: il NAS serve anche Plex
def _cache_path(d, tag):
    h = hashlib.sha1(f"{d['path']}|{d.get('mtime')}|{d.get('size')}|{tag}".encode()).hexdigest()
    return os.path.join(THUMBS, h[:2], h + ".jpg")
THUMB_WARM = os.environ.get("THUMB_WARM", "1") != "0"
def thumb_warm_loop():
    """Prepara le miniature in background, dalle foto più recenti, a bassa priorità: la galleria e la mappa si aprono subito."""
    time.sleep(300)
    while True:
        done = 0
        try:
            con = SI.connect()
            rows = [dict(r) for r in con.execute("select id, path, mtime, size, ext, extra from items where kind in ('photo','file') order by date desc")]
            con.close()
            for d in rows:
                ext = (d["ext"] or "").lower()
                if not (ext in IMG_EXT or ext in VID_EXT or ext == "pdf"): continue
                out = _cache_path(d, 360)
                if os.path.exists(out): continue
                p = json.loads(d["extra"] or "{}").get("local", "")
                if not _local_ok(p): continue
                with _thumb_sem:
                    try: _make_jpeg(p, out, 360, ext, nice=True)
                    except Exception: pass
                done += 1
        except Exception as e: print(f"miniature: {e}", flush=True)
        if done: print(f"miniature: {done} preparate", flush=True)
        time.sleep(1800)
def _make_jpeg(src, out, size, ext, nice=False):
    os.makedirs(os.path.dirname(out), exist_ok=True); tmp = out + ".tmp.jpg"
    if ext in VID_EXT:
        for ss in ("1", "0"):
            r = _sp.run((["nice", "-n", "15"] if nice else []) + ["ffmpeg", "-v", "error", "-y", "-ss", ss, "-i", src, "-frames:v", "1", "-vf", f"scale='min({size},iw)':-2", tmp], capture_output=True, timeout=60)
            if r.returncode == 0 and os.path.exists(tmp): break
    else:
        _sp.run((["nice", "-n", "15"] if nice else []) + ["vipsthumbnail", src + ("[n=1]" if ext == "pdf" else ""), "--size", f"{size}x{size}", "-o", tmp + "[Q=80,strip]"], capture_output=True, timeout=60)
    if os.path.exists(tmp) and os.path.getsize(tmp) > 0: os.replace(tmp, out); return True
    return False
@app.route("/thumb/<int:rid>")
def thumb(rid):
    d = _item(rid); p = d["x"].get("local", ""); ext = (d.get("ext") or "").lower()
    size = 1600 if request.args.get("s") == "big" else 360
    if not _local_ok(p) or not (ext in IMG_EXT or ext in VID_EXT or ext == "pdf"): abort(404)
    out = _cache_path(d, size)
    if not os.path.exists(out):
        with _thumb_sem:
            if not os.path.exists(out) and not _make_jpeg(p, out, size, ext): abort(404)
    r = send_file(out, mimetype="image/jpeg"); r.headers["Cache-Control"] = "private, max-age=2592000"; return r
_meta_lock = threading.Lock()
@app.route("/meta/<int:rid>")
def meta(rid):
    """Metadati del file con exiftool (qualsiasi formato), raggruppati; in cache nell'indice."""
    d = _item(rid); p = d["x"].get("local", "")
    if not _local_ok(p) or not os.path.isfile(p): return {"groups": {}}
    con = SI.connect()
    try:
        con.execute("create table if not exists meta(path text primary key, mtime real, data text)")
        hit = con.execute("select data from meta where path=? and mtime=?", (d["path"], d.get("mtime"))).fetchone()
        if hit: return json.loads(hit["data"])
        r = _sp.run(["exiftool", "-j", "-G1", "-s", "-c", "%.6f", "-api", "LargeFileSupport=1", p], capture_output=True, text=True, timeout=60)
        try: raw = json.loads(r.stdout)[0]
        except Exception: raw = {}
        groups = {}
        for k, v in raw.items():
            if k in ("SourceFile",) or k.startswith("ExifTool:"): continue
            g, _, name = k.partition(":")
            if isinstance(v, str) and (v.startswith("(Binary data") or len(v) > 400): continue
            groups.setdefault(g or "File", {})[name or k] = v
        gps = None
        for g in groups.values():
            lat, lon = g.get("GPSLatitude"), g.get("GPSLongitude")
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)): gps = [lat, lon]; break
            if isinstance(lat, str) and isinstance(lon, str):
                try:
                    la = float(lat.split()[0]) * (-1 if lat.strip().endswith("S") else 1); lo = float(lon.split()[0]) * (-1 if lon.strip().endswith("W") else 1); gps = [la, lo]; break
                except ValueError: pass
        res = {"groups": groups, "gps": gps}
        con.execute("insert or replace into meta values(?,?,?)", (d["path"], d.get("mtime"), json.dumps(res, ensure_ascii=False))); con.commit()
        return res
    finally: con.close()
GEO_BATCH = int(os.environ.get("GEO_BATCH", "400"))
def geo_batch():
    """Un blocco: coordinate GPS e data di scatto di GEO_BATCH foto non ancora lette. Restituisce quante ne ha lette."""
    con = SI.connect()
    try:
            rows = con.execute("select id, extra from items where kind='photo' and geo is null limit ?", (GEO_BATCH,)).fetchall()
            if not rows: return 0
            paths = {}
            for r in rows:
                p = json.loads(r["extra"] or "{}").get("local", "")
                if _local_ok(p): paths[p] = r["id"]
            lst = os.path.join(APP_DIR, "state", "geo-list.txt"); open(lst, "w").write("\n".join(paths))
            out = _sp.run(["nice", "-n", "15", "exiftool", "-j", "-n", "-fast2", "-q", "-q", "-GPSLatitude", "-GPSLongitude", "-DateTimeOriginal", "-CreateDate", "-@", lst],
                          capture_output=True, text=True, timeout=1800).stdout
            try: data = {d["SourceFile"]: d for d in json.loads(out or "[]")}
            except ValueError: data = {}
            for p, rid in paths.items():
                d = data.get(p, {}); lat, lon = d.get("GPSLatitude"), d.get("GPSLongitude"); taken = None
                for k in ("DateTimeOriginal", "CreateDate"):
                    v = str(d.get(k) or "")
                    try: taken = datetime.datetime.strptime(v[:19], "%Y:%m:%d %H:%M:%S").timestamp(); break
                    except ValueError: pass
                if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))) or (lat == 0 and lon == 0): lat = lon = None
                if taken and taken > 0: con.execute("update items set lat=?, lon=?, geo=1, date=? where id=?", (lat, lon, taken, rid))
                else: con.execute("update items set lat=?, lon=?, geo=1 where id=?", (lat, lon, rid))
            con.execute("update items set geo=1 where kind='photo' and geo is null and id in (%s)" % ",".join(str(r["id"]) for r in rows))
            con.commit(); return len(rows)
    finally: con.close()
def geo_loop():
    """Legge coordinate e data di scatto delle foto a blocchi, finché ce ne sono; poi controlla ogni 10 minuti."""
    time.sleep(120)
    while True:
        try: time.sleep(3 if geo_batch() else 600)
        except Exception as e: print(f"geo: {e}", flush=True); time.sleep(300)
@app.route("/api/photo_geo")
def api_photo_geo():
    a = request.args; _p, _s, _w, where, args = _photo_scope(a); where = where + ["lat is not null"]
    if a.get("album"): where.append("account=?"); args.append(a["album"])
    if a.get("year", "").isdigit():
        y = int(a["year"]); where.append("date >= ? and date < ?"); args += [datetime.datetime(y, 1, 1).timestamp(), datetime.datetime(y + 1, 1, 1).timestamp()]
    con = SI.connect()
    try:
        pts = [[r["id"], round(r["lat"], 5), round(r["lon"], 5), 1 if r["ext"] in VID_EXT else 0] for r in con.execute(f"select id, lat, lon, ext from items where {' and '.join(where)} order by date desc", args)]
        todo = con.execute("select count(*) n from items where kind='photo' and geo is null").fetchone()["n"]
    finally: con.close()
    return {"points": pts, "pending": todo}
def _photo_scope(a):
    """«Tutti», una libreria condivisa (es. Famiglia, visibile a tutti) o una persona (le sue foto personali)."""
    persons = allowed_persons(); shared = shared_albums(); who = a.get("person", "")
    if who in shared: return persons, shared, who, ["kind='photo' and account=?"], [who]
    # 3.35.0: segnaposto '' e non null per l'elenco vuoto («not in (null)» vale NULL e scarterebbe tutto, come nel Riepilogo 3.34.0)
    sh = ",".join("?" * len(shared)) or "''"
    if who in persons: return persons, shared, who, [f"kind='photo' and person=? and account not in ({sh})"], [who] + shared
    return persons, shared, "", [f"kind='photo' and ((person in ({','.join('?' * len(persons))}) and account not in ({sh})) or account in ({sh}))"], persons + shared + shared
# ---- ricerca intelligente nelle foto (3.15): la fa Immich (CLIP sulle stesse foto, già analizzate), con una chiave API
# creata dall'utente in Immich e salvata qui in /app/state/immich.json (600). I percorsi di Immich (/external/…) diventano quelli
# dell'indice (cartella host delle foto) con IMMICH_PATH_MAP.
IMMICH_FILE = os.path.join(APP_DIR, "state", "immich.json")
IMMICH_MAP = [x.split("=", 1) for x in os.environ.get("IMMICH_PATH_MAP", "").split(",") if "=" in x]   # vuota = /external → cartella delle foto (immich_map)
def immich_cfg():
    try: d = json.load(open(IMMICH_FILE))
    except (FileNotFoundError, ValueError): d = {}
    d.setdefault("url", os.environ.get("IMMICH_URL", "")); return d
IMMICH_CT = os.environ.get("IMMICH_CONTAINER", "Immich"); IMMICH_DB_CT = os.environ.get("IMMICH_DB_CONTAINER", "Immich_PostgreSQL")
IMMICH_MODEL = os.environ.get("IMMICH_CLIP_MODEL", "ViT-B-32__openai")
def _immich_map(p):
    for src, dst in (IMMICH_MAP or [("/external", destinations().get("photos", ""))]):
        if not dst: continue
        if p.startswith(src.rstrip("/") + "/"): return dst.rstrip("/") + p[len(src.rstrip("/")):]
    return None
def immich_smart_all(q, size=500):
    """Ricerca su TUTTE le foto della famiglia (3.17): il testo diventa un vettore col motore CLIP di Immich e si cercano le foto
    più vicine nel suo database (pgvector), in sola lettura, tramite il socket Docker. L'API di Immich invece vede solo le foto
    dell'utente della chiave. None se Immich non è raggiungibile."""
    r = subprocess.run(["docker", "exec", IMMICH_CT, "curl", "-s", "-m", "60", "-X", "POST", "http://127.0.0.1:3003/predict",
                        "-F", json.dumps({"clip": {"textual": {"modelName": IMMICH_MODEL}}}).join(("entries=", "")), "--form-string", "text=" + q],
                       capture_output=True, text=True, timeout=90)
    if r.returncode != 0: return None
    try: vec = [float(x) for x in json.loads(json.loads(r.stdout)["clip"])]
    except Exception: return None
    lit = "[" + ",".join(f"{x:.7g}" for x in vec) + "]"
    sql = (f"select a.\"originalPath\" from (select \"assetId\", embedding <=> '{lit}' d from smart_search order by embedding <=> '{lit}' limit {int(size)}) s "
           "join asset a on a.id = s.\"assetId\" where a.\"deletedAt\" is null order by s.d;")
    r = subprocess.run(["docker", "exec", "-i", IMMICH_DB_CT, "psql", "-U", "postgres", "-d", "immich", "-At", "-v", "ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True, timeout=60)
    if r.returncode != 0: return None
    return [m for m in (_immich_map(l) for l in r.stdout.splitlines() if l) if m]
# 3.19: una chiave Immich (asset.read) per LIBRERIA di foto, aggiunta dalla scheda dell'utente con «+»:
# immich.json → {"url", "libs": {"<percorso host della libreria>": {"key", "user", "added"}}}. Le librerie con la chiave usano l'API
# ufficiale di Immich, quelle senza la lettura diretta dell'analisi: la ricerca copre sempre tutte le foto.
def immich_save(c):
    tmp = IMMICH_FILE + ".tmp"; fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh: json.dump(c, fh)
    os.replace(tmp, IMMICH_FILE)
def photo_libraries():
    """Tutte le librerie di foto dei container: [(persona, etichetta, percorso host)]."""
    return [(s["person"], album, host) for s in idx_sources() for album, _l, host in s.get("photos", [])]
def _immich_api(key, q, size):
    import urllib.request
    req = urllib.request.Request(immich_cfg()["url"].rstrip("/") + "/api/search/smart", method="POST", data=json.dumps({"query": q, "size": min(size, 1000), "page": 1}).encode(),
                                 headers={"Content-Type": "application/json", "Accept": "application/json", "x-api-key": key})
    items = json.loads(urllib.request.urlopen(req, timeout=60).read()).get("assets", {}).get("items", [])
    return [m for m in (_immich_map(it.get("originalPath") or "") for it in items) if m]
def immich_smart(q, size=500):
    """Percorsi (dell'indice) delle foto più simili al testo, dalla più vicina; None se Immich non è raggiungibile."""
    libs = immich_cfg().get("libs") or {}; hosts = [h for _p, _a, h in photo_libraries()]
    keyed = {h: v["key"] for h, v in libs.items() if v.get("key") and h in hosts}
    free = [h for h in hosts if h not in keyed]
    lists = []
    for host, key in keyed.items():   # ogni chiave: solo le foto della sua libreria
        try: lists.append([p for p in _immich_api(key, q, size) if p.startswith(host.rstrip("/") + "/")])
        except Exception as e: print(f"ricerca foto (chiave di {host}): {e}", flush=True); free.append(host)
    if free or not hosts:
        try:
            direct = immich_smart_all(q, size * 2 if keyed else size)
            if direct is not None:
                lists.append([p for p in direct if not keyed or any(p.startswith(h.rstrip("/") + "/") for h in free)] if hosts else direct)
            elif not lists: return None
        except Exception as e:
            print(f"ricerca foto (Immich diretto): {e}", flush=True)
            if not lists: return None
    out, seen = [], set()   # unione alternata: il primo di ogni libreria, poi il secondo…
    for row in __import__("itertools").zip_longest(*lists):
        for p in row:
            if p and p not in seen: seen.add(p); out.append(p)
    return out[:size]
@app.post("/u/<name>/immich/add")
def u_immich_add(name):
    u = cfg()["users"].get(name) or abort(404)
    if accounts.any_password() and not accounts.is_admin(me()) and _own_icloud() != name: abort(403)
    host = request.form.get("lib", ""); key = request.form.get("key", "").strip()
    mine = [h for p, _a, h in photo_libraries() if p == u.get("label", name)]
    if host not in mine or not re.fullmatch(r"[A-Za-z0-9_\-]{20,200}", key): flash(_("Scegli una libreria e incolla una chiave API valida")); return redirect(url_for("index") + f"#u-{name}")
    try: res = _immich_api(key, "foto", 50)
    except Exception as e: flash(_("Immich non accetta questa chiave: {a0}", a0=str(e)[:160])); return redirect(url_for("index") + f"#u-{name}")
    inlib = sum(1 for p in res if p.startswith(host.rstrip("/") + "/"))
    c = immich_cfg(); c.setdefault("libs", {})[host] = {"key": key, "user": name, "added": time.time()}; immich_save(c)
    lab = os.path.basename(host.rstrip("/"))
    flash(_("Chiave Immich salvata per {a0}", a0=lab) + (" · " + _("attenzione: la prova non ha trovato foto di questa libreria, forse la chiave è di un altro utente Immich") if res and not inlib else ""))
    return redirect(url_for("index") + f"#u-{name}")
@app.post("/u/<name>/immich/remove")
def u_immich_remove(name):
    if accounts.any_password() and not accounts.is_admin(me()) and _own_icloud() != name: abort(403)
    host = request.form.get("lib", ""); c = immich_cfg()
    if (c.get("libs") or {}).get(host, {}).get("user") in (name, None) or accounts.is_admin(me()) or not accounts.any_password():
        (c.get("libs") or {}).pop(host, None); immich_save(c); flash(_("Chiave Immich rimossa: questa libreria torna alla lettura diretta"))
    return redirect(url_for("index") + f"#u-{name}")
@app.post("/admin/immich")
def admin_immich():
    _admin_only(); c = immich_cfg(); c["url"] = (request.form.get("url") or c["url"]).strip().rstrip("/"); c.pop("key", None); c.pop("keys", None); immich_save(c)
    try: n = len(immich_smart("persone", 20) or []); flash(_("Ricerca nelle foto pronta: la prova ha trovato {a0} foto", a0=n))
    except Exception as e: flash(_("Immich non risponde: {a0}", a0=str(e)[:200]))
    return redirect(url_for("account") + "#amministrazione")
# ---- selettore dell'account (3.27.0): stesso menu in Posta, Calendario, Contatti, Promemoria, Note e Foto (_acctsel.html)
def acct_scope(base_where, base_args):
    """Account (persona, account, schede) dentro l'ambito della pagina e filtro SQL per quello scelto.
    acct = «Persona/Account» oppure «Persona/» (tutti gli account di quella persona); un valore fuori ambito si ignora."""
    acct = request.args.get("acct", ""); p, _sep, a = acct.partition("/")
    accts = [dict(r) for r in SI.agg(f"select person, account, count(*) n from items where {' and '.join(base_where)} group by person, account order by person, account", base_args)]
    w, wa = [], []
    if acct and any(x["person"] == p and (not a or x["account"] == a) for x in accts):
        w.append("person=?"); wa.append(p)
        if a: w.append("account=?"); wa.append(a)
    else: acct = ""
    return {"accts": accts, "acct": acct, "n_all": sum(x["n"] for x in accts)}, w, wa
@app.route("/photos")
def photos():
    a = request.args; persons, shared, person, where, args = _photo_scope(a)
    album = a.get("album", ""); what = a.get("what", "")
    try: page = max(0, int(a.get("page", "0")))
    except ValueError: page = 0
    A, aw, aa = acct_scope(list(where), list(args)); where += aw; args += aa
    if album: where.append("account=?"); args.append(album)   # vecchi collegamenti ?album=
    if what == "photo": where.append(f"ext in ({','.join('?' * len(IMG_EXT))})"); args += sorted(IMG_EXT)
    elif what == "video": where.append(f"ext in ({','.join('?' * len(VID_EXT))})"); args += sorted(VID_EXT)
    if a.get("year", "").isdigit():
        y = int(a["year"]); where.append("date >= ? and date < ?"); args += [datetime.datetime(y, 1, 1).timestamp(), datetime.datetime(y + 1, 1, 1).timestamp()]
    per = 120
    fw, fa, forder = filt_sql(a)
    q = a.get("q", "").strip(); ai = None; ai_err = ""; order_args = []
    if q:   # «sedia», «spiaggia», «cane sul divano»: Immich ordina per somiglianza; senza Immich si cerca nel nome del file
        try: ai = immich_smart(q)
        except Exception as e: ai_err = str(e)[:200]
        if ai is not None:
            fw.append(f"path in ({','.join('?' * len(ai)) or 'null'})"); fa += ai
            if ai and not a.get("fsort"):   # ordine di somiglianza di Immich, se non si è scelto un altro ordinamento
                forder = "case path " + " ".join(f"when ? then {i}" for i in range(len(ai))) + " end"; order_args = list(ai)
        else:
            fw.append("(title like ? or json_extract(extra,'$.rel') like ?)"); fa += [f"%{q}%"] * 2
    con = SI.connect()
    try:
        rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where {' and '.join(where + fw)} order by {forder} limit ? offset ?", args + fa + order_args + [per + 1, page * per])]
        exts = [r["ext"] for r in SI.agg("select ext, count(*) n from items where kind='photo' and ext != '' group by ext order by n desc")]
        scope_w, scope_a = _photo_scope(a)[3], _photo_scope(a)[4]   # album e anni disponibili nell'ambito scelto
        albums = SI.agg(f"select person, account, count(*) n from items where {' and '.join(scope_w)} group by person, account order by person, account", scope_a)
        years = [r["y"] for r in SI.agg(f"select distinct strftime('%Y', date, 'unixepoch') y from items where {' and '.join(scope_w)} order by y desc", scope_a) if r["y"]]
    finally: con.close()
    more = len(rows) > per; rows = rows[:per]
    for r in rows: r["media"] = "video" if r["ext"] in VID_EXT else ("audio" if r["ext"] in AUD_EXT else "image")
    return render_template("photos.html", mapkit=SH.mapkit_ready(), rows=rows, albums=albums, years=years, persons=persons, shared=shared, person=person, album=album, what=what, year=a.get("year", ""), page=page, more=more, exts=exts, q=q, ai=ai is not None, ai_err=ai_err, immich_on=True, fmt_date=_fmt_date, fmt_size=_fmt_size, A=A)
# ---- File manager (3.20): le cartelle di ogni persona sul NAS (/documents/<persona>), con copia, sposta, annulla… (fm.py)
import fm
_FMR = {"t": 0, "v": {}}
def fm_roots_all():
    """{persona: cartella locale} = /documents/<cartella della persona> (quella che contiene iCloud/), in cache per 60 s."""
    if time.time() - _FMR["t"] > 60:
        v = {}
        for src in idx_sources():
            h = (src.get("person_dir") or src.get("drive") or (None, ""))[1] or ""
            base = _person_base(h)
            if base and os.path.isdir(host_to_local(base)): v[src["person"]] = (host_to_local(base), base, (src.get("drive") or (None, ""))[1] or "")
        _FMR.update(t=time.time(), v=v)
    return _FMR["v"]
def _person_base(h):
    """Cartella della persona (host) che contiene h = il primo livello sotto la cartella dei documenti."""
    root = destinations().get("documents", "").rstrip("/")
    return root + "/" + h[len(root) + 1:].split("/")[0] if root and h.startswith(root + "/") else ""
def fm_roots(all_persons=False):
    """Radici visibili a chi è entrato; all_persons=True (cestino, lavori in background) non guarda la sessione."""
    if all_persons: return {p: r[0] for p, r in fm_roots_all().items()}
    allowed = set(allowed_persons()); return {p: r[0] for p, r in fm_roots_all().items() if p in allowed}
def fm_icloud(person):
    """Sottocartella della copia di iCloud (es. «iCloud») dentro la cartella della persona: lì le modifiche non vanno a iCloud."""
    r = fm_roots_all().get(person)
    if not r or not r[2].startswith(r[1] + "/"): return ""
    return r[2][len(r[1]) + 1:].split("/")[0]
def fm_thumb(p, size):
    ext = os.path.splitext(p)[1][1:].lower()
    if not (ext in IMG_EXT or ext in VID_EXT or ext == "pdf"): return None
    st = os.stat(p); out = _cache_path({"path": p, "mtime": st.st_mtime, "size": st.st_size}, f"fm{size}")
    if not os.path.exists(out):
        with _thumb_sem:
            if not os.path.exists(out) and not _make_jpeg(p, out, size, ext): return None
    return out
def fm_cloud(local_path, is_dir):
    st, other = cloud_of_host(_local_to_host(local_path), is_dir, detail=True); return st, cloud_text(st, other or "iCloud")
def _icloud_present(roots_host):
    """File presenti su iCloud (percorsi locali reali) sotto le radici indicate, e quando è stato scritto l'elenco; None se manca."""
    present, when, found = set(), None, False
    for root, data in icloud_roots():
        if root in roots_host:
            if data is None: return None, None
            files, _dirs, w, _alt = data; found = True; when = max(when or 0, w or 0)
            # 3.25.6: realpath una volta sola per la radice, non per ogni file (su /mnt/user ogni realpath è una serie di
            # lstat via FUSE: con il NAS carico 32.720 file di una persona chiedevano 145 s)
            lr = host_to_local(root).rstrip("/"); rr = os.path.realpath(lr)
            for h in files:
                lp = host_to_local(h)
                present.add(rr + lp[len(lr):] if lp.startswith(lr + "/") else os.path.realpath(lp))
    return (present, when) if found else (None, None)
def fm_scan(person, kind="files"):
    """Contesto per la Pulizia (3.24 File, 3.25 Foto e Posta): cartelle da confrontare, file presenti su iCloud, cestino della share."""
    src = next((x for x in idx_sources() if x["person"] == person), None)
    if not src: return None
    state = lambda lp: cloud_of_host(_local_to_host(lp), False)   # senza testi: gira fuori dalla richiesta
    docs_trash = os.path.join(local_root("documents"), ".cestino-dashboard")
    if kind == "files":
        r = fm_roots_all().get(person)
        if not r or not r[2]: return None
        present, when = _icloud_present({r[2]})
        if present is None: return None
        return {"base": r[0], "inside": [os.path.realpath(host_to_local(r[2]))], "present": present, "when": when, "state": state, "trash": docs_trash}
    if kind == "photos":
        icl = {root for root, _d in icloud_roots()}
        libs = [(a, lp, h) for a, lp, h in src.get("photos", []) if h.rstrip("/") in icl]
        if not libs: return None
        present, when = _icloud_present({h.rstrip("/") for _a, _lp, h in libs})
        if present is None: return None
        base = os.path.commonpath([os.path.realpath(lp) for _a, lp, _h in src["photos"]]) if len(src["photos"]) > 1 else os.path.dirname(os.path.realpath(libs[0][1]))
        if base.rstrip("/").endswith("/iCloud"): base = os.path.dirname(base)
        return {"base": base, "inside": [os.path.realpath(lp) for _a, lp, _h in libs], "present": present, "when": when, "state": state,
                "trash": os.path.join(local_root("photos"), ".cestino-dashboard")}
    if kind == "mail":
        pd = (src.get("person_dir") or (None, ""))[0]
        if not pd: return None
        u = cfg()["users"].get(src["user"], {}); conf = host_to_local(mounts(inspect(u.get("container", "")) or {}).get("/config", "") or "")
        sdir = {acc_folder(a): os.path.join(conf, "pim-state", a["id"], "mbsync") for a in acc_load(u) if a.get("id") and conf}   # stato di mbsync: quali messaggi sono sul server
        md = [(a, os.path.join(pd, a, "Posta"), sdir.get(a)) for a in sorted(set(src.get("accounts") or []) | {"iCloud"}) if os.path.isdir(os.path.join(pd, a, "Posta"))]
        return {"base": pd, "maildirs": md, "trash": docs_trash} if md else None
    return None
def fm_person_roots():
    out = []
    for x in idx_sources():
        if x["person"] not in allowed_persons(): continue
        if x.get("person_dir"): out.append(x["person_dir"][0])
        for _a, lp, _h in x.get("photos", []): out.append(lp)
    return out
fm.init(app, fm_roots, fm_icloud, fm_thumb, lambda: me() or "anon", fm_cloud, fm_scan, persons=allowed_persons, person_roots=fm_person_roots,
        trash_bases=lambda: [os.path.join(local_root("documents"), ".cestino-dashboard"), os.path.join(local_root("photos"), ".cestino-dashboard")],
        is_admin=lambda: (not accounts.any_password()) or accounts.is_admin(me()), display=_local_to_host)
# ---- Files (3.18): ricerca nell'indice di iCloud Drive (con ?q= o i filtri); senza, la scheda è il file manager
@app.route("/files")
def files():
    a = request.args; persons = allowed_persons(); person = a.get("person", "") if a.get("person", "") in persons else ""
    if not (a.get("q", "").strip() or a.get("fext") or a.get("fd1") or a.get("fd2") or a.get("legacy")):
        roots = fm_roots(); start = person if person in roots else (_icloud_label_of_me() if _icloud_label_of_me() in roots else next(iter(roots), ""))
        spath = ""
        if a.get("path") and start:   # vecchi collegamenti ?person=&path= (percorso dentro iCloud Drive)
            r = fm_roots_all().get(start); d = next((x["drive"][1] for x in idx_sources() if x["person"] == start and x.get("drive")), "")
            base = r[1] if r else ""
            if base and d.startswith(base + "/"): spath = d[len(base) + 1:] + "/" + a["path"].strip("/")
        return render_template("fm.html", roots=[{"name": n, "icloud": fm_icloud(n)} for n in roots], start=start, start_path=spath, persons=persons)
    path = a.get("path", "").strip("/"); q = a.get("q", "").strip()
    sel = [person] if person else persons
    flat = bool(q or a.get("fext") or a.get("fd1") or a.get("fd2"))
    con = SI.connect()
    try:
        where, args = [f"kind='file' and person in ({','.join('?' * len(sel))})"], list(sel)
        if path: where.append("json_extract(extra,'$.rel') like ? escape '\\'"); args.append(path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%")
        if q:
            hit = fts_ids("file", q) or set(); where.append(f"id in ({','.join(str(i) for i in hit) or 'null'})")
        fw, fa, forder = filt_sql(a, default="name")
        rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where {' and '.join(where + fw)} order by {forder}", args + fa)]
        exts = [r["ext"] for r in con.execute("select ext, count(*) n from items where kind='file' and ext != '' group by ext order by n desc limit 40")]
    finally: con.close()
    folders, items = {}, []
    if flat or (not person and len(persons) > 1 and not path):
        if not flat:   # «Tutti» alla radice: una cartella per persona
            for r in rows: f = folders.setdefault(r["person"], {"name": r["person"], "n": 0, "size": 0, "mtime": 0, "person": r["person"], "path": ""}); f["n"] += 1; f["size"] += r["size"] or 0; f["mtime"] = max(f["mtime"], r["mtime"] or 0)
        else: items = rows[:2000]
    else:
        pre = path + "/" if path else ""
        for r in rows:
            rest = (r["x"].get("rel") or "")[len(pre):]
            if "/" in rest:
                name = rest.split("/", 1)[0]; f = folders.setdefault(name, {"name": name, "n": 0, "size": 0, "mtime": 0, "person": r["person"], "path": pre + name})
                f["n"] += 1; f["size"] += r["size"] or 0; f["mtime"] = max(f["mtime"], r["mtime"] or 0)
            else: items.append(r)
    sh = (shared_map().get(person) or {}).get("drive", []) if person else []
    for f in folders.values(): f["shared"] = any(f["path"] == p or f["path"].startswith(p + "/") for p in sh) if f["path"] else False
    key, d = _fdir(a, "name"); rev = d == "desc"
    fl = sorted(folders.values(), key=(lambda f: f["name"].lower()) if key == "name" else (lambda f: f["mtime"]) if key == "date" else (lambda f: f["size"]), reverse=rev)
    crumbs = []
    if path:
        acc = ""
        for part in path.split("/"): acc = f"{acc}/{part}" if acc else part; crumbs.append((part, acc))
    if not person and len(persons) > 1 and not flat: crumbs = []
    return render_template("files.html", folders=fl, items=items, persons=persons, person=person, path=path, crumbs=crumbs, q=q, flat=flat, exts=exts,
                           total=len(rows), fmt_date=_fmt_date, fmt_size=_fmt_size, kind_icons=KIND_ICONS, IMG_EXT=IMG_EXT, VID_EXT=VID_EXT)
@app.route("/notes")
def notes():
    persons = allowed_persons(); person = request.args.get("person", ""); sel = [person] if person in persons else persons
    folder = request.args.get("folder", ""); of = request.args.get("of", "")   # of = di chi è la cartella (3.11.1)
    con = SI.connect()
    A, aw, aa = acct_scope([f"kind='note' and person in ({','.join('?' * len(sel))})"], list(sel))
    try:
        rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute("select * from items where " + " and ".join([f"kind='note' and person in ({','.join('?' * len(sel))})"] + aw) + " order by date desc", list(sel) + aa)]
    finally: con.close()
    folders = {}
    for r in rows: folders.setdefault((r["person"], r["x"].get("folder", "")), 0); folders[(r["person"], r["x"].get("folder", ""))] += 1
    if folder: rows = [r for r in rows if r["x"].get("folder") == folder and (not of or r["person"] == of)]
    if request.args.get("q", "").strip():
        hit = fts_ids("note", request.args["q"]); rows = [r for r in rows if hit is None or r["id"] in hit]
    rows = filt_py(rows, request.args, name=lambda r: r["title"], date=lambda r: r["date"], size=lambda r: r["size"])
    return render_template("notes.html", rows=rows, folders=sorted(folders.items()), persons=persons, person=person, folder=folder, of=of, fmt_date=_fmt_date, fmt_size=_fmt_size, A=A)
@app.route("/reminders")
def reminders():
    persons = allowed_persons(); person = request.args.get("person", ""); fam = family_lists()
    if person not in persons and not (person == FAMILY and fam): person = ""
    sel = [person] if person in persons else ([p for p, _l in fam] if person == FAMILY else persons)
    lst = request.args.get("list", ""); show = request.args.get("show", "open"); of = request.args.get("of", "")
    con = SI.connect()
    A, aw, aa = acct_scope([f"kind='reminder' and person in ({','.join('?' * len(sel))})"], list(sel))
    try:
        rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where " + " and ".join([f"kind='reminder' and person in ({','.join('?' * len(sel))})"] + aw), list(sel) + aa)]
    finally: con.close()
    famset = set(fam)   # «Famiglia» = solo le liste di famiglia; una persona = le sue senza quelle; Tutti = tutto
    if person == FAMILY: rows = [r for r in rows if (r["person"], r["x"].get("list", "")) in famset]
    elif person: rows = [r for r in rows if (r["person"], r["x"].get("list", "")) not in famset]
    lists = {}
    for r in rows:
        k = (r["person"], r["x"].get("list", "")); lists.setdefault(k, [0, 0]); lists[k][0 if not r["x"].get("completed") else 1] += 1
    if lst: rows = [r for r in rows if r["x"].get("list") == lst and (not of or r["person"] == of)]
    if request.args.get("q", "").strip():
        hit = fts_ids("reminder", request.args["q"]); rows = [r for r in rows if hit is None or r["id"] in hit]
    if show == "open": rows = [r for r in rows if not r["x"].get("completed")]
    elif show == "done": rows = [r for r in rows if r["x"].get("completed")]
    now = time.time()
    rows.sort(key=lambda r: (r["x"].get("completed", False), r["date"] is None, r["date"] or 0, (r["title"] or "").lower()))
    if any(request.args.get(k) for k in ("fq", "fd1", "fd2", "fsort", "fdir")):   # senza un ordinamento scelto resta: da fare, poi per scadenza
        sort_chosen = request.args.get("fsort") or request.args.get("fdir")
        rows = filt_py(rows, request.args, name=lambda r: r["title"], date=lambda r: r["date"], default="date" if sort_chosen else "keep")
    return render_template("reminders.html", rows=rows, lists=sorted(lists.items()), persons=persons, person=person, scopes=family_scopes("reminder"), lst=lst, of=of, show=show, now=now, fmt_date=_fmt_date, A=A)
# ---- Calendario, Posta, Contatti (3.7)
PALETTE = ["#007aff", "#34c759", "#ff9500", "#ff3b30", "#af52de", "#5ac8fa", "#ff2d55", "#a2845e", "#5856d6", "#30b0c7"]
def _settings():
    try: return json.load(open(SETTINGS_FILE))
    except (FileNotFoundError, ValueError): return {}
def _save_settings(d):
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True); json.dump(d, open(SETTINGS_FILE, "w"), indent=1, ensure_ascii=False)
# Calendari condivisi (3.13): lo stesso calendario iCloud condiviso compare in ogni persona che lo vede (stessi UID degli eventi).
# Si riconosce dagli eventi in comune (almeno metà del più piccolo) e si mostra una volta sola. Quello di famiglia
# («Famiglia», «Family» o FAMILY_NAMES) diventa la voce «Famiglia» del selettore, come la libreria di foto condivisa.
FAMILY = "Famiglia"
FAMILY_NAMES = {x.strip().lower() for x in os.environ.get("FAMILY_NAMES", "famiglia,family").split(",") if x.strip()}
_CALG = {"k": None, "v": None}
def cal_groups():
    """{cal_id: {"gid", "name", "members": [persona], "ids": [cal_id], "family": bool}} per tutti i calendari indicizzati."""
    con = SI.connect()
    try:
        k = con.execute("select max(finished) from runs where source like '%:event'").fetchone()[0]
        if _CALG["k"] == k and _CALG["v"] is not None: return _CALG["v"]
        uids, meta = {}, {}
        for r in con.execute("select path, person, json_extract(extra,'$.cal_id') cid, json_extract(extra,'$.calendar') name from items where kind='event'"):
            uids.setdefault(r["cid"], set()).add(r["path"].split("#")[1] if "#" in r["path"] else r["path"]); meta[r["cid"]] = (r["person"], r["name"])
    finally: con.close()
    order = {u.get("label", n): i for i, (n, u) in enumerate(cfg()["users"].items())}
    ids = sorted(uids, key=lambda c: (order.get(meta[c][0], 99), c)); parent = {c: c for c in ids}
    def find(c):
        while parent[c] != c: parent[c] = parent[parent[c]]; c = parent[c]
        return c
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if meta[a][0] != meta[b][0] and len(uids[a] & uids[b]) * 2 >= min(len(uids[a]), len(uids[b])) > 0: parent[find(b)] = find(a)
    groups = {}
    for c in ids: groups.setdefault(find(c), []).append(c)
    out = {}
    for root, members in groups.items():
        names = [meta[c][1] or "" for c in members]
        g = {"gid": root, "ids": members, "members": [meta[c][0] for c in members], "family": len(members) > 1 and any(n.lower() in FAMILY_NAMES for n in names),
             "name": max(set(names), key=names.count) if names else ""}
        if g["family"]: g["name"] = next((n for n in names if n.lower() == FAMILY.lower()), names[0])
        for c in members: out[c] = g
    _CALG.update(k=k, v=out); return out
def cal_scope(person):
    """Calendari da mostrare e da cui leggere gli eventi: {cal_id canonico: gruppo}. Un gruppo condiviso conta una volta,
    letto dal primo membro visibile; «Famiglia» = solo il calendario di famiglia, una persona = i suoi senza quello."""
    persons = allowed_persons(); groups = cal_groups(); out = {}
    if person == HOLIDAYS: return out
    for c, g in groups.items():
        vis = [x for x, p in zip(g["ids"], g["members"]) if p in persons]
        if not vis or c != vis[0]: continue
        if person == FAMILY:
            if g["family"]: out[c] = g
        elif person in persons:
            if g["family"] or person not in g["members"]: continue
            out[next(x for x, p in zip(g["ids"], g["members"]) if p == person)] = g
        else: out[c] = g
    return out
def cal_list(person=""):
    sc = cal_scope(person); con = SI.connect()
    try:
        ids = list(sc); rows = {r["cid"]: r for r in con.execute(f"select json_extract(extra,'$.cal_id') cid, json_extract(extra,'$.calendar') name, person, account, count(*) n from items where kind='event' and json_extract(extra,'$.cal_id') in ({','.join('?' * len(ids)) or 'null'}) group by cid", ids)} if ids else {}
    finally: con.close()
    colors = _settings().get("calendar_colors", {}); out = []
    for i, c in enumerate(sorted(rows, key=lambda c: (len(sc[c]["members"]) == 1, rows[c]["person"], (sc[c]["name"] or "").lower()))):
        r, g = rows[c], sc[c]; shared = len(g["members"]) > 1
        out.append({"id": c, "name": g["name"] if shared else r["name"], "person": ", ".join(dict.fromkeys(g["members"])) if shared else r["person"], "account": r["account"],
                    "n": r["n"], "shared": shared, "family": g["family"], "color": colors.get(c) or next((colors[x] for x in g["ids"] if x in colors), None) or PALETTE[i % len(PALETTE)]})
    if person in ("", HOLIDAYS):   # festività: in «Tutti» e nella loro voce
        cal, name = holidays_cal()
        if cal: out.append({"id": HOL_ID, "name": name, "person": "Apple", "account": _("calendario pubblico"), "n": len(cal.walk("VEVENT")), "shared": False,
                            "family": False, "holiday": True, "color": colors.get(HOL_ID) or "#8e8e93"})
    return out
def family_scopes(kind):
    """Le voci in più del selettore: «Famiglia» se c'è un calendario (o una lista di promemoria) di famiglia condiviso."""
    if kind == "event": return [FAMILY] if any(g["family"] for g in cal_groups().values()) else []
    return [FAMILY] if family_lists() else []
def family_lists():
    """Liste di promemoria di famiglia: condivise (iclouddr «condivisi») e con il nome di famiglia → [(persona, lista)]."""
    return [(p, l) for p, s in shared_map().items() if p in allowed_persons() for l in s.get("liste", ()) if l.lower() in FAMILY_NAMES]
def cal_acct(cals):
    """3.27.0: calendari dell'account scelto (acct). Un calendario condiviso conta per ogni persona che lo vede (c["person"] =
    «Luca, Anna»); le festività restano solo con «Tutti gli account». Ritorna (calendari, dati per _acctsel.html)."""
    def owners(c): return [] if c.get("holiday") else [(m.strip(), c["account"]) for m in c["person"].split(",") if m.strip()]
    cnt = {}
    for c in cals:
        for k in owners(c): cnt[k] = cnt.get(k, 0) + c["n"]
    accts = [{"person": p, "account": a, "n": n} for (p, a), n in sorted(cnt.items())]
    acct = request.args.get("acct", ""); p, _sep, a = acct.partition("/")
    if acct and any(x["person"] == p and (not a or x["account"] == a) for x in accts):
        cals = [c for c in cals if any(op == p and (not a or oa == a) for op, oa in owners(c))]
    else: acct = ""
    return cals, {"accts": accts, "acct": acct, "n_all": sum(x["n"] for x in accts)}
@app.route("/calendar")
def calendar():
    persons = allowed_persons(); person = request.args.get("person", "")
    if person not in persons and person not in (FAMILY, HOLIDAYS): person = ""
    cals, A = cal_acct(cal_list(person)); found = []; q = request.args.get("q", "").strip()
    if q:   # ricerca nel testo (titolo, luogo, note) fra i calendari mostrati, in tutte le date; più vicine a oggi per prime
        hit = fts_ids("event", q) or set(); ids = [c["id"] for c in cals if c["id"] != HOL_ID]
        if hit and ids:
            con = SI.connect()
            try: found = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where kind='event' and id in ({','.join(str(i) for i in hit)}) and json_extract(extra,'$.cal_id') in ({','.join('?' * len(ids))})", ids)]
            finally: con.close()
            now = time.time(); found.sort(key=lambda r: abs((r["date"] or 0) - now))
            found = found[:200]
        cal_, name = holidays_cal()
        if cal_ and any(c["id"] == HOL_ID for c in cals):
            for ev in cal_.walk("VEVENT"):
                if q.lower() in str(ev.get("SUMMARY") or "").lower():
                    ds = ev.get("DTSTART").dt; found.append({"id": None, "title": str(ev.get("SUMMARY")), "date": datetime.datetime.combine(ds, datetime.time()).timestamp() if not isinstance(ds, datetime.datetime) else ds.timestamp(),
                                                              "person": "", "x": {"calendar": name, "allday": True, "rrule": "RRULE" in ev}})
    return render_template("calendar.html", cals=cals, found=found, q=q, fmt_date=_fmt_date, persons=persons, person=person, scopes=family_scopes("event"),
                           scopes_after=[HOLIDAYS] if holidays_cal()[0] else [], geocode=_settings().get("geocode", False), A=A,
                           mapkit=SH.mapkit_ready())
@app.post("/calendar/color")
def calendar_color():
    cid = request.form.get("id", ""); col = request.form.get("color", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", col) or (cid not in cal_scope("") and cid != HOL_ID): abort(400)
    st = _settings(); st.setdefault("calendar_colors", {})[cid] = col; _save_settings(st); return ("", 204)
def _expand(r, start, end):
    """Occorrenze di un evento ricorrente fra start ed end (dal file .ics originale)."""
    import icalendar, recurring_ical_events
    x = json.loads(r["extra"] or "{}"); p = x.get("local", "")
    if not _local_ok(p): return []
    try:
        cal = icalendar.Calendar.from_ical(open(p, "rb").read())
        uid = r["path"].split("#")[1] if "#" in r["path"] else None
        out = []
        for ev in recurring_ical_events.of(cal).between(datetime.datetime.fromtimestamp(start), datetime.datetime.fromtimestamp(end)):
            if uid and str(ev.get("UID")) != uid: continue
            ds, de = ev.get("DTSTART").dt, (ev.get("DTEND").dt if ev.get("DTEND") else None)
            out.append((ds, de))
        return out
    except Exception: return []
LOCAL_TZ = __import__("zoneinfo").ZoneInfo(os.environ.get("TZ", "UTC"))
def _iso(v):
    """Orari sempre con lo scostamento (3.14): il calendario li mostra poi nel fuso scelto. Senza fuso = ora locale."""
    if isinstance(v, datetime.datetime): return (v if v.tzinfo else v.replace(tzinfo=LOCAL_TZ)).isoformat()
    if isinstance(v, datetime.date): return v.isoformat()
    return None
# ---- festività (3.14): calendario pubblico di Apple, scaricato una volta al giorno e tenuto in /app/state
HOLIDAYS = "Festività"; HOL_ID = "holidays"
# Calendario delle festività (3.33.0): scelto nella procedura guidata (settings.json → site.holidays), altrimenti HOLIDAYS_URL;
# vuoto = nessuno. Cambiando indirizzo il file salvato si riscarica.
def hol_url(): return site_conf()["holidays"]
HOL_FILE = os.path.join(APP_DIR, "state", "holidays.ics"); _HOL = {"t": 0, "cal": None, "name": ""}
def holidays_cal():
    """(calendario icalendar, nome) delle festività; il file si riscarica se ha più di 24 h, altrimenti resta quello salvato."""
    import icalendar, gzip, urllib.request
    try: age = time.time() - os.path.getmtime(HOL_FILE)
    except OSError: age = None
    HOL_URL = hol_url()
    if not HOL_URL: return None, ""
    if age is not None and _settings().get("site", {}).get("holidays_fetched") != HOL_URL: age = None   # indirizzo cambiato
    if (age is None or age > 86400) and HOL_URL:
        try:
            req = urllib.request.Request(HOL_URL, headers={"User-Agent": "icloud-control", "Accept-Encoding": "gzip"})
            data = urllib.request.urlopen(req, timeout=20).read()
            if data[:2] == b"\x1f\x8b": data = gzip.decompress(data)   # Apple lo manda compresso anche senza chiederlo
            if b"BEGIN:VCALENDAR" in data[:200]:
                tmp = HOL_FILE + ".tmp"; open(tmp, "wb").write(data); os.replace(tmp, HOL_FILE); _HOL["t"] = 0
                _save_site(holidays_fetched=HOL_URL)
        except Exception as e: print(f"festività: {e}", flush=True)
    try: mt = os.path.getmtime(HOL_FILE)
    except OSError: return None, ""
    if _HOL["t"] != mt:
        try:
            cal = icalendar.Calendar.from_ical(open(HOL_FILE, "rb").read())
            _HOL.update(t=mt, cal=cal, name=str(cal.get("X-WR-CALNAME") or _("Festività")))
        except Exception as e: print(f"festività: {e}", flush=True); return None, ""
    return _HOL["cal"], _HOL["name"]
def holiday_events(start, end, color):
    import recurring_ical_events
    cal, name = holidays_cal()
    if not cal: return []
    out = []
    for ev in recurring_ical_events.of(cal).between(datetime.datetime.fromtimestamp(start), datetime.datetime.fromtimestamp(end)):
        ds = ev.get("DTSTART").dt; de = ev.get("DTEND").dt if ev.get("DTEND") else None
        out.append({"id": f"hol-{ev.get('UID')}-{_iso(ds)}", "title": str(ev.get("SUMMARY") or ""), "start": _iso(ds), "end": _iso(de),
                    "allDay": not isinstance(ds, datetime.datetime), "color": color, "display": "block",
                    "extendedProps": {"person": "", "calendar": name, "location": "", "geo": None, "cal_id": HOL_ID, "holiday": True}})
    return out
@app.route("/api/events")
def api_events():
    person = request.args.get("person", "")
    def ts(v):
        try: return datetime.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except Exception: return time.time()
    start, end = ts(request.args.get("start", "")), ts(request.args.get("end", ""))
    cals = {c["id"]: c for c in cal_acct(cal_list(person))[0]}; ids = [c for c in cals if c != HOL_ID]   # un calendario condiviso si legge una volta sola
    con = SI.connect()
    try:
        rows = con.execute(f"""select * from items where kind='event' and json_extract(extra,'$.cal_id') in ({','.join('?' * len(ids)) or 'null'}) and
            ((date < ? and coalesce(date_end, date) >= ?) or coalesce(json_extract(extra,'$.rrule'),'') != '')""", ids + [end, start]).fetchall()
    finally: con.close()
    out = []
    for r in rows:
        x = json.loads(r["extra"] or "{}"); c = cals.get(x.get("cal_id"), {}); color = c.get("color", PALETTE[0])
        fq = (request.args.get("fq") or "").lower()
        if fq and fq not in ((r["title"] or "") + " " + (x.get("location") or "") + " " + (x.get("calendar") or "")).lower(): continue
        base = {"id": r["id"], "title": r["title"] or "—", "color": color, "url": f"/item/{r['id']}",
                "extendedProps": {"person": r["person"], "calendar": x.get("calendar"), "location": x.get("location"), "geo": x.get("geo"), "cal_id": x.get("cal_id"), "tz": x.get("tz") or "",
                                  "cloud": str(cloud_icon({**dict(r), "x": x}))}}
        if x.get("rrule"):
            for ds, de in _expand(r, start, end):
                out.append({**base, "start": _iso(ds), "end": _iso(de), "allDay": not isinstance(ds, datetime.datetime)})
        elif r["date"]:
            allday = bool(x.get("allday"))
            fmt = (lambda t: datetime.date.fromtimestamp(t).isoformat()) if allday else (lambda t: datetime.datetime.fromtimestamp(t, LOCAL_TZ).isoformat())
            out.append({**base, "start": fmt(r["date"]), "end": fmt(r["date_end"]) if r["date_end"] else None, "allDay": allday})
    if HOL_ID in cals:
        fq = (request.args.get("fq") or "").lower()
        out += [e for e in holiday_events(start, end, cals[HOL_ID]["color"]) if not fq or fq in (e["title"] + " " + e["extendedProps"]["calendar"]).lower()]
    return {"events": out[:5000]}
@app.route("/api/geocode")
def api_geocode():
    """Coordinate di un luogo via OpenStreetMap (Nominatim), solo se attivato in Amministrazione; risultati in cache nell'indice."""
    if not _settings().get("geocode"): return {"geo": None, "off": True}
    return {"geo": geocode_q(request.args.get("q", ""))}
def geocode_q(q):
    """[lat, lon] o None (3.32.0: usata anche dalla mappa delle spedizioni). Cache nell'indice, una richiesta al secondo."""
    q = (q or "").strip()[:200]
    if not q or not _settings().get("geocode"): return None
    con = SI.connect()
    try:
        con.execute("create table if not exists geocache(q text primary key, lat real, lon real, ts real)")
        hit = con.execute("select lat, lon from geocache where q=?", (q,)).fetchone()
        if hit: return [hit["lat"], hit["lon"]] if hit["lat"] is not None else None
        import urllib.request, urllib.parse
        time.sleep(1)   # regole d'uso di Nominatim: al massimo una richiesta al secondo
        req = urllib.request.Request("https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + urllib.parse.quote(q), headers={"User-Agent": "iCloud-Dashboard/3.7 (uso domestico)"})
        try: res = json.load(urllib.request.urlopen(req, timeout=15))
        except Exception: res = []
        lat, lon = (float(res[0]["lat"]), float(res[0]["lon"])) if res else (None, None)
        con.execute("insert or replace into geocache values(?,?,?,?)", (q, lat, lon, time.time())); con.commit()
        return [lat, lon] if lat is not None else None
    finally: con.close()
# ---- stato dei servizi esterni (3.28.0): Apple, Google, Microsoft per le persone configurate (svcstatus.py)
import svcstatus as SS
def svc_users():
    """{fornitore: [(persona, cosa usa)]}: Apple per ogni persona con un container iCloud, Google e Microsoft dagli account collegati."""
    out = {"apple": [], "google": [], "microsoft": [], "other": []}
    for name, u in cfg().get("users", {}).items():
        person = u.get("label", name); out["apple"].append((person, "iCloud"))
        for a in acc_load(u):
            what = ", ".join(l for l, f in ((_("posta"), "mail"), (_("calendario"), "calendar"), (_("contatti"), "contacts")) if a.get(f) or (f == "calendar" and a.get("ics")))
            prov = {"gmail": "google", "outlook": "microsoft"}.get(a.get("type"))
            if prov: out[prov].append((person, f'{a.get("label") or ACC_TYPES.get(a.get("type"))}: {what or "—"}'))
            elif a.get("type") == "other": out["other"].append((person, a.get("label") or a.get("email") or "IMAP"))
    return out
@app.route("/admin/services")
def admin_services():
    _admin_only(); lang = ui.current_lang()
    st = SS.status(lang, force=request.args.get("refresh") == "1"); users = svc_users()
    order = sorted(("apple", "google", "microsoft"), key=lambda k: not users[k])
    used = [st["providers"][k]["state"] for k in order if users[k]]
    worst = max(used or ["ok"], key=lambda s: SS.RANK[s])
    return render_template("_svc_status.html", st=st, users=users, order=order, names=SS.NAMES, links=SS.LINKS, lang=lang if lang in ("it", "en") else "it",
                           worst=worst, when=ago(datetime.datetime.fromtimestamp(st["when"])))
# Riassunto pubblico dello stato dei servizi (3.30.0), per la carta iCloud Control di Homepage (widget customapi).
# Senza login come /healthz: contiene solo dati delle pagine di stato pubbliche, nessuna persona né account.
SVC_WORDS = {"ok": "regolare", "info": "avviso", "maint": "manutenzione", "issue": "problema", "outage": "interruzione", "unknown": "non raggiungibile"}
@app.route("/api/svc_summary")
def svc_summary():
    st = SS.status("it"); out = {"when": int(st["when"])}
    for k in ("apple", "google", "microsoft"):
        p = st["providers"].get(k) or {}; state = p.get("state", "unknown")
        bad = [r["name"] for r in p.get("services", []) if r.get("state") not in ("ok", None)]
        out[k] = {"state": state, "text": SVC_WORDS.get(state, state) + (" · " + ", ".join(bad) if bad else ""), "problems": bad}
    return Response(json.dumps(out, ensure_ascii=False), mimetype="application/json", headers={"Cache-Control": "no-store"})
# Avvisi Telegram sui servizi esterni (3.29.0): a ogni cambio di stato di un servizio usato (problema/interruzione → regolare e viceversa).
# SOLO nella chat privata del bot (id positivo): mai nel gruppo di famiglia, nemmeno come ripiego. Stato ricordato in /app/state.
SVC_ALERT_FILE = os.path.join(APP_DIR, "state", "svc_alerts.json"); SVC_EVERY = int(os.environ.get("SVC_INTERVAL", "300"))
SVC_ALERT_STATES = ("issue", "outage")
def svc_private_chat():
    ch = str(nset()["chat"] or "").strip()
    return ch if ch and not ch.startswith("-") else ""
def svc_check(c=None, st=None, users=None, send=None):
    """Confronta lo stato attuale con quello salvato e manda gli avvisi; ritorna i testi mandati (per le prove)."""
    c = c or cfg(); users = users or svc_users(); st = st or SS.status("it", force=True)
    try: old = json.load(open(SVC_ALERT_FILE))
    except (FileNotFoundError, ValueError): old = {}
    new, msgs = {}, []
    for k, p in st["providers"].items():
        if not users.get(k) or p.get("error"): 
            new.update({kk: v for kk, v in old.items() if kk.startswith(k + "/")}); continue   # fonte muta: si tiene lo stato di prima
        who = ", ".join(dict.fromkeys(u for u, _w in users[k]))
        for s in p["services"]:
            key = f'{k}/{s["name"]}'; bad = s["state"] if s["state"] in SVC_ALERT_STATES else ""; was = old.get(key, "")
            if bad: new[key] = bad
            if bad and bad != was:
                m = next((x for x in s["msgs"] if x.get("live")), {}); icon_ = "🔴" if bad == "outage" else "🟠"
                lab = "interruzione" if bad == "outage" else "problema"
                msgs.append(f"{icon_} {SS.NAMES[k]} · {s['name']}: {lab}" + (f"\n{m['text']}" if m.get("text") else "") + (f"\nDa: {m['since']}" if m.get("since") else "")
                            + f"\nUsato da: {who}\n{SS.LINKS[k]['it']}")
            elif was and not bad:
                msgs.append(f"✅ {SS.NAMES[k]} · {s['name']}: di nuovo regolare")
    os.makedirs(os.path.dirname(SVC_ALERT_FILE), exist_ok=True); json.dump(new, open(SVC_ALERT_FILE, "w"), ensure_ascii=False)
    if msgs and nset().get("services", True):
        chat = svc_private_chat()
        if not send:
            for m in msgs: notify_mail(m)
        for m in msgs:
            if send: send(chat, m)
            elif chat:
                if in_quiet():   # ore silenziose: in coda come gli altri avvisi, poi alla chat privata
                    q = (_nq() + [{"ts": time.time(), "text": m}])[-50:]; json.dump(q, open(NQ_FILE, "w"), ensure_ascii=False)
                else: telegram(chat, m)
    return msgs
def svc_loop():
    time.sleep(60)
    while True:
        try: svc_check()
        except Exception as e: print(f"stato dei servizi: {e}", flush=True)
        time.sleep(SVC_EVERY)
@app.post("/admin/geocode")
def admin_geocode():
    _admin_only(); st = _settings(); st["geocode"] = request.form.get("geocode") == "on"; _save_settings(st)
    flash(_("Ricerca delle coordinate con OpenStreetMap: {a0}", a0=_("attiva") if st["geocode"] else _("spenta"))); return redirect(url_for("account") + "#amministrazione")
@app.route("/mail")
def mail():
    persons = allowed_persons(); person = request.args.get("person", ""); sel = [person] if person in persons else persons
    acct = request.args.get("account", ""); folder = request.args.get("folder", ""); of = request.args.get("of", "")
    con = SI.connect()
    try:
        A, aw, aa = acct_scope([f"kind='mail' and person in ({','.join('?' * len(sel))})"], list(sel))
        tree = SI.agg(f"select person, account, json_extract(extra,'$.folder') folder, count(*) n from items where " + " and ".join([f"kind='mail' and person in ({','.join('?' * len(sel))})"] + aw) + " group by person, account, folder order by person, account, folder", list(sel) + aa)
        where, args = [f"kind='mail' and person in ({','.join('?' * len(sel))})"] + aw, list(sel) + aa
        if acct: where.append("account=?"); args.append(acct)
        if folder: where.append("json_extract(extra,'$.folder')=?"); args.append(folder)
        if of and (acct or folder): where.append("person=?"); args.append(of)
        fw, fa, forder = filt_sql(request.args, names=("title", "json_extract(extra,'$.from')"))
        if request.args.get("q", "").strip() and SI.fts_query(request.args["q"]):
            fw.append("id in (select rowid from fts where fts match ?)"); fa.append(SI.fts_query(request.args["q"]))
        rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where {' and '.join(where + fw)} order by {forder} limit 300", args + fa)]
    finally: con.close()
    return render_template("mail.html", tree=tree, rows=rows, persons=persons, person=person, acct=acct, folder=folder, of=of, fmt_date=_fmt_date, fmt_size=_fmt_size, A=A)
@app.route("/contacts")
def contacts():
    persons = allowed_persons(); person = request.args.get("person", ""); sel = [person] if person in persons else persons; q = request.args.get("q", "").strip().lower()
    # 3.26.0/3.27.0: selettore dell'account (acct = «Persona/Account», oppure «Persona/» per tutti gli account di quella persona)
    A, aw, aa = acct_scope([f"kind='contact' and person in ({','.join('?' * len(sel))})"], list(sel))
    con = SI.connect()
    try: rows = [{**dict(r), "x": json.loads(r["extra"] or "{}")} for r in con.execute(f"select * from items where " + " and ".join([f"kind='contact' and person in ({','.join('?' * len(sel))})"] + aw), list(sel) + aa)]
    finally: con.close()
    # stessa persona salvata da più di voi: unite per e-mail o telefono uguali (ultime 9 cifre)
    parent = list(range(len(rows))); key_of = {}
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i, r in enumerate(rows):
        for k in [("e", e) for e in r["x"].get("emails", [])] + [("t", t[-9:]) for t in r["x"].get("tels", []) if len(t) >= 6]:
            if k in key_of: parent[find(i)] = find(key_of[k])
            else: key_of[k] = i
    groups = {}
    for i, r in enumerate(rows): groups.setdefault(find(i), []).append(r)
    people = []
    for g in groups.values():
        names = sorted({r["title"] for r in g if r["title"]}, key=lambda n: (bool(re.fullmatch(r"[+\d][\d\s+()./-]*", n)), -len(n)))   # un nome vero prima di un numero
        item = {"name": names[0] if names else "—", "ids": [r["id"] for r in g], "who": sorted({r["person"] for r in g}), "noname": all(r["x"].get("noname") for r in g),
                "src": sorted({f'{r["person"]} · {r["account"]}' for r in g}), "cards": [(r["id"], f'{r["person"]} · {r["account"]}') for r in g],
                "emails": sorted({e for r in g for e in r["x"].get("emails", [])}), "tels": sorted({t for r in g for t in r["x"].get("tels", [])}),
                "org": next((r["x"].get("org") for r in g if r["x"].get("org")), "")}
        if q and q not in (item["name"] + " " + " ".join(item["emails"] + item["tels"]) + " " + item["org"]).lower(): continue
        people.append(item)
    people.sort(key=lambda p: p["name"].lower())
    people = filt_py(people, request.args, name=lambda p: p["name"] + " " + p["org"], default="name",
                     keys={"name": lambda p: p["name"].lower(), "org": lambda p: (p["org"] or "~").lower(), "who": lambda p: len(p["who"])})
    unnamed = [p for p in people if p["noname"]]; people = [p for p in people if not p["noname"]]   # senza nome né organizzazione: a parte
    # 3.65.0: la pagina mandava tutte le schede insieme (3,8 MB, ~0,5 s a ogni apertura); ora le prime CONTACTS_PAGE e «Mostra tutti»
    n_people = len(people); all_ = request.args.get("tutti") == "1" or n_people <= CONTACTS_PAGE
    return render_template("contacts.html", people=people if all_ else people[:CONTACTS_PAGE], n_people=n_people, more=0 if all_ else n_people - CONTACTS_PAGE,
                           unnamed=unnamed, persons=persons, person=person, q=q, total=len(rows), A=A)
CONTACTS_PAGE = 200

@app.post("/admin/reindex")
def admin_reindex():
    _admin_only(); threading.Thread(target=lambda: SI.run(idx_sources(), log=lambda x: print(x, flush=True)), daemon=True).start()
    flash(_("Indicizzazione avviata: dura qualche minuto")); return redirect(url_for("account") + "#amministrazione")

# ---- Riepilogo (3.12): pagina iniziale con numeri, spazio su disco e stato di ogni persona
import viz
KIND_SLOT = {"file": 1, "photo": 2, "mail": 3, "note": 4, "reminder": 5, "event": 6, "contact": 7}   # colore fisso per tipo
KIND_TAB = {"file": "/search?kind=file", "photo": "/photos", "mail": "/mail", "note": "/notes", "reminder": "/reminders", "event": "/calendar", "contact": "/contacts"}
DISK_FILE = os.path.join(APP_DIR, "state", "disk.json"); DISK_EVERY = int(os.environ.get("DISK_INTERVAL", "21600"))
DISK_DIRS = {"iCloud Drive": "file", "Posta": "mail", "Note": "note", "Promemoria": "reminder", "Calendario": "event", "Contatti": "contact"}
def _du(paths):
    """Byte occupati da ogni percorso (du a priorità bassa); i percorsi che non esistono valgono 0."""
    paths = [p for p in paths if os.path.isdir(p)]
    if not paths: return {}
    rc, out, _e = sh(["nice", "-n", "19", "du", "-sb", "--", *paths], 1800)
    res = {}
    for l in out.splitlines():
        n, _t, p = l.partition("\t")
        if n.isdigit(): res[p] = int(n)
    return res
def disk_measure():
    """Spazio vero su disco per persona e per tipo: cartelle iCloud (Drive, Posta, Note…), account collegati e foto per album."""
    out = {}
    for s in idx_sources():
        person = s["person"]; d = out.setdefault(person, {}); paths = {}
        pl = (s.get("person_dir") or (None, None))[0]
        if pl:
            for acc in set(s.get("accounts") or []) | {"iCloud"}:
                for sub, kind in DISK_DIRS.items(): paths[os.path.join(pl, acc, sub)] = (person, kind)
        for album, local, _h in s.get("photos", []):
            paths[local] = (person, "photo") if album in PERSONAL_ALBUMS else (album, "photo")
        for p, n in _du(list(paths)).items():
            who, kind = paths[p]; out.setdefault(who, {}); out[who][kind] = out[who].get(kind, 0) + n
    return out
def disk_loop():
    time.sleep(180)
    while True:
        try:
            t = time.time(); data = disk_measure()
            tmp = DISK_FILE + ".tmp"; json.dump({"when": time.time(), "seconds": round(time.time() - t), "data": data}, open(tmp, "w")); os.replace(tmp, DISK_FILE)
            print(f"spazio su disco: misurato in {time.time() - t:.0f} s", flush=True)
        except Exception as e: print(f"spazio su disco: {e}", flush=True)
        time.sleep(DISK_EVERY)
def disk_load():
    try: return json.load(open(DISK_FILE))
    except (FileNotFoundError, ValueError): return {}
_HOME = {"t": 0, "k": None, "v": None}
def _home_users():
    c = cfg()
    mine = c["users"].items() if (not accounts.any_password() or accounts.is_admin(me())) else [(n, u) for n, u in c["users"].items() if n == _own_icloud()]
    key = tuple(n for n, _u in mine)
    if _HOME["k"] == key and time.time() - _HOME["t"] < 30: return _HOME["v"]
    views = user_views(list(mine))
    _HOME.update(t=time.time(), k=key, v=views); return views
def user_views(items):
    """user_view di più persone in parallelo (3.65.0: anche «Profilo», che le chiedeva una dopo l'altra: 4 docker logs in fila)."""
    if len(items) < 2: return [user_view(*nu) for nu in items]
    jobs = [copy_current_request_context(lambda nu=nu: user_view(*nu)) for nu in items]
    with ThreadPoolExecutor(max_workers=8) as ex: return list(ex.map(lambda f: f(), jobs))
# meteo (3.18): Open-Meteo (gratuito, senza chiave), posizione di casa arrotondata; in cache 15 minuti
# posizione (3.33.0): dalla procedura guidata (settings.json → site), altrimenti WEATHER_LAT/LON/PLACE; senza posizione niente meteo
def site_conf():
    s = _settings().get("site", {})
    return {"place": s.get("place", os.environ.get("WEATHER_PLACE", "")), "lat": s.get("lat", os.environ.get("WEATHER_LAT", "")),
            "lon": s.get("lon", os.environ.get("WEATHER_LON", "")), "holidays": s.get("holidays", os.environ.get("HOLIDAYS_URL", ""))}
def _save_site(**kw):
    try: d = json.load(open(SETTINGS_FILE))
    except (FileNotFoundError, ValueError): d = {}
    d.setdefault("site", {}).update(kw); os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    json.dump(d, open(SETTINGS_FILE, "w"), indent=1, ensure_ascii=False); _WX.update(t=0, v=None)
_WX = {"t": 0, "v": None}
WMO = {0: ("Sereno", "☀️", "🌙"), 1: ("Poco nuvoloso", "🌤️", "🌙"), 2: ("Parzialmente nuvoloso", "⛅", "☁️"), 3: ("Coperto", "☁️", "☁️"), 45: ("Nebbia", "🌫️", "🌫️"), 48: ("Nebbia con brina", "🌫️", "🌫️"),
       51: ("Pioviggine leggera", "🌦️", "🌧️"), 53: ("Pioviggine", "🌦️", "🌧️"), 55: ("Pioviggine intensa", "🌧️", "🌧️"), 56: ("Pioviggine gelata", "🌧️", "🌧️"), 57: ("Pioviggine gelata", "🌧️", "🌧️"),
       61: ("Pioggia leggera", "🌦️", "🌧️"), 63: ("Pioggia", "🌧️", "🌧️"), 65: ("Pioggia forte", "🌧️", "🌧️"), 66: ("Pioggia gelata", "🌧️", "🌧️"), 67: ("Pioggia gelata", "🌧️", "🌧️"),
       71: ("Neve leggera", "🌨️", "🌨️"), 73: ("Neve", "🌨️", "🌨️"), 75: ("Neve forte", "❄️", "❄️"), 77: ("Nevischio", "🌨️", "🌨️"), 80: ("Rovesci", "🌦️", "🌧️"), 81: ("Rovesci", "🌧️", "🌧️"),
       82: ("Rovesci forti", "⛈️", "⛈️"), 85: ("Rovesci di neve", "🌨️", "🌨️"), 86: ("Rovesci di neve", "🌨️", "🌨️"), 95: ("Temporale", "⛈️", "⛈️"), 96: ("Temporale con grandine", "⛈️", "⛈️"), 99: ("Temporale con grandine", "⛈️", "⛈️")}
import weatherkit as WK
def _team_id():
    try: return SH.conf()["team_id"]
    except Exception: return ""
def _day_name(i, day):
    return _("Oggi") if i == 0 else _("Domani") if i == 1 else _(("Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom")[datetime.date.fromisoformat(day).weekday()]) + " " + day[-2:]
def _weather_apple(W):
    """3.35.0: Apple WeatherKit se c'è la chiave (Amministrazione → Meteo), con gli stessi campi di Open-Meteo."""
    tz = os.environ.get("TZ", "") or "Europe/Rome"
    d = WK.fetch(_team_id(), W["lat"], W["lon"], lang=ui.current_lang() or "it", tz=tz)
    cu = d["currentWeather"]; dl = d["forecastDaily"]["days"]
    def desc(code, day=True):
        w = WK.CONDITIONS.get(code, (code or "—", "🌡️", "🌡️")); return _(w[0]), w[1] if day else w[2]
    now_t, now_i = desc(cu.get("conditionCode"), cu.get("daylight", True))
    days = []
    for i, x in enumerate(dl):
        day = WK.local_date(x["forecastStart"], tz); t, ic = desc(x.get("conditionCode"))
        days.append({"date": day, "name": _day_name(i, day), "text": t, "icon": ic, "max": round(x["temperatureMax"]), "min": round(x["temperatureMin"]),
                     "rain": round((x.get("precipitationChance") or 0) * 100)})
    return {"place": W["place"], "temp": round(cu["temperature"]), "feels": round(cu["temperatureApparent"]), "hum": round(cu["humidity"] * 100),
            "wind": round(cu["windSpeed"]), "text": now_t, "icon": now_i, "days": days, "source": "apple", "attribution": WK.ATTRIBUTION,
            "sunrise": WK.local_hm(dl[0].get("sunrise"), tz) if dl else "", "sunset": WK.local_hm(dl[0].get("sunset"), tz) if dl else ""}
_WXAT = {}
def weather_at(lat, lon, place=""):
    """3.37.0: il meteo di un punto qualsiasi (la posizione del browser del Raccoglitore), con una copia di 15 minuti per zona."""
    k = (round(float(lat), 2), round(float(lon), 2))
    hit = _WXAT.get(k)
    if hit and time.time() - hit[0] < 900: return hit[1]
    for x in [x for x, (t, _v) in _WXAT.items() if time.time() - t > 900]: _WXAT.pop(x, None)
    v = _weather_for({"place": place, "lat": k[0], "lon": k[1]}, cache=False)
    if v: _WXAT[k] = (time.time(), v)
    return v
def weather():
    if _WX["v"] and time.time() - _WX["t"] < 900: return _WX["v"]
    WEATHER = site_conf()
    if not (str(WEATHER["lat"]).strip() and str(WEATHER["lon"]).strip()): return None
    return _weather_for(WEATHER)
def _weather_for(WEATHER, cache=True):
    if WK.ready(_team_id()):
        try:
            v = _weather_apple(WEATHER)
            if cache: _WX.update(t=time.time(), v=v)
            return v
        except Exception as e:
            print(f"meteo WeatherKit: {type(e).__name__} {str(e)[:200]}: uso Open-Meteo", flush=True)
    import urllib.request
    url = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset&timezone={tz}&forecast_days=5").format(tz=urllib.parse.quote(os.environ.get("TZ", "") or "auto", safe=""), **WEATHER)
    try:
        d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "icloud-control"}), timeout=10).read())
        cu = d["current"]; dl = d["daily"]
        def desc(code, day=True):
            w = WMO.get(int(code), ("—", "🌡️", "🌡️")); return _(w[0]), w[1] if day else w[2]
        now_t, now_i = desc(cu["weather_code"], cu.get("is_day", 1))
        days = []
        for i, day in enumerate(dl["time"]):
            t, ic = desc(dl["weather_code"][i])
            days.append({"date": day, "name": _day_name(i, day), "text": t, "icon": ic,
                         "max": round(dl["temperature_2m_max"][i]), "min": round(dl["temperature_2m_min"][i]), "rain": dl["precipitation_probability_max"][i]})
        v = {"place": WEATHER["place"], "temp": round(cu["temperature_2m"]), "feels": round(cu["apparent_temperature"]), "hum": cu["relative_humidity_2m"], "wind": round(cu["wind_speed_10m"]),
             "text": now_t, "icon": now_i, "days": days, "sunrise": dl["sunrise"][0][-5:], "sunset": dl["sunset"][0][-5:], "source": "open-meteo"}
        if cache: _WX.update(t=time.time(), v=v)
        return v
    except Exception as e:
        print(f"meteo: {e}", flush=True); return _WX["v"] if cache else None
@app.route("/")
def home():
    persons = allowed_persons(); shared = shared_albums()
    sel = request.args.get("person", "")
    if sel not in persons: sel = ""
    # 3.34.2: nella vista di una persona contano anche le librerie condivise che scarica il SUO account (Famiglia per Simone:
    # le foto hanno person=Simone, account=Famiglia), su richiesta di Simone; nella vista unica restano una voce a parte.
    excl = [] if sel else shared; own_libs = []
    con = SI.connect()
    try:
        if sel and shared:
            own_libs = [r[0] for r in SI.agg(f"select distinct account from items where kind='photo' and person=? and account in ({','.join('?' * len(shared))})", [sel] + shared)]
    finally: con.close()
    if sel: persons = [sel]; shared = []   # vista di una persona (3.24): solo i suoi dati e le librerie del suo account
    con = SI.connect()
    try:
        # 3.34.0: «account in (null)» con l'elenco vuoto dà NULL e non falso: nella vista di una persona toglieva TUTTE le foto (Foto = 0)
        ph = ",".join("?" * len(persons)) or "null"; sh_ = ",".join("?" * len(shared)) or "''"; ex_ = ",".join("?" * len(excl)) or "''"
        rows = SI.agg(f"""select who, kind, sum(n) n, sum(s) s from (
              select case when kind='photo' and coalesce(account in ({sh_}), 0) then account else person end who, kind, count(*) n, max(coalesce(size,0)) s
              from items where (person in ({ph}) and not (kind='photo' and coalesce(account in ({ex_}), 0))) or (kind='photo' and coalesce(account in ({sh_}), 0))
              group by 1, 2, case when kind in ('reminder','event') and instr(path,'#') > 0 then substr(path, 1, instr(path,'#') - 1) else id end)
            group by 1, 2""", shared + persons + excl + shared)
        runs = [dict(r) for r in con.execute("select * from runs order by source")]
        ev = {r["cid"]: (r["n"], r["s"]) for r in SI.agg("""select cid, sum(n) n, sum(s) s from (select json_extract(extra,'$.cal_id') cid, count(*) n, max(coalesce(size,0)) s
            from items where kind='event' group by cid, substr(path, 1, instr(path,'#') - 1)) group by cid""")}
    finally: con.close()
    # eventi: ogni calendario condiviso una volta sola (di Famiglia o del primo che lo vede), come nella scheda Calendario
    ev_by = {}
    for c, g in cal_scope("").items():
        w = FAMILY if g["family"] else next((p for p in g["members"] if p in persons), None)
        if sel and w == FAMILY: continue
        if w and c in ev: n, s_ = ev[c]; a_ = ev_by.setdefault(w, [0, 0]); a_[0] += n; a_[1] += s_
    rows = [r for r in rows if r["kind"] != "event"] + [{"who": w, "kind": "event", "n": v[0], "s": v[1]} for w, v in ev_by.items()]
    if FAMILY in ev_by and FAMILY not in shared: shared = shared + [FAMILY]
    who_order = [p for p in persons] + [a for a in shared]
    cnt = {w: {} for w in who_order}; idx_size = {w: {} for w in who_order}
    for r in rows:
        if r["who"] in cnt: cnt[r["who"]][r["kind"]] = r["n"]; idx_size[r["who"]][r["kind"]] = r["s"]
    dk = disk_load(); dd = dk.get("data") or {}
    size = {w: (dd.get(w) if dd.get(w) else idx_size[w]) for w in who_order}
    if sel and own_libs and dd.get(sel):   # spazio su disco delle librerie del suo account (disk.json le tiene a parte)
        sz = dict(size[sel]); sz["photo"] = sz.get("photo", 0) + sum((dd.get(a) or {}).get("photo", 0) for a in own_libs); size[sel] = sz
    slot = {w: i + 1 for i, w in enumerate(persons)}
    for i, a in enumerate(shared): slot[a] = 6 + i if 6 + i <= 8 else 8
    kinds = [k for k in KIND_SLOT if any(cnt[w].get(k) for w in who_order)]
    tot_n = {k: sum(cnt[w].get(k, 0) for w in who_order) for k in KIND_SLOT}
    tot_s = {k: sum(size[w].get(k, 0) for w in who_order) for k in KIND_SLOT}
    all_bytes = sum(tot_s.values())
    q = lambda w: ("?person=" + urllib.parse.quote(w))
    charts = [
        (_("Elementi per tipo"), viz.donut([(_(KIND_NAMES[k]), tot_n[k], KIND_SLOT[k], KIND_TAB[k]) for k in kinds], lambda v: f"{v:,}".replace(",", "."),
                                           f"{sum(tot_n.values()):,}".replace(",", "."), _("elementi"), "n")),
        (_("Spazio per tipo"), viz.donut([(_(KIND_NAMES[k]), tot_s[k], KIND_SLOT[k], KIND_TAB[k]) for k in KIND_SLOT if tot_s[k]], _fmt_size, _fmt_size(all_bytes), _("su disco"), "s")),
        (_("Spazio per persona"), viz.donut([(w, sum(size[w].values()), slot[w], ("/photos" + q(w)) if w in shared else ("/search" + q(w))) for w in who_order], _fmt_size,
                                            _fmt_size(all_bytes), _("su disco"), "p")),
        (_("Elementi per persona"), viz.donut([(w, sum(cnt[w].values()), slot[w], ("/photos" + q(w)) if w in shared else ("/search" + q(w))) for w in who_order],
                                              lambda v: f"{v:,}".replace(",", "."), f"{sum(tot_n.values()):,}".replace(",", "."), _("elementi"), "e"))]
    if sel: charts = charts[:2]   # per una persona bastano tipo ed elementi
    table = [{"who": w, "shared": w in shared, "slot": slot[w], "n": cnt[w], "s": size[w], "tot": sum(size[w].values())} for w in who_order]
    cards = [v for v in _home_users() if not sel or v.get("label") == sel]
    views = [v for v in cards if v.get("type") == "iclouddrive"]
    sh_map = shared_map()
    for v in views:
        s = sh_map.get(v["label"]) or {}; v["shared_n"] = len(s.get("note") or ()) + len(s.get("liste") or ()) + len(s.get("drive") or ())
        # 3.31.0: i link dei servizi (sv["href"]) li prepara la scheda stessa: iCloud Drive → File, gli altri con persona e account
    idx_last = max((r["finished"] for r in runs), default=None)
    detail = {}
    if sel and cards:
        v = cards[0]; ct = v.get("container", "")
        runs = [r for r in runs if r["source"].split(":")[0] == sel]
        evs = [e for e in ah_events() if e.get("container") == ct][-10:]
        for e in evs: e["when"] = datetime.datetime.fromtimestamp(e["ts"]).strftime("%d/%m %H:%M")
        lines = [ANSI.sub("", l) for l in container_logs(ct, 400)] if v.get("exists") else []
        detail = {"cycles": v.get("cycles") or [], "autoheal": list(reversed(evs)), "log": [l for l in lines if not NOISE.search(l)][-15:], "name": v.get("name")}
    return render_template("home.html", sel=sel, person=sel, cards=cards, detail=detail, wx=weather(), charts=charts, table=table, kinds=list(KIND_SLOT), tot_n=tot_n, tot_s=tot_s, all_bytes=all_bytes, views=views, runs=runs,
                           kind_names=KIND_NAMES, kind_icons=KIND_ICONS, kind_tab=KIND_TAB, disk_when=(ago(datetime.datetime.fromtimestamp(dk["when"])) if dk.get("when") else ""),
                           disk_real=bool(dd), idx_last=(ago(datetime.datetime.fromtimestamp(idx_last)) if idx_last else ""), fmt_size=_fmt_size, fmt_date=_fmt_date,
                           fmt_n=lambda v: f"{v:,}".replace(",", "."), persons=persons)
# ---- Pulizia di Note, Promemoria, Calendario e Contatti (3.25): sono copie esatte di iCloud, quindi qui si mostrano solo i
# doppioni che stanno su iCloud (si sistemano dall'iPhone). Chiave: titolo + lunghezza (note), + scadenza (promemoria), + ora (eventi).
@app.route("/cleanup/dups")
def cleanup_dups():
    kind = request.args.get("kind", ""); person = request.args.get("person", "")
    if kind not in ("note", "reminder", "event", "contact"): abort(400)
    if person not in allowed_persons(): abort(403)
    key = {"note": "lower(trim(title)), size", "reminder": "lower(trim(title)), coalesce(date, 0), account",
           "event": "lower(trim(title)), date, account, json_extract(extra, '$.cal_id')", "contact": "lower(trim(title)), account"}[kind]
    con = SI.connect()
    try:
        rows = con.execute(f"""select id, title, account, date, size, path, json_extract(extra, '$.calendar') cal, json_extract(extra, '$.cal_id') cid from items where id in (
              select min(id) from items where kind=? and person=? and coalesce(trim(title), '') <> ''
              group by case when instr(path, '#') > 0 then substr(path, 1, instr(path, '#') - 1) else path end)
            and ({key}) in (select {key} from items where kind=? and person=? and coalesce(trim(title), '') <> ''
              and id in (select min(id) from items where kind=? and person=? group by case when instr(path, '#') > 0 then substr(path, 1, instr(path, '#') - 1) else path end)
              group by {key} having count(*) > 1)
            order by lower(title), date""", (kind, person, kind, person, kind, person)).fetchall()
    finally: con.close()
    groups = {}
    for r in rows:
        k = (r["title"] or "").strip().lower(), r["size"] if kind == "note" else None, r["date"] if kind in ("reminder", "event") else None, r["account"] if kind != "note" else None, r["cid"] if kind == "event" else None
        folder = os.path.basename(os.path.dirname(r["path"]))
        where = (r["cal"] or folder) if kind == "event" else folder   # nome del calendario, non il suo identificativo
        g = groups.setdefault(k, {"title": r["title"], "sub": " · ".join(x for x in (r["account"] or "", where if kind == "event" else "", _fmt_date(r["date"]) if r["date"] else "") if x), "items": []})
        g["items"].append({"id": r["id"], "label": where or r["account"] or str(r["id"])})
    return {"groups": [g for g in groups.values() if len(g["items"]) > 1][:400]}
# ---- Spedizioni (3.32.0): posta → spedizioni da consegnare → Ordini di Apple Wallet (vedi shipments.py)
import shipments as SH
def _ship_root():
    """3.33.0: la posta per le spedizioni sta nella cartella dei documenti scelta nella procedura guidata (non più /documents fisso)."""
    if not os.environ.get("SHIP_ROOT"):
        try: SH.ROOT = local_root("documents")
        except Exception as e: print(f"spedizioni: cartella dei documenti non trovata ({e})", flush=True)
_ship_root()
from bridge import carriers as BC
app.wsgi_app = SH.V1(app.wsgi_app)   # /v1/* = web service di Wallet, prima di Flask e quindi fuori dal login
app.jinja_env.globals["ship_summary"] = SH.summary   # 3.32.2: riquadro Spedizioni nel Riepilogo
import logging
class _NoDeviceIds(logging.Filter):
    """3.32.1: nei log delle richieste niente identificativi dei dispositivi Wallet né token (solo «…»)."""
    RX = re.compile(r"(/v1/devices/)[^/ ]+")
    def filter(self, rec):
        try:
            rec.msg = self.RX.sub(r"\1…", rec.getMessage()); rec.args = ()
        except Exception: pass
        return True
logging.getLogger("werkzeug").addFilter(_NoDeviceIds())
def _person_container():
    return {u.get("label", n): u.get("container", "") for n, u in cfg()["users"].items() if u.get("type") == "iclouddrive"}
_WD = {"it": ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"), "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")}
def _ship_when(iso):
    """«Oggi 13:50», «Ieri 09:12», «sabato 13:50» nell'ultima settimana, altrimenti «27/11/2026 19:57»."""
    try: d = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError): return iso or ""
    if d.tzinfo: d = d.astimezone().replace(tzinfo=None)
    days = (datetime.date.today() - d.date()).days; hm = d.strftime("%H:%M") if (d.hour or d.minute) else ""
    if days == 0: day = _("Oggi")
    elif days == 1: day = _("Ieri")
    elif days == -1: day = _("Domani")
    elif 1 < days < 7: day = _WD[ui.current_lang()][d.weekday()].capitalize()
    else: day = d.strftime("%d/%m/%Y")
    return f"{day} {hm}".strip()
def _ship(sid):
    s = next((x for x in SH.store.shipments() if x["id"] == sid), None)
    if not s: abort(404)
    if s["person"] not in allowed_persons(): abort(403)
    return s
@app.route("/shipments")
def shipments():
    persons = allowed_persons(); person = request.args.get("person", ""); sel = [person] if person in persons else persons
    rows = SH.visible(sel)
    carriers = sorted({(r["carrier"], r["carrier_name"]) for r in rows}, key=lambda x: x[1])
    if request.args.get("fcar"): rows = [r for r in rows if r["carrier"] == request.args["fcar"]]
    if request.args.get("fst"): rows = [r for r in rows if r["status"] == request.args["fst"]]
    rows = filt_py(rows, request.args, name=lambda r: " ".join(str(x) for x in (r["name"], r["tracking"], r.get("tracking_display") or "", r["carrier_name"], r.get("shop_name") or "")),
                   date=lambda r: r.get("last_update") or r["updated_at"], default="date")
    cur = next((r for r in rows if str(r["id"]) == request.args.get("s", "")), rows[0] if rows else None)
    return render_template("shipments.html", rows=rows, cur=cur, tl=SH.timeline(cur) if cur else [], persons=persons, person=person,
                           carriers=carriers, statuses=SH.STATUS_LABEL, st=SH.status(), can_sign=SH.ready(), when=_ship_when, mapkit=SH.mapkit_ready(),
                           all_carriers=sorted(((c, v["name"]) for c, v in BC.CARRIERS.items()), key=lambda x: x[1]), fmt_ts=lambda t: _fmt_date(t))
@app.route("/shipments/<int:sid>/wallet")
def shipment_wallet(sid):
    s = _ship(sid)
    if not SH.ready(): abort(503)
    pkg = SH.package_for(s["order_identifier"])
    name = re.sub(r"[^A-Za-z0-9-]", "", f"{s['carrier_name']}-{s.get('tracking_display') or s['tracking']}") + ".order"
    from flask import Response
    return Response(pkg, mimetype="application/vnd.apple.finance.order", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
@app.route("/api/mapkit-token")
def api_mapkit_token():
    """3.34.3: gettone MapKit JS (30 minuti, solo per l'origine della pagina) per Apple Mappe nella scheda Spedizioni."""
    if not SH.mapkit_ready(): abort(404)
    origin = (request.headers.get("X-Forwarded-Proto") or request.scheme) + "://" + request.host
    from flask import Response
    return Response(SH.mapkit_token(origin), mimetype="text/plain", headers={"Cache-Control": "no-store"})
@app.route("/shipments/<int:sid>/qr")
def shipment_qr(sid):
    """3.32.3: QR di ritiro (generato dal testo o immagine originale dell'email)."""
    s = _ship(sid); r = SH.qr_image(s)
    if not r: abort(404)
    from flask import Response
    return Response(r[0], mimetype=r[1], headers={"Cache-Control": "private, max-age=300"})
@app.route("/api/shipments/<int:sid>/route")
def api_shipment_route(sid):
    s = _ship(sid); pts = []; qs = SH.route_queries(s)
    for q in qs[:12]:   # al massimo 12 luoghi: la geocodifica fa una richiesta al secondo
        g = next((g for g in (geocode_q(x) for x in [q["q"]] + q.get("alts", [])) if g), None)
        if g and not (pts and [pts[-1]["lat"], pts[-1]["lon"]] == g):
            pts.append({"lat": g[0], "lon": g[1], "label": q["label"], "kind": q["kind"], "t": q.get("t", "")})
    # 3.36.3: Parcel non dà la destinazione; se il percorso ha luoghi e manca l'arrivo, l'arrivo è casa (posizione del sito)
    if pts and not any(q["kind"] in ("dest", "pickup") for q in qs):
        site = site_conf()
        try: pts.append({"lat": float(site["lat"]), "lon": float(site["lon"]), "label": site["place"] or _("Casa"), "kind": "dest", "t": ""})
        except (TypeError, ValueError): pass
    return {"points": pts, "geocode": bool(_settings().get("geocode"))}
@app.route("/shipments/<int:sid>", methods=["POST"])
def shipment_action(sid):
    s = _ship(sid); a = request.form.get("action", ""); back = url_for("shipments", person=request.args.get("person", ""), s=sid)
    if a == "rename":
        SH.store.set_data(sid, user_name=request.form.get("name", "").strip()[:80]); flash(_("Nome aggiornato"))
    elif a == "delivered":
        SH.store.set_data(sid, manual_status="delivered")
        SH.store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"], status="delivered", delivered_at=time.time())
        if SH.ready() and SH.store.push_tokens(s["order_identifier"]):
            from wallet_orders import apns
            apns.notify_order(SH.store, SH.apns_cfg(), s["order_identifier"])
        flash(_("Segnata come consegnata: esce dall'elenco e Wallet riceve l'ultimo stato")); back = url_for("shipments", person=request.args.get("person", ""))
    elif a == "hide":
        SH.store.set_data(sid, hidden=True); flash(_("Spedizione rimossa dall'elenco")); back = url_for("shipments", person=request.args.get("person", ""))
    elif a == "refresh":
        SH.store.set_data(sid, carrier_checked=0)
        threading.Thread(target=lambda: SH.run_once(_person_container(), SI.DB, lambda x: print(x, flush=True), [s["person"]]), daemon=True).start()
        flash(_("Aggiornamento avviato: ricarica la pagina fra qualche secondo"))
    else: abort(400)
    return redirect(back)
@app.route("/shipments/add", methods=["POST"])
def shipment_add():
    f = request.form; person = f.get("person", ""); code = f.get("carrier", ""); num = re.sub(r"[^0-9A-Za-z ]", "", f.get("tracking", ""))[:40].strip()
    if person not in allowed_persons() or code not in BC.CARRIERS or len(num.replace(" ", "")) < 6: flash(_("Servono persona, corriere e numero di tracking")); return redirect(url_for("shipments"))
    SH.store.upsert_shipment(person, code, BC.CARRIERS[code]["name"], num, status="in_transit", direction="in", last_update=time.time(),
                             tracking_display=BC.display(code, num), source="manuale", tracking_url=BC.tracking_url(code, num) or None,
                             source_note=_("Aggiunta manualmente"))
    sid = next(x["id"] for x in SH.store.shipments() if x["person"] == person and x["carrier"] == code and x["tracking_norm"] == re.sub(r"[^0-9A-Z]", "", num.upper()))
    if f.get("name", "").strip(): SH.store.set_data(sid, user_name=f["name"].strip()[:80])
    flash(_("Spedizione aggiunta")); return redirect(url_for("shipments", person=person, s=sid))
@app.route("/shipments/setup", methods=["GET", "POST"])
def shipments_setup():
    """Procedura guidata Wallet (3.32.0): per chi installa iCloud Control da zero, con i propri identificativi e certificati."""
    _admin_only()
    if request.method == "POST":
        a = request.form.get("action", "")
        try:
            if a == "ids":
                ok = lambda v, p: bool(re.fullmatch(p, v))
                ot, mi, te = (request.form.get(k, "").strip() for k in ("order_type_id", "merchant_id", "team_id"))
                if not (ok(ot, r"order\.[A-Za-z0-9.-]{3,120}") and ok(mi, r"merchant\.[A-Za-z0-9.-]{3,120}") and ok(te, r"[A-Z0-9]{10}")):
                    flash(_("Controlla i tre identificativi: order.…, merchant.… e il Team ID di 10 caratteri"))
                else: SH.save_conf(order_type_id=ot, merchant_id=mi, team_id=te); flash(_("Identificativi salvati"))
            elif a == "csr":
                SH.make_csr(request.form.get("cn", "")); flash(_("Chiave e richiesta di certificato generate nel container"))
            elif a == "cert":
                f = request.files.get("cert")
                data = f.read(64 * 1024) if f else b""
                if not data: flash(_("Scegli il file .cer scaricato dal portale Apple"))
                else: gen = SH.save_cert(data); flash(_("Certificato salvato; intermedio Apple WWDR {a0} scaricato", a0=gen))
            elif a == "url":
                u = request.form.get("public_url", "").strip()
                if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/?", u): flash(_("Serve un indirizzo https:// senza percorso, es. https://icloud.example.com/"))
                else: SH.save_conf(public_url=u); flash(_("Indirizzo pubblico salvato"))
            elif a == "mapkit":
                f = request.files.get("p8")
                SH.save_mapkit_key(f.read(4097) if f else b"", request.form.get("mapkit_key_id", "").strip().upper()); flash(_("Chiave MapKit JS salvata: la scheda Spedizioni usa Apple Mappe"))
            elif a == "parcel":   # 3.59.0: una chiave per persona
                k, who = request.form.get("parcel_key", "").strip(), request.form.get("parcel_person", "").strip()
                if who not in parcel_people(): abort(400)
                if k: SH.save_parcel_key(k, who); flash(_("Chiave di Parcel di {a0} salvata: le consegne arrivano al prossimo giro", a0=who))
                else: flash(_("Incolla la chiave API generata su web.parcelapp.net"))
            elif a == "parcel_off":
                who = request.form.get("parcel_person", "").strip()
                if who not in parcel_people(): abort(400)
                SH.remove_parcel_key(who); flash(_("Chiave di Parcel di {a0} rimossa", a0=who))
            elif a == "opts":
                SH.save_conf(email=request.form.get("email") == "on", days=max(7, min(90, int(request.form.get("days") or 30))),
                             interval=max(300, min(86400, int(request.form.get("interval") or 900)))); flash(_("Impostazioni salvate"))
            elif a == "test":
                import urllib.request
                u = SH.conf()["public_url"] + "v1/log"
                try:
                    code = urllib.request.urlopen(urllib.request.Request(u, data=b'{"logs":[]}', method="POST", headers={"User-Agent": "iCloudControl-prova"}), timeout=20).status
                    flash(_("Prova da Internet: {a0} risponde {a1}", a0=u, a1=code) if code == 200 else _("Prova: risposta {a0}", a0=code))
                except Exception as e:
                    flash(_("Prova non riuscita: {a0}. Controlla la rotta del tunnel e l'app Access con Bypass su /v1", a0=f"{type(e).__name__} {str(e)[:120]}"))
            else: abort(400)
        except RuntimeError as e:
            flash(str(e))
        return redirect(url_for("shipments_setup"))
    return render_template("shipments_setup.html", w=SH.wizard())
@app.route("/shipments/setup/csr")
def shipments_csr():
    _admin_only()
    if not os.path.exists(SH.CSR): abort(404)
    from flask import send_file
    return send_file(SH.CSR, as_attachment=True, download_name="order-type-id.csr", mimetype="application/pkcs10")
@app.route("/shipments/scan", methods=["POST"])
def shipment_scan():
    persons = allowed_persons()
    threading.Thread(target=lambda: SH.run_once(_person_container(), SI.DB, lambda x: print(x, flush=True), persons), daemon=True).start()
    flash(_("Controllo della posta avviato: ricarica la pagina fra qualche secondo")); return redirect(url_for("shipments", person=request.args.get("person", "")))
@app.route("/healthz")
def healthz(): return "ok"
@app.get("/privacy")
def privacy():
    # 3.47.1: informativa pubblica, senza login: Google la chiede per pubblicare l'app OAuth «In produzione» (Branding ›
    # «Link alle norme sulla privacy»). Testo fisso, nessun dato dell'installazione.
    return render_template("privacy.html")
@app.after_request
def _agg_after_change(resp):
    # 3.35.1: una modifica fatta dalla GUI (cancellare, spostare, sistemare…) rende vecchi i conteggi in memoria (SI.agg)
    if request.method == "POST" and session.get("user") and not request.path.startswith("/api/"): SI.agg_clear()
    return resp
# ---- Livello di sicurezza dell'impianto (3.47.0): logica in posture.py, qui solo i fatti veri
import posture as PO
def _mode(p):
    try: return os.stat(p).st_mode & 0o777
    except OSError: return None
def posture_facts():
    """Fatti per posture.valuta(): letti dallo stato vero (profili, risposta di prova, file, docker inspect), mai scritti a mano."""
    ps = {n: {"role": p.get("role"), "pw": bool(p.get("pw")), "totp_on": bool(p.get("totp_on")), "oidc": bool(p.get("oidc_sub"))}
          for n, p in accounts.profiles().items()}
    try: sh("true"); shell_free = False
    except TypeError: shell_free = True
    hdr = {}
    if has_request_context():   # una risposta finta passa dagli stessi after_request delle pagine vere
        r = app.process_response(app.make_response(("", 204)))
        csp = r.headers.get("Content-Security-Policy", "")
        r2 = app.process_response(app.make_response(("<!doctype html>", 200, {"Content-Type": "text/html; charset=utf-8"})))
        csp2 = r2.headers.get("Content-Security-Policy", "")
        hdr = {"frame": bool(r.headers.get("X-Frame-Options") or "frame-ancestors" in csp), "nosniff": r.headers.get("X-Content-Type-Options") == "nosniff",
               "csp": "script-src" in csp2 and "'unsafe-inline'" not in csp2.split("script-src", 1)[1].split(";", 1)[0]}
    oc = OL.conf(); configured = any(oc[p].get("client_id") for p in OL.PROVIDERS)
    cts, apw = [], []
    labs = [(u.get("label", n)).casefold() for n, u in cfg().get("users", {}).items()]
    for n, u in cfg().get("users", {}).items():
        if utype(u) != "iclouddrive": continue
        info = inspect(u["container"]) or {}
        ports = [k for k, v in ((info.get("HostConfig") or {}).get("PortBindings") or {}).items() if v]
        cts.append({"name": u["container"], "image": (info.get("Config") or {}).get("Image"), "ports": ports,
                    "running": bool((info.get("State") or {}).get("Running")), "accounts_mode": _mode(_acc_path(u)) if info else None})
        for a in acc_load(u):
            if a.get("type") in OL.TYPE and a.get("password") and not (a.get("oauth") or {}).get("refresh_token"):
                apw.append(f"{u.get('label', n)} · {a.get('label') or a.get('type')}")
    import devices as DV
    return {"profiles": ps, "pocket_id": bool(OIDC.conf()), "shell_free": shell_free,
            "cookie": {"httponly": app.config.get("SESSION_COOKIE_HTTPONLY"), "samesite": app.config.get("SESSION_COOKIE_SAMESITE")},
            "headers": hdr, "csrf": bool(app.config.get("CSRF_PROTEZIONE")), "dev_server": "gunicorn" not in sys.modules,
            "root": hasattr(os, "geteuid") and os.geteuid() == 0, "docker_sock": os.path.exists("/var/run/docker.sock"),
            "docker_proxy": DOCKER_VIA_PROXY, "docker_filtered": docker_filtered() if DOCKER_VIA_PROXY else False,
            "oauth": {"configured": configured, "file_mode": _mode(OL.FILE) if os.path.exists(OL.FILE) else None,
                      "ms_days": OL.secret_days_left(oc) if oc["microsoft"].get("client_id") else None},
            "iclouddr": cts, "app_passwords": apw, "self": _self_facts(), "label_admin_only": LABEL_ADMIN_ONLY,
            "dup_labels": sorted({l for l in labs if labs.count(l) > 1}),
            "devices": [{"id": d.get("id"), "name": d.get("name"), "last_seen": d.get("last_seen"), "created": d.get("created")} for d in DV.devices()],
            "enroll_confirm": bool(getattr(DV, "ENROLL_CONFIRM", False)),
            "apns_mode": _mode(DV.apns_conf()["p8"]) if os.path.exists(DV.apns_conf()["p8"]) else None}
def _self_facts():
    """Mount in scrittura e limite di memoria di iCloud Control (docker inspect di sé), per il controllo dei privilegi."""
    info = None
    for ref in (os.environ.get("SELF_CONTAINER", ""), os.environ.get("HOST_CONTAINERNAME", ""), os.environ.get("HOSTNAME", "")):
        if ref and not info:
            try: info = inspect(shlex.quote(ref))
            except Exception: info = None
    if not info: return {"known": False}
    hc = info.get("HostConfig") or {}
    rw = sorted(m.get("Destination", "") for m in info.get("Mounts", []) if m.get("RW"))
    # 3.54.0: appdata intera montata (tutti i container: Vaultwarden, Paperless, segreti) invece delle sole cartelle iclouddr-*
    wide = sorted(m.get("Destination", "") for m in info.get("Mounts", [])
                  if (m.get("Source") or "").rstrip("/") in ("/mnt/user", "/mnt/user/appdata", "/mnt/cache/appdata", "/mnt/cache", "/boot"))
    return {"known": True, "rw_mounts": rw, "mem_limit": hc.get("Memory") or 0, "pids_limit": hc.get("PidsLimit") or 0,
            "no_new_priv": any("no-new-privileges" in x for x in hc.get("SecurityOpt") or []),
            "cap_drop_all": "ALL" in [x.upper() for x in hc.get("CapDrop") or []], "wide_mounts": wide}
# 3.54.0 (passo 3 del piano «root, socket, mount»): Docker attraverso icloud-control-socket-proxy. DOCKER_HOST=tcp://… e niente
# /var/run/docker.sock; il proxy lascia passare solo exec, log, inspect e riavvio dei container iclouddr (exec anche su Immich)
# e rifiuta il resto, creazione di container compresa. La prova: un elenco delle immagini deve essere rifiutato.
DOCKER_VIA_PROXY = os.environ.get("DOCKER_HOST", "").startswith("tcp://")
_PROXY_CHECK = {"t": 0, "v": None}
def docker_filtered():
    """True se il Docker che vediamo rifiuta le chiamate fuori dall'elenco (cioè passa da un proxy che filtra). Cache 10 minuti."""
    if _PROXY_CHECK["v"] is not None and time.time() - _PROXY_CHECK["t"] < 600: return _PROXY_CHECK["v"]
    try: rc, _o, err = sh(["docker", "image", "ls", "-q"], 15)
    except Exception: rc, err = 1, ""
    v = rc != 0 and ("403" in err or "forbidden" in err.lower())
    _PROXY_CHECK.update(t=time.time(), v=v); return v
def posture():
    return PO.valuta(posture_facts(), os.environ.get("ICLOUDDR_IMAGE", ICLOUDDR_DEFAULT_IMAGE))
@app.get("/admin/sicurezza.json")
def admin_posture():
    _admin_only(); return jsonify(posture())
# 3.51.0: riepilogo in sola lettura per la sezione «Sicurezza» di Homepage (contratto in RepoCasa docs/sicurezza/riepilogo-homepage.md).
# Token dedicato POSTURE_TOKEN (--env-file del template): vuoto → l'endpoint non esiste (404); sbagliato → 401 e conta come
# tentativo fallito (stesso limitatore del login). Solo numeri: niente titoli, dettagli o rimedi dei controlli.
APP_VERSION = "3.65.3"
ui.ASSET_V = APP_VERSION; app.jinja_env.globals["asset_v"] = APP_VERSION   # 3.65.0: indirizzi di CSS, script e icone cambiano a ogni versione
@app.get("/api/sicurezza/riepilogo")
def posture_summary():
    tok = os.environ.get("POSTURE_TOKEN", "")
    if not tok: abort(404)
    if _throttled(): return jsonify(errore="troppi tentativi"), 429
    h = request.headers.get("Authorization", "")
    if not secrets.compare_digest((h[7:] if h.startswith("Bearer ") else "").encode(), tok.encode()):
        _fail(); r = jsonify(errore="non autorizzato"); r.status_code = 401; r.headers["Cache-Control"] = "no-store"; return r
    p = posture(); amb = request.args.get("ambito", "")
    if amb == "iclouddr":   # 3.52.0: carta a parte per i container iclouddr, stesso calcolo sui soli loro controlli
        sub = PO.riassunto([x for x in p["controlli"] if x["area"] == "iclouddr"])
        imgs = sorted({PO._ver(x.get("image")) for x in posture_facts().get("iclouddr") or []})
        p = {**p, **sub}; app_name = "iclouddr"; ver = ".".join(map(str, imgs[0])) if imgs else ""
    elif amb: abort(404)
    else: app_name, ver = "iCloud Control", APP_VERSION
    c = p.get("conteggi") or {}
    r = jsonify({"app": app_name, "versione": ver, "punteggio": p["punteggio"], "livello": p["livello"],
                 "ok": c.get(PO.OK, 0), "attenzione": c.get(PO.WARN, 0), "problemi": c.get(PO.RISK, 0),
                 "quando": datetime.datetime.fromtimestamp(p["quando"], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    r.headers["Cache-Control"] = "no-store"; return r
# ---- Confronto cloud ↔ Unraid, «Allinea a iCloud», cestino e ripristino (3.42.0): logica in allinea.py, qui i dati veri
import allinea as AL
def al_settings():
    try: v = json.load(open(SETTINGS_FILE)).get("allinea") or {}
    except (FileNotFoundError, ValueError): v = {}
    return v
def al_save_settings(v):
    try: d = json.load(open(SETTINGS_FILE))
    except (FileNotFoundError, ValueError): d = {}
    d["allinea"] = v; os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"; json.dump(d, open(tmp, "w"), indent=1, ensure_ascii=False); os.replace(tmp, SETTINGS_FILE)
    fm.CESTINO_GIORNI = AL.clamp_days(v.get("retention_days"))   # una retention sola anche per il cestino del file manager
class AllineaCtx:
    """I dati che allinea.Engine chiede: persone, elenchi di iclouddr, indice, account, cartelle e notifiche."""
    def _users(self):
        return {u.get("label", n): (n, u) for n, u in cfg()["users"].items() if utype(u) == "iclouddrive"}
    def persons(self): return list(self._users())
    def settings(self): return al_settings()
    def notify(self, text):
        try: notify(cfg(), text)
        except Exception as e: print(f"allinea: avviso non inviato ({e})", flush=True)
    def plan_dir(self): return os.path.join(APP_DIR, "state", "allinea-piani")
    def to_local(self, h): return host_to_local(h)
    def to_host(self, l): return _local_to_host(l)
    def _share(self, h):
        for k in ("documents", "photos"):
            r = (destinations().get(k) or "").rstrip("/")
            if r and (h == r or h.startswith(r + "/")): return r
        return os.path.dirname(h)
    def trash_root(self, h): return os.path.join(host_to_local(self._share(h)), AL.TRASH_DIR)
    def share_rel(self, h): r = self._share(h); return h[len(r):].lstrip("/")
    def _cont(self, person):
        nu = self._users().get(person)
        info = inspect(nu[1]["container"]) if nu else None
        return (nu, info, mounts(info) if info else {})
    def _elenco(self, person, kind):
        nu, info, m = self._cont(person)
        if not info: return None
        f = os.path.join(host_to_local(m.get("/config", "")), f"elenco-icloud-{kind}.json.gz")
        try: return elenco(f, m)
        except Exception as e: print(f"allinea: elenco {(person, kind)}: {e}", flush=True); return None
    def drive(self, person):
        nu, info, m = self._cont(person)
        dh = m.get("/icloud/drive")
        return {"roots": [(dh.rstrip("/"), "iCloud Drive")], "elenco": self._elenco(person, "drive")} if dh else None
    def photos(self, person):
        nu, info, m = self._cont(person)
        roots = [(src.rstrip("/"), os.path.basename(src.rstrip("/"))) for dst, src in sorted(m.items()) if dst.startswith("/icloud/photos")]
        return {"roots": roots, "elenco": self._elenco(person, "foto")} if roots else None
    def index_rows(self, kind, person):
        c = SI.connect()
        try:
            if kind == "mail":
                return [(r[0], r[1], {"folder": r[2], "title": r[3], "from": r[4]}) for r in c.execute("select path, size, json_extract(extra, '$.folder'), title, json_extract(extra, '$.from') from items where kind='mail' and person=?", (person,))]
            return [(r[0], r[1], None) for r in c.execute("select path, size from items where kind=? and person=?", (kind, person))]
        finally: c.close()
    def forget(self, paths):
        """3.55.0: toglie dall'indice i file appena spostati nel cestino (senza aspettare la scansione dopo)."""
        c = SI.connect()
        try:
            for i in range(0, len(paths), 500):
                part = list(paths[i:i + 500]); q = ",".join("?" * len(part))
                c.execute(f"delete from fts where rowid in (select id from items where path in ({q}))", part)
                c.execute(f"delete from items where path in ({q})", part)
            c.commit()
        finally: c.close()
        SI.agg_clear()
    def index_count(self, kind, person):
        c = SI.connect()
        try: return c.execute("select count(*) from items where kind=? and person=?", (kind, person)).fetchone()[0]
        finally: c.close()
    def _person_dir(self, m):
        dh = m.get("/icloud/drive", ""); return (m.get("/icloud/persona") or (os.path.dirname(dh) if dh else "")).rstrip("/")
    def mail_accounts(self, person):
        nu, info, m = self._cont(person)
        if not info: return []
        ph, conf = self._person_dir(m), host_to_local(m.get("/config", "")); out = []
        for a in acc_load(nu[1]):
            if not a.get("mail") or not a.get("id"): continue
            try: sv = json.load(open(os.path.join(conf, "inventario", f"posta-{a['id']}.json")))
            except (OSError, ValueError): sv = None
            out.append({"account": acc_folder(a), "root": f"{ph}/{acc_folder(a)}/Posta", "server": sv})
        return out
    def pim_bases(self, person):
        nu, info, m = self._cont(person)
        if not info: return []
        ph = self._person_dir(m); out = []
        if m.get("/icloud/pim"): out.append((m["/icloud/pim"].rstrip("/"), "iCloud"))
        for a in acc_load(nu[1]):
            b = f"{ph}/{acc_folder(a)}"
            if b not in [x[0] for x in out]: out.append((b, acc_folder(a)))
        return out
    def _pim_status(self, person):
        nu, info, m = self._cont(person)
        try: return json.load(open(os.path.join(host_to_local(m.get("/config", "")), "pim-status.json")))
        except (OSError, ValueError, TypeError): return {}
    def cloud_only_pim(self, person, scope):
        if scope != "note": return 0
        nu, info, m = self._cont(person)
        try:
            d = json.load(open(os.path.join(host_to_local(m.get("/icloud/pim", "")), "Note", "indice.json")))
            return len(d.get("protette") or []) + len(d.get("errori") or [])
        except (OSError, ValueError, TypeError): return 0
    def pim_ok(self, person, scope):
        st = self._pim_status(person)
        if scope in ("note", "promemoria"):
            return bool(st.get("ok")), (st.get("error") or ""), st.get("finished")
        key = {"calendario": "calendar", "contatti": "contacts"}[scope]; errs, when = [], None
        for acc in (st.get("accounts") or {}).values():
            e = (acc.get("errors") or {}).get(key)
            if e: errs.append(f"{acc.get('label')}: {e}")
            when = max(when or 0, (acc.get(key) or {}).get("when") or 0) or when
        return (not errs), " · ".join(errs)[:300], when
AL_ENGINE = AL.Engine(AL.Store(os.path.join(APP_DIR, "state", "allinea.db")), AllineaCtx())
_ALC = {"t": 0, "v": None, "busy": False}
def al_compare(fresh=False):
    """Confronto di tutte le persone, rifatto in background al più ogni 10 minuti (o subito dopo un'azione)."""
    if fresh or _ALC["v"] is None or time.time() - _ALC["t"] > 600:
        if _ALC["v"] is None or fresh:
            _ALC.update(v=AL_ENGINE.compare(), t=time.time())
        elif not _ALC["busy"]:
            def run():
                _ALC["busy"] = True
                try: _ALC.update(v=AL_ENGINE.compare(), t=time.time())
                except Exception as e: print(f"allinea: confronto {e}", flush=True)
                finally: _ALC["busy"] = False
            threading.Thread(target=run, daemon=True).start()
    return _ALC["v"]
def al_compare_after(wait=10):
    """3.54.4: dopo un'azione (sposta, ripristina) il confronto si rifà in un thread e la risposta lo aspetta al più `wait`
    secondi. Di solito dura 2-3 s; il 14/12/2026, dopo 865 file spostati, ne ha impiegati ~48 e l'app (attesa 60 s) ha
    mostrato «Server non raggiungibile» con lo spostamento già fatto. Se non finisce in tempo, finisce in background."""
    def run():
        try: _ALC.update(v=AL_ENGINE.compare(), t=time.time())
        except Exception as e: print(f"allinea: confronto {e}", flush=True)
    t = threading.Thread(target=run, daemon=True); t.start(); t.join(wait)
    SI.agg_clear()
def allinea_loop():
    """Ogni 10 minuti: registra gli elenchi nuovi (giri in cui un file manca), cancella dal cestino ciò che è scaduto, avvisa
    delle scadenze vicine e rifà il confronto. Le novità pronte per «Allinea» arrivano come riepilogo (3.47.0, AL.Engine.digest):
    al più uno al giorno, solo con elementi mai annunciati."""
    time.sleep(90)
    fm.CESTINO_GIORNI = AL.clamp_days(al_settings().get("retention_days"))
    while True:
        try:
            news = AL_ENGINE.track()
            for p, sc, ok, why in news:
                if not ok: print(f"allinea: elenco {p} {sc} non affidabile: {why}", flush=True)
            AL_ENGINE.expire()
            v = al_compare(fresh=True)
            txt = AL_ENGINE.digest(v)
            if txt: AL_ENGINE.ctx.notify(txt)
        except Exception as e: print(f"allinea: {type(e).__name__}: {e}", flush=True)
        time.sleep(600)
def _al_person_ok(p):
    if p and p not in allowed_persons(): abort(403)
def _al_json():
    if not request.is_json: abort(400)   # solo JSON: da un altro sito il browser deve chiedere prima (CORS), e qui non risponde
    return request.get_json(silent=True) or {}
def _al_filter(v):
    ok = set(allowed_persons()); out = [p for p in v["persone"] if p["persona"] in ok]
    tot = {k: sum(p["totale"][k] for p in out) for k in ("solo_cloud", "solo_nas", "entrambi", "diversi", "pronti")}
    return {"persone": out, "totale": tot, "quando": v["quando"]}
@app.route("/allinea")
def allinea_page():
    st = AL_ENGINE.settings()
    return render_template("allinea.html", scopes=AL.SCOPES, settings=st, is_admin=(not accounts.any_password()) or accounts.is_admin(me()),
                           persons=allowed_persons())
@app.get("/allinea/api/confronto")
def allinea_api_compare():
    return jsonify(_al_filter(al_compare(fresh=request.args.get("fresh") == "1")))
@app.get("/allinea/api/elementi")
def allinea_api_items():
    a = request.args; p = a.get("persona", ""); _al_person_ok(p or None)
    sc = a.get("ambito") or None
    if sc and sc not in AL.SCOPES: abort(400)
    w = a.get("quali", "solo_nas") if a.get("quali") in ("solo_nas", "solo_cloud", "diversi", "pronti") else "solo_nas"
    da = int(a.get("da", 0) or 0)
    if p and sc:
        return jsonify(AL_ENGINE.items(p, sc, w, a.get("sotto") or None, da, 200))
    # 3.64.0: Totali e capsule della persona toccabili: la categoria su tutte le persone visibili (o una) e tutti gli ambiti
    return jsonify(AL.Engine.items_all(al_compare(), [p] if p else allowed_persons(), w, sc, da, 200))
@app.post("/allinea/api/prova")
def allinea_api_dry():
    d = _al_json(); p = d.get("persona") or None; sc = d.get("ambito") or None
    if sc and sc not in AL.SCOPES: abort(400)
    if p: _al_person_ok(p)
    elif not ((not accounts.any_password()) or accounts.is_admin(me())):
        p = _icloud_label_of_me() or abort(403)   # «tutto» per chi non è amministratore = la propria persona
    paths = d.get("elementi") if isinstance(d.get("elementi"), list) else None
    return jsonify(AL_ENGINE.dry_run(me() or "admin", p, sc, paths, d.get("sotto") or None,
                                     anche_non_pronti=bool(d.get("anche_non_pronti")) and paths is not None))
@app.post("/allinea/api/esegui")
def allinea_api_run():
    d = _al_json()
    try: r = AL_ENGINE.execute(str(d.get("id", "")), me() or "admin", forza=bool(d.get("forza")))
    except (ValueError, FileNotFoundError) as e: return jsonify({"ok": False, "errore": str(e)}), 400
    al_compare_after(); return jsonify(r)
@app.get("/allinea/api/cestino")
def allinea_api_trash():
    p = request.args.get("persona") or None; _al_person_ok(p)
    ok = set(allowed_persons())
    rows = [r for r in AL_ENGINE.trash_list(p, request.args.get("ambito") or None) if r["person"] in ok]
    for r in rows: r.pop("extra", None)
    return jsonify({"elementi": rows[:2000], "totale": len(rows), "giorni": AL_ENGINE.settings()["retention_days"]})
@app.post("/allinea/api/ripristina")
def allinea_api_restore():
    d = _al_json(); p = d.get("persona") or None; _al_person_ok(p)
    ok = set(allowed_persons()); ids = d.get("ids")
    if ids is not None: ids = [r["id"] for r in AL_ENGINE.trash_list() if r["id"] in {int(i) for i in ids} and r["person"] in ok]
    elif not p and not ((not accounts.any_password()) or accounts.is_admin(me())): p = _icloud_label_of_me() or abort(403)
    r = AL_ENGINE.restore(me() or "admin", ids, p, d.get("ambito") or None); al_compare_after(); return jsonify(r)
@app.post("/allinea/api/elimina")
def allinea_api_purge():
    d = _al_json(); ok = set(allowed_persons())
    ids = [r["id"] for r in AL_ENGINE.trash_list() if r["id"] in {int(i) for i in d.get("ids") or []} and r["person"] in ok]
    return jsonify(AL_ENGINE.purge(me() or "admin", ids))
@app.get("/allinea/api/registro")
def allinea_api_log():
    return jsonify({"elementi": AL_ENGINE.jobs(100)})
@app.post("/allinea/api/impostazioni")
def allinea_api_settings():
    _admin_only(); d = _al_json(); v = al_settings()
    if "retention_days" in d: v["retention_days"] = AL.clamp_days(d["retention_days"])
    if "soglia_n" in d: v["soglia_n"] = max(1, min(100000, int(d["soglia_n"])))
    if "soglia_pct" in d: v["soglia_pct"] = max(0.1, min(100.0, float(d["soglia_pct"])))
    if d.get("avvisi") in AL.AVVISI: v["avvisi"] = d["avvisi"]
    al_save_settings(v); return jsonify({"ok": True, **AL_ENGINE.settings()})
# ---- procedura guidata di primo avvio (3.33.0): solo su un'installazione nuova e non configurata, vedi setup_wizard.py
import setup_wizard
setup_wizard.init(app, globals(), os.path.join(APP_DIR, "state", "setup_code"))
# ---- app iPhone «iCloud Control» (3.33.0): API /api/bridge/v1 fuori dal login, schede «Casa» e «App iPhone», vedi devices.py
import devices
devices.init(app, globals())
_BG = {"on": False}
def start_background():
    """I lavori in background, una volta sola per processo. 3.53.0: con gunicorn li avvia l'hook post_worker_init
    (gunicorn.conf.py, un solo worker); con «python3 app.py» il blocco qui sotto."""
    if _BG["on"]: return
    _BG["on"] = True
    setup_wizard.announce()   # installazione nuova: codice della procedura guidata nel log
    threading.Thread(target=ah_loop, daemon=True).start()   # controlli (se AUTOHEAL) e invio degli avvisi accodati di notte
    threading.Thread(target=idx_loop, daemon=True).start()  # indice di ricerca
    threading.Thread(target=SI.agg_loop, daemon=True).start()  # 3.35.1: conteggi delle pagine rinfrescati in background
    threading.Thread(target=geo_loop, daemon=True).start()  # coordinate e data di scatto delle foto
    if THUMB_WARM: threading.Thread(target=thumb_warm_loop, daemon=True).start()   # miniature preparate in anticipo
    threading.Thread(target=disk_loop, daemon=True).start()  # spazio su disco per persona e tipo (ogni 6 ore)
    threading.Thread(target=svc_loop, daemon=True).start()   # 3.29.0: avvisi sui servizi esterni (Apple, Google, Microsoft)
    threading.Thread(target=SH.loop, args=(_person_container, SI.DB, lambda x: print(x, flush=True)), daemon=True).start()   # 3.32.0: spedizioni
    threading.Thread(target=allinea_loop, daemon=True).start()   # 3.42.0: confronto con il cloud, scadenze del cestino
    threading.Thread(target=oauth_loop, daemon=True).start()     # 3.46.0: avvisi degli account collegati con OAuth
    threading.Thread(target=VG.loop, args=(_vg_notify, lambda x: print(x, flush=True)), daemon=True).start()   # 3.60.0: viaggi e WAF di Cloudflare
if __name__ == "__main__":
    start_background()
    app.run(host="0.0.0.0", port=PORT, debug=False)
