"""Procedura guidata di primo avvio (3.33.0): porta un'installazione nuova di iCloud Control da zero a una persona che scarica.

Compare da sola SOLO su un'installazione nuova e non configurata: nessun profilo con password, nessun utente in config.json e
procedura mai conclusa. Un aggiornamento di un'installazione esistente non la mostra mai (le installazioni esistenti hanno già
profili e utenti). Una volta iniziata si può riprendere fino a «Finisci» o «Salta la procedura».

Passi: benvenuto (codice di installazione dal log del container) → amministratore → luogo (meteo e festività) → bot Telegram
(facoltativo) → cartelle su Unraid → prima persona e il suo container iclouddr → primo accesso Apple → posta e calendari →
indirizzo pubblico e tunnel (facoltativi, con il collegamento alla procedura Wallet) → riepilogo.

Stato in /app/state/settings.json → "setup": {"started", "step", "person", "done"}. Codice di installazione in
/app/state/setup_code (600), scritto nel log a ogni avvio finché la procedura non è conclusa. Le pagine dei singoli passi
(cartelle, Telegram, luogo, primo accesso Apple) restano aperte agli amministratori anche dopo, come impostazioni.
"""
import json, os, re, secrets, shlex, subprocess, time, urllib.parse, urllib.request
from flask import request, redirect, url_for, render_template, flash, abort, session, jsonify

_G = {}


class _A:
    def __getattr__(self, k):
        return _G[k]


A = _A()
STEPS = [("welcome", "Benvenuto"), ("admin", "Amministratore"), ("place", "Luogo"), ("telegram", "Telegram"), ("folders", "Cartelle"),
         ("person", "Persona"), ("apple", "Accesso Apple"), ("accounts", "Posta e calendari"), ("public", "Indirizzo pubblico"), ("iphone", "App iPhone"), ("done", "Riepilogo")]
KEYS = [k for k, _l in STEPS]
PUBLIC = ("setup", "setup_step", "static", "healthz", "prefs", "svc_summary", "login", "login_2fa", "recover")
# pagine che la procedura usa o apre durante i passi (aggiunta degli account, profilo per il 2FA, procedura Wallet)
ALLOWED = PUBLIC + ("account", "logout", "u_acc_add", "u_sync", "shipments_setup", "shipments_csr", "devices_page")
STAY = {"place", "telegram", "folders", "public"}   # fuori dalla procedura, salvare queste pagine non porta al passo dopo
HOLIDAYS = [("", "Nessuno"), ("it_it", "Italia"), ("ch_it", "Svizzera (italiano)"), ("ch_de", "Svizzera (tedesco)"), ("ch_fr", "Svizzera (francese)"),
            ("de_de", "Germania"), ("at_de", "Austria"), ("fr_fr", "Francia"), ("be_fr", "Belgio (francese)"), ("be_nl", "Belgio (olandese)"),
            ("nl_nl", "Paesi Bassi"), ("es_es", "Spagna"), ("pt_pt", "Portogallo"), ("gb_en", "Regno Unito"), ("se_sv", "Svezia"), ("dk_da", "Danimarca"),
            ("no_nb", "Norvegia"), ("fi_fi", "Finlandia"), ("pl_pl", "Polonia"), ("us_en", "Stati Uniti"), ("ca_en", "Canada (inglese)"),
            ("ca_fr", "Canada (francese)"), ("mx_es", "Messico"), ("br_pt", "Brasile"), ("au_en", "Australia"), ("jp_ja", "Giappone")]
HOL_FMT = "https://calendars.icloud.com/holidays/{}.ics"
KEYRING_SYSTEM = "icloudpy://icloud-password"   # quello di icloudpy (utils.py) dentro iclouddr


# ---- stato
def state():
    return A._settings().get("setup", {})


def save_state(**kw):
    d = A._settings(); d.setdefault("setup", {}).update(kw); A._save_settings(d)


def fresh():
    """Installazione nuova e non configurata: nessuna password, nessun utente e procedura mai conclusa."""
    try:
        users = A.cfg().get("users") or {}
    except (FileNotFoundError, ValueError):
        users = {}
    return not state().get("done") and not A.accounts.any_password() and not users


def active():
    s = state()
    return not s.get("done") and (bool(s.get("started")) or fresh())


CODE_FILE = None


def setup_code():
    """Codice di installazione: chi apre la pagina deve leggerlo nel log del container (Unraid → Docker → icloud-control → Log)."""
    try:
        return open(CODE_FILE).read().strip()
    except FileNotFoundError:
        c = "-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4)) for _ in range(3))
        os.makedirs(os.path.dirname(CODE_FILE), exist_ok=True)
        with open(CODE_FILE, "w") as f:
            f.write(c)
        os.chmod(CODE_FILE, 0o600)
        return c


def announce():
    """All'avvio: se la procedura serve, scrive nel log il codice e l'indirizzo."""
    try:
        if active() and not A.accounts.any_password():
            port = os.environ.get("GUI_PORT", "8787")
            print(f"PROCEDURA GUIDATA: installazione nuova. Apri http://<indirizzo di Unraid>:{port}/setup e scrivi il codice di installazione: {setup_code()}", flush=True)
    except Exception as e:
        print(f"procedura guidata: {e}", flush=True)


def _admin_ok():
    """Prima dell'amministratore basta il codice di installazione; dopo serve un profilo amministratore."""
    if A.accounts.any_password():
        return bool(A.me() and A.accounts.is_admin(A.me()))
    return bool(session.get("setup_ok"))


def _next(step):
    i = KEYS.index(step)
    return KEYS[min(i + 1, len(KEYS) - 1)]


def _go(step):
    if active():
        save_state(step=step)
    elif (request.view_args or {}).get("step") in STAY:
        step = request.view_args["step"]
    return redirect(url_for("setup_step", step=step))


# ---- passi: dati per la pagina
def _mount_rows():
    return [{"host": h, "local": l} for h, l in A.data_mounts()]


def _shares():
    """Cartelle di primo livello di /mnt/user (le share di Unraid), se iCloud Control le vede."""
    loc = A.host_to_local("/mnt/user")
    try:
        return sorted(x for x in os.listdir(loc) if not x.startswith(".") and os.path.isdir(os.path.join(loc, x))) if A.reachable("/mnt/user") else []
    except OSError:
        return []


def _suggest():
    d = dict(A.destinations()); mu = A.reachable("/mnt/user")
    for k, v in (("documents", "/mnt/user/documents"), ("photos", "/mnt/user/photos"), ("appdata", "/mnt/user/appdata")):
        if not d.get(k) and mu:
            d[k] = v
    return d


def _person():
    n = request.values.get("u") or state().get("person", "")
    u = A.cfg()["users"].get(n)
    return (n, u) if u and A.utype(u) == "iclouddrive" else ("", None)


def _session_days(u):
    info = A.inspect(u["container"])
    if not info:
        return None, False
    conf = A.host_to_local(A.mounts(info).get("/config", ""))
    return A.drive_days(conf) if conf else "", info.get("State", {}).get("Running", False)


def _auth_log(cont):
    rc, out, _e = A.dexec(cont, "tail -c 2000 /tmp/2fa.log 2>/dev/null")
    out = re.sub(r"\x1b\[[0-9;]*m", "", out or "")
    st = "idle"
    if "EXIT=0" in out:
        st = "ok"
    elif "EXIT=" in out or re.search(r"Bad username or password|Failed to verify|RuntimeError", out):
        st = "error"
    elif re.search(r"Two-step authentication required|validation code", out):
        st = "code"
    elif A.d_auth_running(cont):
        st = "running"
    if st == "error" and "EXIT=" not in out:
        # dopo un rifiuto icloud cancella la password dal portachiavi e ne chiede un'altra, restando appeso: si chiude
        A.dexec(cont, 'pkill -f "[i]cloud --username" 2>/dev/null; rm -f /tmp/2fa.fifo; echo EXIT=1 >> /tmp/2fa.log')
    noise = re.compile(r"GetPassWarning|fallback_getpass|may be echoed|Enter iCloud password|^EXIT=")
    lines = [l.strip() for l in out.splitlines() if l.strip() and not noise.search(l)][-6:]
    return st, lines


def _tg_api(token, method, **params):
    url = f"https://api.telegram.org/bot{token}/{method}" + ("?" + urllib.parse.urlencode(params) if params else "")
    try:
        d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "icloud-control"}), timeout=15).read())
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
        except Exception:
            d = {"ok": False, "description": str(e)}
    except Exception as e:
        d = {"ok": False, "description": f"{type(e).__name__}: {str(e)[:120]}"}
    return d


def _ctx(step):
    s = state(); c = A.cfg(); tg = A.tg_conf(); site = A.site_conf()
    n, u = _person()
    persons = [(k, v) for k, v in c["users"].items() if A.utype(v) == "iclouddrive"]
    days, running = _session_days(u) if u else (None, False)
    hol = next((k for k, _l in HOLIDAYS if k and HOL_FMT.format(k) == site["holidays"]), "custom" if site["holidays"] else "")
    d = _suggest()
    return dict(step=step, steps=STEPS, keys=KEYS, s=s, fresh_admin=not A.accounts.any_password(), admin_name=A.accounts.ADMIN,
                admin=A.accounts.get(A.accounts.ADMIN) or {}, tg=tg, tg_chats=session.get("setup_tg_chats", []), notify=A.nset(), site=site,
                holidays=HOLIDAYS, hol=hol, tz=os.environ.get("TZ", ""), mounts=_mount_rows(), shares=_shares(), dest=d,
                dest_saved=bool(c.get("destinations")), mu=A.reachable("/mnt/user"), preview=A.person_paths("Persona", "persona", d),
                persons=persons, pname=n, pu=u, days=days, running=running, image=os.environ.get("ICLOUDDR_IMAGE", ""),
                accs=A.acc_load(u) if u else [], pl=(u or {}).get("label", ""), pdir=A.person_paths((u or {}).get("label", ""), "x", d)["person"] if u else "",
                public_url=A._settings().get("site", {}).get("public_url", ""), wallet=_wallet_ok(), places=session.get("setup_places", []),
                **_iphone_ctx(step))


def _iphone_ctx(step):
    """Passo «App iPhone»: QR monouso per il profilo che fa la procedura e scarto dell'orologio da time.apple.com."""
    if step != "iphone":
        return {}
    import devices as D
    me = A.me() or A.accounts.ADMIN
    pub = A._settings().get("site", {}).get("public_url", "")
    qr = D.enroll_qr(me, pub or None) if request.args.get("qr") else None
    return {"iphone_qr": qr, "clock": D.clock_check(), "apns_ready": D.apns_conf()["ready"]}


def _wallet_ok():
    try:
        return bool(A.SH.wizard()["steps"].get("ok"))
    except Exception:
        return False


# ---- azioni
def _post(step):
    f = request.form; act = f.get("action", "")
    if act == "skip":
        return _go(_next(step))
    if step == "welcome":
        if A.accounts.any_password():
            return _go("admin")
        if A._throttled():
            flash(A._("Troppi tentativi: riprova fra qualche minuto")); return _go("welcome")
        if secrets.compare_digest(re.sub(r"[^a-z0-9]", "", f.get("code", "").lower()), re.sub(r"[^a-z0-9]", "", setup_code())):
            session["setup_ok"] = True; save_state(started=time.time()); return _go("admin")
        A._fail(); flash(A._("Codice non valido: lo trovi nel log del container (Unraid → Docker → icloud-control → Log)")); return _go("welcome")
    if not _admin_ok():
        abort(403)
    if step == "admin":
        if A.accounts.any_password():
            return _go("place")
        pw = f.get("password", "")
        if len(pw) < 8 or pw != f.get("confirm"):
            flash(A._("Password nuova: almeno 8 caratteri e uguale nei due campi")); return _go("admin")
        A.accounts.bootstrap(); A.accounts.set_password(A.accounts.ADMIN, pw)
        if f.get("lang") in A.ui.LANGS:
            A.accounts.update(A.accounts.ADMIN, lang=f["lang"])
        A._complete_login(A.accounts.ADMIN, True); save_state(started=state().get("started") or time.time())
        try:
            os.remove(CODE_FILE)
        except OSError:
            pass
        flash(A._("Profilo {a0} creato: da «Il mio profilo» puoi attivare la verifica in due passaggi.", a0=A.accounts.ADMIN)); return _go("place")
    if step == "place":
        if act == "search":
            q = f.get("q", "").strip()
            if q and not A.AM.ready():   # 3.66.0: solo Apple Mappe (prima il geocoder di Open-Meteo)
                flash(A._("Per cercare la città serve la chiave di Apple Mappe (Spedizioni › Impostazioni). Intanto scrivi latitudine e longitudine qui sotto."))
            elif q:
                try:
                    session["setup_places"] = A.AM.search(q, lang=A.ui.current_lang() or "it")
                    if not session["setup_places"]:
                        flash(A._("Nessun luogo trovato con questo nome"))
                except Exception as e:
                    flash(A._("Ricerca non riuscita: {a0}", a0=str(e)[:120]))
            return _go("place")
        kw = {}
        if f.get("place_pick"):
            try:
                p = session.get("setup_places", [])[int(f["place_pick"])]; kw.update(place=p["name"], lat=str(p["lat"]), lon=str(p["lon"]))
            except (ValueError, IndexError):
                pass
        elif f.get("lat_m", "").strip() and f.get("lon_m", "").strip():   # 3.66.0: coordinate scritte a mano
            try:
                la, lo = float(f["lat_m"].replace(",", ".")), float(f["lon_m"].replace(",", "."))
                if not (-90 <= la <= 90 and -180 <= lo <= 180): raise ValueError
                kw.update(place=f.get("place_m", "").strip() or f.get("q", "").strip(), lat=f"{la:.2f}", lon=f"{lo:.2f}")
            except ValueError:
                flash(A._("Latitudine e longitudine non valide (es. 41.90 e 12.50)")); return _go("place")
        elif f.get("no_weather") == "on":
            kw.update(place="", lat="", lon="")
        h = f.get("holidays", "")
        kw["holidays"] = f.get("holidays_url", "").strip() if h == "custom" else (HOL_FMT.format(h) if h in dict(HOLIDAYS) and h else "")
        if kw["holidays"] and not re.fullmatch(r"https://\S+", kw["holidays"]):
            flash(A._("L'indirizzo del calendario deve iniziare con https://")); return _go("place")
        A._save_site(**kw); session.pop("setup_places", None); flash(A._("Luogo salvato")); return _go("telegram")
    if step == "telegram":
        if act == "token":
            t = f.get("token", "").strip()
            if not re.fullmatch(r"\d{5,15}:[A-Za-z0-9_-]{30,60}", t):
                flash(A._("Il token del bot ha la forma 123456789:AA… (te lo dà @BotFather)")); return _go("telegram")
            r = _tg_api(t, "getMe")
            if not r.get("ok"):
                flash(A._("Telegram non accetta il token: {a0}", a0=r.get("description", ""))); return _go("telegram")
            A.tg_save(token=t, pending=True, bot=r["result"].get("username", "")); session.pop("setup_tg_chats", None)
            flash(A._("Bot @{a0} riconosciuto. Ora scrivigli un messaggio da Telegram (e aggiungilo al gruppo, se ne vuoi uno), poi premi «Cerca le chat».", a0=r["result"].get("username", ""))); return _go("telegram")
        if act == "chats":
            t = A.tg_conf()["pending_token"] or A.tg_conf()["token"]
            r = _tg_api(t, "getUpdates", timeout=0) if t else {"ok": False, "description": "token"}
            if not r.get("ok"):
                flash(A._("Telegram: {a0}", a0=r.get("description", ""))); return _go("telegram")
            seen = {}
            for upd in r.get("result", []):
                m = upd.get("message") or upd.get("my_chat_member") or upd.get("channel_post") or {}
                ch = m.get("chat") or {}
                if ch.get("id"):
                    seen[ch["id"]] = {"id": ch["id"], "type": ch.get("type", ""), "name": ch.get("title") or " ".join(x for x in (ch.get("first_name"), ch.get("last_name")) if x) or ch.get("username", "")}
            session["setup_tg_chats"] = list(seen.values())
            if not seen:
                flash(A._("Nessuna chat trovata: scrivi un messaggio al bot e riprova"))
            return _go("telegram")
        if act == "save":
            priv = f.get("private", "").strip(); group = f.get("group", "").strip()
            if not re.fullmatch(r"\d{4,15}", priv) or (group and not re.fullmatch(r"-\d{4,20}", group)):
                flash(A._("Scegli la tua chat privata (e, se vuoi, un gruppo)")); return _go("telegram")
            allowed = ",".join(x for x in (priv, group) if x)
            if A.tg_conf()["from_env"]:
                flash(A._("Token e chat sono già nelle variabili del template: cambiali da Unraid")); return _go("folders")
            A.tg_save(pending=False, allowed=allowed)
            n = A.nset(); n["chat"] = priv if f.get("notify") == "private" or not group else group; A.save_nset(n)
            A.accounts.update(A.me() or A.accounts.ADMIN, telegram=priv)
            A.telegram(n["chat"], "✅ iCloud Control: bot collegato. Da qui arrivano gli avvisi; per il rinnovo dell'accesso Apple scrivi #nome auth e poi #nome 123456.")
            session.pop("setup_tg_chats", None)
            flash(A._("Bot collegato: ti ho mandato un messaggio di prova. Il bot comincia a rispondere entro 30 secondi.")); return _go("folders")
        if act == "test":
            A.telegram(A.notify_chat(A.cfg()), "✅ iCloud Control: messaggio di prova"); flash(A._("Messaggio di prova inviato")); return _go("telegram")
    if step == "folders":
        d = {}
        for k in A.DEST_KEYS:
            v = re.sub(r"/+", "/", f.get(k, "").strip()).rstrip("/")
            if not v.startswith("/") or ".." in v.split("/"):
                flash(A._("Servono percorsi assoluti, per esempio /mnt/user/documents")); return _go("folders")
            if not A.reachable(v):
                flash(A._("{a0} non è in una cartella che iCloud Control vede ({a1}): scegli una cartella lì sotto o aggiungi il percorso ai mount del suo template", a0=v, a1=", ".join(h for h, _l in A.data_mounts()) or "—")); return _go("folders")
            loc = A.host_to_local(v)
            if not os.path.isdir(loc):
                if f.get("create") != "on":
                    flash(A._("{a0} non esiste: spunta «Crea le cartelle che mancano» o creala prima", a0=v)); return _go("folders")
                A.mkdirs_owned(loc)
            d[k] = v
        c = A.cfg(); c["destinations"] = d; A.save(c); A._ship_root(); flash(A._("Cartelle salvate")); return _go("person")
    if step == "person":
        label = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", f.get("label", "")).strip(" .")
        base = re.sub(r"[^a-z0-9]", "", label.lower().translate(str.maketrans("àáâäèéêëìíîïòóôöùúûüçñ", "aaaaeeeeiiiioooouuuucn")))
        short = re.sub(r"[^A-Za-z0-9]", "", f.get("short", "")) or base
        name = re.sub(r"[^a-z0-9-]", "", (f.get("name", "") or base).lower())
        if not label or not short or not name:
            flash(A._("Scrivi il nome della persona")); return _go("person")
        if f.get("profile") == "on":
            if len(f.get("profile_pw", "")) < 8:
                flash(A._("La password del profilo deve avere almeno 8 caratteri")); return _go("person")
            if A.accounts.get(short.lower()):
                flash(A._("Esiste già un profilo {a0}", a0=short.lower())); return _go("person")
        ok, msg = A.create_drive(A.cfg(), f, name, short)
        flash(msg)
        if not ok:
            return _go("person")
        if f.get("profile") == "on":
            A.accounts.add(short.lower(), role="user", pw=f["profile_pw"])
        save_state(person=name); return _go("apple")
    if step == "apple":
        n, u = _person()
        if not u:
            return _go("person")
        cont = u["container"]
        if act == "start":
            pw = f.get("password", "")
            if not pw:
                flash(A._("Scrivi la password dell'Apple ID")); return _go("apple")
            if not A.valid_apple(u.get("apple_id", "")):   # 3.45.0
                flash(A._("Apple ID non valido: correggilo nel passo «Persona»")); return _go("person")
            # La password va nel portachiavi del container (lo stesso che usa iclouddr) passando da stdin: mai sulla riga di comando,
            # mai nei file di iCloud Control. Poi parte lo stesso accesso della riautenticazione, che chiede solo il codice.
            py = f"import sys,keyring; keyring.set_password({KEYRING_SYSTEM!r}, sys.argv[1], sys.stdin.readline().rstrip(chr(10)))"
            r = subprocess.run(["docker", "exec", "-i", cont, "su-exec", "abc", "python3", "-c", py, u["apple_id"]], input=pw + "\n", capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                flash(A._("Non riesco a salvare la password nel container: {a0}", a0=(r.stderr or r.stdout)[-200:])); return _go("apple")
            A.dexec(cont, 'pkill -f "[i]cloud --username" 2>/dev/null; true')   # un tentativo precedente rimasto appeso
            A.d_start_auth(cont, u["apple_id"])
            flash(A._("Accesso avviato: Apple manda il codice a 6 cifre ai dispositivi dell'Apple ID")); return redirect(url_for("setup_step", step="apple", u=n))
        if act == "code":
            code = re.sub(r"\D", "", f.get("code", ""))
            if len(code) != 6:
                flash(A._("Codice non valido: servono 6 cifre")); return redirect(url_for("setup_step", step="apple", u=n))
            if not A.d_auth_running(cont):
                flash(A._("Nessun accesso in corso: scrivi di nuovo la password")); return redirect(url_for("setup_step", step="apple", u=n))
            A.d_send_code(cont, code)
            for _i in range(15):
                time.sleep(2); st, _l = _auth_log(cont)
                if st in ("ok", "error"):
                    break
            if st == "ok":
                A.sh(["docker", "restart", cont], 120)
                flash(A._("{a0}: accesso Apple riuscito, il container riparte e comincia a scaricare", a0=u.get("label", n)))
                return _go("accounts") if active() else redirect(url_for("setup_step", step="apple", u=n))
            flash(A._("Accesso non ancora confermato: controlla lo stato qui sotto")); return redirect(url_for("setup_step", step="apple", u=n))
    if step == "public":
        v = f.get("public_url", "").strip()
        if v and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/?", v):
            flash(A._("Serve un indirizzo https:// senza percorso, es. https://icloud.example.com/")); return _go("public")
        A._save_site(public_url=(v.rstrip("/") + "/") if v else ""); return _go("iphone")
    if step == "iphone":   # 3.33.0: app iPhone facoltativa (QR di collegamento, orologio di Apple); il resto sta nella scheda «iPhone»
        if act == "link":
            return redirect(url_for("setup_step", step="iphone", qr=1))
        return _go("done")
    if step == "done":
        if act == "finish":
            save_state(done=time.time(), step="done"); session.pop("setup_ok", None)
            flash(A._("Installazione completata. Le impostazioni restano in «Il mio profilo» → Amministrazione.")); return redirect(url_for("home"))
        if act == "another":
            save_state(person=""); return _go("person")
    return _go(step)


def init(app, g, code_file):
    """Registra pagine e controllo d'ingresso; g = globals() di app.py (funzioni condivise)."""
    global CODE_FILE
    _G.update(g if isinstance(g, dict) else vars(g)); CODE_FILE = code_file

    @app.context_processor
    def setup_ctx():   # durante la procedura il menu delle schede non serve (porterebbe comunque qui)
        try:
            return {"setup_active": active() and request.endpoint not in ("login", "login_2fa", "recover")}
        except Exception:
            return {"setup_active": False}

    @app.before_request
    def setup_gate():
        if request.endpoint in ALLOWED or request.endpoint is None or request.endpoint.startswith("setup"):
            return None
        if active() and (not A.accounts.any_password() or (A.me() and A.accounts.is_admin(A.me()))):
            return redirect(url_for("setup_step", step=state().get("step") or "welcome"))
        return None

    @app.route("/setup")
    def setup():
        if not active() and not (A.me() and A.accounts.is_admin(A.me())):
            return redirect(url_for("home"))
        return redirect(url_for("setup_step", step=state().get("step") or ("welcome" if active() else "done")))

    @app.route("/setup/<step>", methods=["GET", "POST"])
    def setup_step(step):
        if step not in KEYS:
            abort(404)
        if not active() and not (A.me() and A.accounts.is_admin(A.me())):
            return redirect(url_for("home"))   # dopo la fine restano le pagine, ma solo per gli amministratori
        if step != "welcome" and not _admin_ok():
            return redirect(url_for("setup_step", step="welcome") if not A.accounts.any_password() else url_for("login", next=request.path))
        if request.method == "POST":
            return _post(step)
        if step == "welcome" and A.accounts.any_password() and active():
            return redirect(url_for("setup_step", step="admin"))
        return render_template("setup.html", **_ctx(step), wizard=active())

    @app.route("/setup/apple/status")
    def setup_apple_status():
        if not _admin_ok():
            abort(403)
        n, u = _person()
        if not u:
            abort(404)
        st, lines = _auth_log(u["container"])
        return jsonify(state=st, lines=lines)

    @app.post("/setup/skip")
    def setup_skip_all():
        if not _admin_ok() or not A.accounts.any_password():
            abort(403)
        save_state(done=time.time()); flash(A._("Procedura guidata chiusa: le impostazioni restano in «Il mio profilo» → Amministrazione."))
        return redirect(url_for("home"))
