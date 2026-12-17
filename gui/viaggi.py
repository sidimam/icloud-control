"""Viaggi (3.60.0): il WAF di Cloudflare si apre da solo ai paesi di un viaggio e si richiude alla fine.

Casa ammette solo il paese di casa (HOME, «IT») con regole custom del WAF come `(ip.src.country ne "IT" or …) → Block`.
Per un viaggio si scrivono qui le date e i paesi; ogni LOOP_EVERY secondi lo scheduler calcola i paesi ammessi in quel
momento (casa + i paesi dei viaggi in corso, con MARGIN giorni prima e dopo) e riscrive SOLO la parte sul paese di ogni
regola del ruleset `http_request_firewall_custom` che esclude i paesi diversi da casa:

    ip.src.country ne "IT"   →   not ip.src.country in {"IT" "CN" "MY"}   →   (fine del viaggio) ip.src.country ne "IT"

Il resto dell'espressione, l'azione, la descrizione e l'ordine delle regole restano com'erano. È idempotente: se
l'espressione è già quella giusta non scrive niente. Prima della prima modifica di una regola salva il testo originale
della parte sul paese (state/viaggi.json, «backup»): alla fine del viaggio torna esattamente quello. Il paese di casa non
si toglie mai.

Token Cloudflare: uno suo, con i soli permessi Zona › WAF › Modifica sulla sola zona di casa. Si incolla nella GUI
(Amministrazione › Viaggi, file /app/cloudflare/waf.token, 600) o si passa con la variabile CLOUDFLARE_WAF_TOKEN. Mai nei
log, in pagina o nell'API dell'app.
"""
import datetime, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request, uuid

APP_DIR = os.environ.get("APP_DIR", "/app")
STATE = os.path.join(APP_DIR, "state", "viaggi.json")
TOKEN_DIR = os.path.join(APP_DIR, "cloudflare")
TOKEN_FILE = os.path.join(TOKEN_DIR, "waf.token")
API = os.environ.get("CLOUDFLARE_API", "https://api.cloudflare.com/client/v4")
PHASE = "http_request_firewall_custom"
HOME = (os.environ.get("VIAGGI_HOME") or "IT").strip().upper()
MARGIN = int(os.environ.get("VIAGGI_MARGIN", "1"))        # giorni di margine prima e dopo il viaggio
LOOP_EVERY = int(os.environ.get("VIAGGI_EVERY", "600"))
MAX_DAYS = 180
ERR_REPEAT = 6 * 3600                                     # lo stesso errore si riannuncia al massimo ogni 6 ore
KEEP_PAST = 30                                            # viaggi finiti tenuti in elenco per 30 giorni

FIELD = r"(?:ip\.src\.country|ip\.geoip\.country)"
TERM = re.compile(rf'(?P<f1>{FIELD})\s*(?:ne|!=)\s*"(?P<one>[A-Z0-9]{{2}})"'
                  rf'|not\s+(?P<f2>{FIELD})\s+in\s+\{{(?P<set>[^}}]*)\}}')
NOT_COUNTRIES = {"T1", "XX", "EU"}   # Tor, sconosciuto, Unione europea: non sono paesi da aprire

# Nomi dei paesi più probabili (solo per mostrarli; qualunque codice ISO di 2 lettere è ammesso)
NAMES = {
    "IT": "Italia", "SM": "San Marino", "VA": "Città del Vaticano", "FR": "Francia", "DE": "Germania", "ES": "Spagna",
    "PT": "Portogallo", "GB": "Regno Unito", "IE": "Irlanda", "NL": "Paesi Bassi", "BE": "Belgio", "LU": "Lussemburgo",
    "CH": "Svizzera", "AT": "Austria", "SI": "Slovenia", "HR": "Croazia", "GR": "Grecia", "MT": "Malta", "CY": "Cipro",
    "SE": "Svezia", "NO": "Norvegia", "DK": "Danimarca", "FI": "Finlandia", "IS": "Islanda", "PL": "Polonia",
    "CZ": "Cechia", "SK": "Slovacchia", "HU": "Ungheria", "RO": "Romania", "BG": "Bulgaria", "AL": "Albania",
    "ME": "Montenegro", "RS": "Serbia", "BA": "Bosnia ed Erzegovina", "MK": "Macedonia del Nord", "EE": "Estonia",
    "LV": "Lettonia", "LT": "Lituania", "TR": "Turchia", "EG": "Egitto", "MA": "Marocco", "TN": "Tunisia",
    "AE": "Emirati Arabi Uniti", "QA": "Qatar", "SA": "Arabia Saudita", "OM": "Oman", "JO": "Giordania", "IL": "Israele",
    "IN": "India", "LK": "Sri Lanka", "MV": "Maldive", "TH": "Thailandia", "VN": "Vietnam", "KH": "Cambogia",
    "LA": "Laos", "MY": "Malesia", "SG": "Singapore", "ID": "Indonesia", "PH": "Filippine", "CN": "Cina",
    "HK": "Hong Kong", "MO": "Macao", "TW": "Taiwan", "JP": "Giappone", "KR": "Corea del Sud", "AU": "Australia",
    "NZ": "Nuova Zelanda", "US": "Stati Uniti", "CA": "Canada", "MX": "Messico", "CU": "Cuba", "DO": "Repubblica Dominicana",
    "BR": "Brasile", "AR": "Argentina", "CL": "Cile", "PE": "Perù", "CO": "Colombia", "ZA": "Sudafrica", "KE": "Kenya",
    "TZ": "Tanzania", "MU": "Mauritius", "SC": "Seychelles", "CV": "Capo Verde",
}

_lock = threading.RLock()
_kick = threading.Event()


# ---------------------------------------------------------------------------------------------------- stato su file
def load():
    try:
        d = json.load(open(STATE))
    except (OSError, ValueError):
        d = {}
    d.setdefault("trips", []); d.setdefault("backup", {}); d.setdefault("last", {}); d.setdefault("applied", [HOME])
    d.setdefault("zone", ""); d.setdefault("zone_id", "")
    return d


def save(d):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o600); os.replace(tmp, STATE)


def name(cc):
    return NAMES.get(cc, cc)


def flag(cc):
    """Bandiera emoji dal codice ISO (🇲🇾 per MY); niente per i codici che non sono paesi."""
    cc = (cc or "").upper()
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in cc) if re.fullmatch(r"[A-Z]{2}", cc) and cc not in NOT_COUNTRIES else ""


def label(ccs):
    return ", ".join(ccs)


def flags(ccs):
    """«🇨🇳 CN, 🇲🇾 MY» per i messaggi."""
    return ", ".join(f"{flag(c)} {c}".strip() for c in ccs)


# ---------------------------------------------------------------------------------------------------- viaggi
def _date(s):
    return datetime.date.fromisoformat(str(s).strip()[:10])


def parse_countries(raw):
    """«MY, cn sg» → ["CN", "MY", "SG"]. Il paese di casa non serve (c'è sempre); Tor e simili non si aprono."""
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[\s,;]+", str(raw or ""))
    out = set()
    for c in items:
        c = str(c).strip().upper()
        if not c:
            continue
        if not re.fullmatch(r"[A-Z]{2}", c) or c in NOT_COUNTRIES:
            raise ValueError(f"«{c}» non è un codice di paese di 2 lettere (es. MY, CN, SG)")
        if c != HOME:
            out.add(c)
    return sorted(out)


def add_trip(start, end, countries, note=""):
    try:
        a, b = _date(start), _date(end)
    except ValueError:
        raise ValueError("Date non valide: servono la data di partenza e quella di ritorno")
    if b < a:
        raise ValueError("La data di ritorno viene prima di quella di partenza")
    if (b - a).days > MAX_DAYS:
        raise ValueError(f"Un viaggio può durare al massimo {MAX_DAYS} giorni")
    if b < datetime.date.today():
        raise ValueError("Il viaggio è già finito")
    ccs = parse_countries(countries)
    if not ccs:
        raise ValueError(f"Scrivi almeno un paese oltre a {HOME} (codici ISO di 2 lettere, es. MY, CN)")
    t = {"id": uuid.uuid4().hex[:10], "start": a.isoformat(), "end": b.isoformat(), "countries": ccs,
         "note": re.sub(r"\s+", " ", str(note or "")).strip()[:80], "created": int(time.time())}
    with _lock:
        d = load(); d["trips"].append(t); save(d)
    kick()
    return t


def remove_trip(tid):
    with _lock:
        d = load(); n = len(d["trips"])
        d["trips"] = [t for t in d["trips"] if t["id"] != tid]
        if len(d["trips"]) == n:
            return False
        save(d)
    kick()
    return True


def window(t):
    """Giorni in cui il viaggio apre i suoi paesi: dal giorno prima della partenza al giorno dopo il ritorno (MARGIN)."""
    return _date(t["start"]) - datetime.timedelta(days=MARGIN), _date(t["end"]) + datetime.timedelta(days=MARGIN)


def trip_state(t, today=None):
    today = today or datetime.date.today()
    a, b = window(t)
    return "active" if a <= today <= b else ("future" if today < a else "past")


def allowed(trips, today=None):
    """Paesi ammessi oggi (oltre a casa) e fino a quando restano aperti."""
    today = today or datetime.date.today()
    extra, until = set(), None
    for t in trips:
        if trip_state(t, today) == "active":
            extra |= set(t["countries"]) - {HOME}
            b = window(t)[1]
            until = max(until, b) if until else b
    return sorted(extra), until


def trips_view(today=None):
    d = load(); today = today or datetime.date.today()
    out = []
    for t in sorted(d["trips"], key=lambda x: x["start"]):
        a, b = window(t)
        out.append({**t, "state": trip_state(t, today), "open_from": a.isoformat(), "open_until": b.isoformat(),
                    "names": [name(c) for c in t["countries"]]})
    return out


# ---------------------------------------------------------------------------------------------------- espressioni
def _countries(m):
    return {m.group("one")} if m.group("one") else set(re.findall(r'"([A-Z0-9]{2})"', m.group("set") or ""))


def home_terms(expr):
    """Parti dell'espressione che escludono i paesi diversi da casa (contengono HOME)."""
    return [m for m in TERM.finditer(expr or "") if HOME in _countries(m)]


def _order(ccs):
    return [HOME] + sorted(c for c in ccs if c != HOME)


def term_text(field, ccs):
    ccs = _order(ccs)
    return f'{field} ne "{ccs[0]}"' if len(ccs) == 1 else f'not {field} in {{{" ".join(chr(34) + c + chr(34) for c in ccs)}}}'


def rebuild(expr, original_terms, extra):
    """Espressione con la parte sul paese aggiornata: base (dal testo originale) + paesi del viaggio. Se non c'è niente da
    aggiungere rimette il testo originale, identico."""
    ms = home_terms(expr)
    out = expr
    for i in range(len(ms) - 1, -1, -1):
        m = ms[i]
        field = m.group("f1") or m.group("f2")
        orig = original_terms[i] if i < len(original_terms) else None
        om = TERM.fullmatch(orig) if orig else None
        base = _countries(om) if om else {HOME}
        want = base | set(extra) | {HOME}
        text = orig if (want == base and orig) else term_text(field, want)
        out = out[:m.start()] + text + out[m.end():]
    return out


def countries_of(expr):
    ms = home_terms(expr)
    s = set()
    for m in ms:
        s |= _countries(m)
    return _order(s) if s else []


# ---------------------------------------------------------------------------------------------------- Cloudflare
def token():
    t = os.environ.get("CLOUDFLARE_WAF_TOKEN", "").strip()
    if t:
        return t
    try:
        return open(TOKEN_FILE).read().strip()
    except OSError:
        return ""


def token_source():
    return "env" if os.environ.get("CLOUDFLARE_WAF_TOKEN", "").strip() else ("file" if os.path.exists(TOKEN_FILE) else "")


class CFError(RuntimeError):
    pass


def _call(method, path, tok, body=None, timeout=30):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                          "User-Agent": "iCloudControl-Viaggi"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            d = json.load(e)
        except Exception:
            raise CFError(f"Cloudflare risponde HTTP {e.code}")
        msg = "; ".join(f"{x.get('code')}: {x.get('message')}" for x in d.get("errors") or []) or f"HTTP {e.code}"
        raise CFError(f"Cloudflare: {msg}"[:300])
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CFError(f"Cloudflare non raggiungibile ({type(e).__name__})")
    if not d.get("success", False):
        msg = "; ".join(f"{x.get('code')}: {x.get('message')}" for x in d.get("errors") or []) or "risposta non riuscita"
        raise CFError(f"Cloudflare: {msg}"[:300])
    return d


def zone(tok, d):
    """Zona da gestire. Con l'ID della zona scritto nelle impostazioni (zone_id_manual) basta il permesso WAF; altrimenti
    la zona si cerca fra quelle che il token vede (serve che il token possa elencarle) e deve essere una sola."""
    if d.get("zone_id_manual"):
        return d["zone_id_manual"], d.get("zone_name") or d["zone_id_manual"]
    hint = (" Scrivi l'ID della zona nel campo «ID zona» (dash.cloudflare.com › la zona › Panoramica, in basso a destra) "
            "oppure aggiungi al token il permesso Zona › Zona › Lettura.")
    try:
        zs = _call("GET", "/zones?per_page=50", tok).get("result") or []
    except CFError as e:
        raise CFError(f"Il token non può elencare le zone ({e}).{hint}")
    if d.get("zone"):
        zs = [z for z in zs if z.get("name") == d["zone"]]
    if not zs:
        raise CFError("Il token non vede nessuna zona." + hint)
    if len(zs) > 1:
        raise CFError("Il token vede più zone: dagli accesso solo alla zona di casa (" + ", ".join(z["name"] for z in zs[:5]) + ")")
    return zs[0]["id"], zs[0]["name"]


def entrypoint(tok, zid):
    return _call("GET", f"/zones/{zid}/rulesets/phases/{PHASE}/entrypoint", tok)["result"]


RULE_KEYS = ("action", "action_parameters", "description", "enabled", "expression", "logging", "ref",
             "ratelimit", "exposed_credential_check")


def patch_rule(tok, zid, rsid, rule, expression):
    body = {k: rule[k] for k in RULE_KEYS if k in rule}
    body["expression"] = expression
    res = _call("PATCH", f"/zones/{zid}/rulesets/{rsid}/rules/{rule['id']}", tok, body)["result"]
    got = next((r for r in res.get("rules") or [] if r.get("id") == rule["id"]), None)
    return got.get("expression") if got else expression


def check_token(tok, zone_id=None):
    """Prova del token prima di salvarlo: deve vedere una sola zona, leggere le regole custom del WAF e poterle modificare.
    La modifica si prova riscrivendo una regola gestita IDENTICA (stessa espressione, stessa azione): non cambia niente."""
    d = load()
    if zone_id is not None:
        d["zone_id_manual"] = zone_id
    zid, zname = zone(tok, d)
    rs = entrypoint(tok, zid)
    managed = [r for r in rs.get("rules") or [] if home_terms(r.get("expression", ""))]
    write = False
    if managed:
        patch_rule(tok, zid, rs["id"], managed[0], managed[0]["expression"])
        write = True
    return zname, len(managed), write


def _record_check(**kw):
    with _lock:
        d = load(); d["token_check"] = {"ts": int(time.time()), **kw}; save(d)


def save_token(tok, zone_id=None, log=print):
    """Salva il token dopo la prova. `zone_id`: ID della zona (32 caratteri esadecimali) per i token che non possono elencare
    le zone; vuoto = cercarla; None = lasciare quello già salvato. Un errore resta visibile accanto al campo e nel log."""
    tok = (tok or "").strip()
    if zone_id is not None:
        zone_id = zone_id.strip().lower()
        if zone_id and not re.fullmatch(r"[0-9a-f]{32}", zone_id):
            _record_check(ok=False, error="ID zona non valido: sono 32 caratteri fra 0-9 e a-f")
            raise ValueError("ID zona non valido: sono 32 caratteri fra 0-9 e a-f (dash.cloudflare.com › la zona › Panoramica)")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{30,200}", tok):
        why = (f"il valore incollato ha {len(tok)} caratteri" + (" e contiene spazi o simboli" if re.search(r"[^A-Za-z0-9_\-]", tok) else ""))
        _record_check(ok=False, error=f"Token non salvato: {why}")
        log(f"viaggi: token non salvato ({why})")
        raise ValueError(f"Token non salvato: {why}. Copia il token intero da dash.cloudflare.com (si vede una volta sola, appena creato)")
    try:
        zname, n, write = check_token(tok, zone_id)
    except CFError as e:
        _record_check(ok=False, error=f"Token non salvato: {e}")
        log(f"viaggi: token non salvato ({e})")
        raise ValueError(f"Token non salvato: {e}")
    os.makedirs(TOKEN_DIR, mode=0o700, exist_ok=True)
    with open(TOKEN_FILE + ".tmp", "w") as f:
        f.write(tok)
    os.chmod(TOKEN_FILE + ".tmp", 0o600); os.replace(TOKEN_FILE + ".tmp", TOKEN_FILE)
    with _lock:
        d = load()
        if zone_id is not None:
            d["zone_id_manual"] = zone_id
        d["zone_name"] = zname
        d["token_check"] = {"ts": int(time.time()), "ok": True, "zone": zname, "rules": n, "write": write}
        save(d)
    log(f"viaggi: token di Cloudflare salvato (zona {zname}, {n} regole, modifica {'verificata' if write else 'non provata'})")
    kick()
    return zname, n


def remove_token():
    try:
        os.remove(TOKEN_FILE)
    except OSError:
        pass
    with _lock:
        d = load(); d.pop("token_check", None); save(d)


def verify_token():
    """«Verifica» delle Impostazioni generali: rifà la prova del token salvato e ne registra l'esito."""
    tok = token()
    if not tok:
        raise ValueError("Nessun token di Cloudflare salvato")
    try:
        zname, n, write = check_token(tok)
    except CFError as e:
        _record_check(ok=False, error=str(e)); raise ValueError(str(e))
    _record_check(ok=True, zone=zname, rules=n, write=write)
    return zname, n, write


# ---------------------------------------------------------------------------------------------------- allineamento
def sync(notify=None, log=print, today=None):
    """Un giro: legge le regole da Cloudflare e mette la parte sul paese al valore giusto per oggi."""
    notify = notify or (lambda m: None)
    with _lock:
        d = load(); now = int(time.time()); today = today or datetime.date.today()
        # viaggi finiti da più di KEEP_PAST giorni: via dall'elenco
        d["trips"] = [t for t in d["trips"] if window(t)[1] >= today - datetime.timedelta(days=KEEP_PAST)]
        extra, until = ([], None) if d.get("paused") else allowed(d["trips"], today)
        want = _order(set(extra) | {HOME})
        tok = token()
        if not tok:
            d["last"] = {"ts": now, "ok": False, "error": "Manca il token di Cloudflare", "want": want, "notoken": True}
            if extra and d.get("err_sent", {}).get("text") != "notoken":
                notify(f"⚠️ Viaggi: manca il token di Cloudflare, quindi {flags(extra)} NON sono aperti. "
                       "Incollalo in Amministrazione › Viaggi.")
                d["err_sent"] = {"text": "notoken", "ts": now}
            save(d); return d["last"]
        try:
            zid, zname = zone(tok, d)
            d["zone_id"], d["zone_name"] = zid, zname
            rs = entrypoint(tok, zid)
            rows, changed, other = [], [], []
            for r in rs.get("rules") or []:
                expr = r.get("expression", "")
                ms = home_terms(expr)
                if not ms:
                    if "country" in expr:
                        other.append(r.get("description") or r["id"])
                    continue
                b = d["backup"].get(r["id"])
                if not b:
                    b = d["backup"][r["id"]] = {"terms": [m.group(0) for m in ms], "expression": expr,
                                                "description": r.get("description", ""), "saved": now}
                    save(d)   # copia degli originali PRIMA di qualunque modifica
                new = rebuild(expr, b["terms"], extra)
                if new != expr:
                    log(f"viaggi: regola «{r.get('description') or r['id']}»: paesi {label(countries_of(expr))} → {label(countries_of(new))}")
                    expr = patch_rule(tok, zid, rs["id"], r, new)
                    changed.append(r.get("description") or r["id"])
                rows.append({"id": r["id"], "description": r.get("description") or r["id"], "countries": countries_of(expr),
                             "enabled": r.get("enabled", True), "action": r.get("action", "")})
            # Paesi davvero ammessi = quelli che TUTTE le regole lasciano passare
            now_cc = None
            for x in rows:
                if x["enabled"]:
                    now_cc = set(x["countries"]) if now_cc is None else now_cc & set(x["countries"])
            now_cc = _order(now_cc) if now_cc else ([HOME] if rows else [])
            d["last"] = {"ts": now, "ok": True, "want": want, "countries": now_cc, "rules": rows, "changed": changed,
                         "other": other, "zone": zname, "until": until.isoformat() if until else ""}
            if not rows:
                d["last"].update(ok=False, error=f"Nessuna regola custom del WAF esclude i paesi diversi da {HOME}")
            if rows and want != d.get("applied"):
                if extra:
                    notes = [t["note"] for t in d["trips"] if trip_state(t, today) == "active" and t.get("note")]
                    notify(f"🌍 {('Viaggio «' + '», «'.join(notes) + '»: ') if notes else 'Viaggio: '}regole WAF di Cloudflare attivate, "
                           f"ammessi anche {flags(extra)} fino al {until.day}/{until.month} "
                           f"(regole: {', '.join(x['description'] for x in rows)})")
                else:
                    notify(f"🏠 Regole WAF di Cloudflare richiuse: di nuovo solo {flag(HOME)} {name(HOME)}")
                d["applied"] = want
            d.pop("err_sent", None)
            if not (d.get("token_check") or {}).get("ok"):
                d["token_check"] = {"ts": now, "ok": True, "zone": zname, "rules": len(rows), "write": bool(changed)}
        except CFError as e:
            err = str(e)
            d["token_check"] = {"ts": now, "ok": False, "error": err}
            d["last"] = {**{k: v for k, v in d.get("last", {}).items() if k in ("countries", "rules", "zone", "until")},
                         "ts": now, "ok": False, "error": err, "want": want}
            last = d.get("err_sent") or {}
            if last.get("text") != err or now - last.get("ts", 0) > ERR_REPEAT:
                notify(f"⚠️ Viaggi: allineamento di Cloudflare non riuscito ({err}). Paesi da ammettere: {flags(want)}")
                d["err_sent"] = {"text": err, "ts": now}
            log(f"viaggi: {err}")
        save(d)
        return d["last"]


def set_paused(on):
    """«Richiudi subito»: le regole tornano a solo casa anche con un viaggio in corso, finché non si riapre. I viaggi restano."""
    with _lock:
        d = load(); d["paused"] = bool(on); d["paused_ts"] = int(time.time()) if on else None; save(d)
    kick()


def kick():
    _kick.set()


def loop(notify, log=print):
    time.sleep(30)
    while True:
        _kick.clear()
        try:
            sync(notify, log)
        except Exception as e:
            log(f"viaggi: giro fallito ({type(e).__name__}: {str(e)[:200]})")
        _kick.wait(LOOP_EVERY)


# ---------------------------------------------------------------------------------------------------- vista
def view():
    """Riepilogo per la GUI e per l'app (mai il token)."""
    d = load(); last = d.get("last") or {}
    trips = trips_view()
    active, _u = allowed(d["trips"])
    extra, until = ([], None) if d.get("paused") else (active, _u)
    src = token_source()
    if last.get("ok"):
        lv = "ok"
        fmt, args = (("Aperto anche a {a0} fino al {a1}", {"a0": label(extra), "a1": f"{until.day}/{until.month}"}) if extra
                     else ("Richiuso manualmente: solo {a0}", {"a0": name(HOME)}) if d.get("paused")
                     else ("Solo {a0}", {"a0": name(HOME)}))
        if last.get("countries") and last.get("want") and last["countries"] != last["want"]:
            lv, fmt, args = "warn", "Cloudflare ammette {a0}, servirebbe {a1}", {"a0": label(last["countries"]), "a1": label(last["want"])}
    elif not src:
        lv = "warn" if extra or any(t["state"] == "future" for t in trips) else "off"
        fmt, args = "Manca il token di Cloudflare", {}
    elif last.get("error"):
        lv, fmt, args = "bad", "{a0}", {"a0": last["error"]}
    else:
        lv, fmt, args = "wait", "Primo allineamento in corso", {}
    txt = fmt.format(**args)
    return {"home": HOME, "home_name": name(HOME), "margin": MARGIN, "trips": trips, "extra": extra,
            "until": until.isoformat() if until else "", "token": bool(src), "token_source": src,
            "zone": last.get("zone") or d.get("zone_name", ""), "countries": last.get("countries") or [],
            "rules": last.get("rules") or [], "other": last.get("other") or [], "last_ts": last.get("ts"),
            "ok": bool(last.get("ok")), "error": last.get("error", ""), "level": lv, "text": txt, "text_fmt": fmt, "text_args": args,
            "names": NAMES, "check": d.get("token_check") or {}, "zone_id": d.get("zone_id_manual", ""),
            "paused": bool(d.get("paused")), "paused_ts": d.get("paused_ts"), "trip_countries": active}
