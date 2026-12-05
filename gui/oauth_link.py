"""Collegamento OAuth degli account Outlook e Gmail (3.46.0): la persona dà il consenso nel suo browser, iCloud Control riceve
il codice, lo cambia con i token e li scrive nell'account del container iclouddr (pim-accounts.json, 600), che da lì rinnova
da solo l'accesso (iclouddr ≥ 0.4.0, pim/oauth.py). Guida alla registrazione delle app: docs/oauth-registrazione.md.

- Permessi solo in lettura (SCOPES, uguali a quelli di iclouddr).
- Flusso «codice di autorizzazione» con PKCE (S256) e un `state` casuale, monouso, valido 10 minuti e legato al profilo che
  l'ha avviato: un ritorno che non viene da un collegamento avviato qui, o arriva su un altro profilo, si rifiuta.
- L'indirizzo di ritorno è sempre quello pubblico impostato dall'amministratore (https): Microsoft e Google non accettano altro.
- ID e segreti client in /app/state/oauth-clients.json (600); la GUI non li mostra mai dopo il salvataggio.
"""
import base64, hashlib, json, os, re, secrets, time, urllib.error, urllib.parse, urllib.request

FILE = os.path.join(os.environ.get("APP_DIR", "/app"), "state", "oauth-clients.json")
PROVIDERS = {
    "microsoft": {"name": "Microsoft", "auth": "https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize",
                  "token": "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
                  "scope": "offline_access User.Read Mail.Read Files.Read Notes.Read Calendars.Read Contacts.Read",
                  "me": "https://graph.microsoft.com/v1.0/me?$select=mail,userPrincipalName",
                  "revoke": None, "manage": "https://account.live.com/consent/Manage"},
    "google": {"name": "Google", "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
               "scope": "openid email https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/drive.readonly "
                        "https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/contacts.readonly",
               "me": "https://openidconnect.googleapis.com/v1/userinfo",
               "revoke": "https://oauth2.googleapis.com/revoke", "manage": "https://myaccount.google.com/connections"},
}
TYPE = {"outlook": "microsoft", "gmail": "google"}
# permessi che servono a ogni servizio dell'account (per dire quale manca se la persona ne ha tolto uno al consenso)
NEEDS = {"microsoft": {"mail": "mail.read", "drive": "files.read", "onenote": "notes.read", "calendar": "calendars.read", "contacts": "contacts.read"},
         "google": {"mail": "gmail.readonly", "drive": "drive.readonly", "calendar": "calendar.readonly", "contacts": "contacts.readonly"}}
TTL = 600
PENDING = {}   # state → richiesta in corso (in memoria: un riavvio annulla i collegamenti a metà, basta rifarli)


def conf():
    try:
        with open(FILE) as f:
            d = json.load(f)
    except (FileNotFoundError, ValueError):
        d = {}
    d.setdefault("public_url", "")
    for p in PROVIDERS:
        d.setdefault(p, {})
    return d


def save(d):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, FILE)


def view():
    """Per la pagina di amministrazione: mai i segreti, solo se ci sono."""
    d = conf(); base = d["public_url"].rstrip("/")
    out = {"public_url": d["public_url"]}
    for p in PROVIDERS:
        c = d[p]
        out[p] = {"client_id": c.get("client_id", ""), "has_secret": bool(c.get("client_secret")), "expires": c.get("secret_expires", ""),
                  "callback": f"{base}/oauth/{p}/callback" if base else "", "ready": ready(p)}
    return out


# 3.47.3: com'è fatto un ID client di ciascun fornitore. Il 5/12/2026 ID e segreto di Google erano finiti nei campi Microsoft.
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
GOOGLE_ID = ".apps.googleusercontent.com"
MSG = {
    "g_in_ms": "Questo è un ID client di Google: va nel blocco Google, non in quello Microsoft",
    "ms_id": "L'ID client di Microsoft è l'«ID applicazione (client)» della Panoramica dell'app: un codice come 00000000-0000-0000-0000-000000000000",
    "ms_in_g": "Questo è un ID client di Microsoft: va nel blocco Microsoft, non in quello Google",
    "g_id": "L'ID client di Google finisce con .apps.googleusercontent.com (Google Auth Platform › Client)",
    "g_sec_in_ms": "Questo è un segreto di Google (comincia con GOCSPX-): va nel blocco Google",
    "ms_secret_id": "Hai incollato il «Secret ID»: serve la colonna «Value» del segreto (Certificates & secrets)",
}


def check_client(p, cid, sec):
    """Messaggio d'errore (da tradurre) se ID o segreto non sono di questo fornitore, altrimenti "". Vuoti: niente da dire."""
    if p == "microsoft":
        if cid and cid.lower().endswith(GOOGLE_ID): return MSG["g_in_ms"]
        if cid and not GUID.fullmatch(cid): return MSG["ms_id"]
        if sec and sec.startswith("GOCSPX-"): return MSG["g_sec_in_ms"]
        if sec and GUID.fullmatch(sec): return MSG["ms_secret_id"]
    elif p == "google":
        if cid and GUID.fullmatch(cid): return MSG["ms_in_g"]
        if cid and not cid.lower().endswith(GOOGLE_ID): return MSG["g_id"]
    return ""


def fresh_status(a, stt):
    """(stato, ricollegato): errori di un giro finito prima dell'ultimo collegamento OAuth non contano più (3.47.3). iclouddr
    scrive error_when alla fine di ogni giro con errori; connected_at lo scrive il ritorno del consenso."""
    o = a.get("oauth") or {}
    if not (stt.get("errors") or stt.get("error")) or not o.get("connected_at") or not stt.get("error_when"):
        return stt, False
    if o["connected_at"] <= stt["error_when"]:
        return stt, False
    s = {k: v for k, v in stt.items() if k not in ("errors", "error", "error_when")}
    s["errors"] = {}
    return s, True


def ready(p):
    d = conf()
    return bool(d["public_url"].startswith("https://") and d[p].get("client_id") and d[p].get("client_secret"))


def public_host():
    return urllib.parse.urlsplit(conf()["public_url"]).netloc.lower()


def redirect_uri(p):
    return conf()["public_url"].rstrip("/") + f"/oauth/{p}/callback"


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def start(p, profile, person, aid, email=""):
    """Indirizzo del consenso presso il fornitore per l'account aid della persona; ricorda la richiesta per il ritorno."""
    now = time.time()
    for k in [k for k, v in PENDING.items() if v["exp"] < now]:
        PENDING.pop(k, None)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    PENDING[state] = {"provider": p, "profile": profile, "person": person, "aid": aid, "verifier": verifier, "exp": now + TTL}
    c = conf()[p]
    q = {"client_id": c["client_id"], "response_type": "code", "redirect_uri": redirect_uri(p), "scope": PROVIDERS[p]["scope"],
         "state": state, "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"}
    if p == "google":
        q.update(access_type="offline", prompt="consent")   # senza «consent» Google non ridà il refresh token
    else:
        q.update(response_mode="query", prompt="select_account")
    if email:
        q["login_hint"] = email
    return PROVIDERS[p]["auth"] + "?" + urllib.parse.urlencode(q)


def _post(url, data):   # sostituibili nelle prove
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "icloud-control"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "User-Agent": "icloud-control"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def finish(p, state, code, profile):
    """Ritorno dal fornitore. Torna (richiesta, token, email dell'account, permessi mancanti). ValueError se non valido."""
    req = PENDING.pop(state or "", None)
    if not req or req["provider"] != p or req["exp"] < time.time():
        raise ValueError("richiesta scaduta o non avviata da iCloud Control: ricomincia da «Collega»")
    if req["profile"] != profile:
        raise ValueError("il collegamento è stato avviato da un altro profilo")
    c = conf()[p]
    st, tok = _post(PROVIDERS[p]["token"], {"client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "code": code,
                                            "redirect_uri": redirect_uri(p), "grant_type": "authorization_code", "code_verifier": req["verifier"]})
    if st != 200 or not tok.get("access_token"):
        raise ValueError(f"{PROVIDERS[p]['name']} ha rifiutato il codice ({tok.get('error', st)})")
    if not tok.get("refresh_token"):
        raise ValueError(f"{PROVIDERS[p]['name']} non ha dato l'accesso permanente (refresh token): riprova «Collega»")
    me = _get(PROVIDERS[p]["me"], tok["access_token"])
    email = (me.get("mail") or me.get("userPrincipalName") or me.get("email") or "").strip()
    granted = {s.rsplit("/", 1)[-1].lower() for s in (tok.get("scope") or PROVIDERS[p]["scope"]).split()}
    missing = {svc: s for svc, s in NEEDS[p].items() if s not in granted}
    return req, tok, email, missing


def revoke(p, refresh_token):
    """Google: revoca presso Google. Microsoft non ha una revoca via API per gli account personali: si toglie dalla pagina
    del consenso (PROVIDERS["microsoft"]["manage"]). Torna True se la revoca è stata fatta qui."""
    if not PROVIDERS[p]["revoke"] or not refresh_token:
        return False
    st, _d = _post(PROVIDERS[p]["revoke"], {"token": refresh_token})
    return st == 200


def secret_days_left(d=None):
    """Giorni alla scadenza del segreto Microsoft (data scritta dall'amministratore), None se non indicata."""
    exp = (d or conf())["microsoft"].get("secret_expires", "")
    try:
        t = time.mktime(time.strptime(exp, "%Y-%m-%d"))
    except ValueError:
        return None
    return int((t - time.time()) // 86400)
