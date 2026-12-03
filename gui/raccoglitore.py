"""Collegamento con il Raccoglitore di famiglia (3.37.0).

Due cose, con una sola chiave condivisa (/app/state/raccoglitore.key, 600, oppure la variabile RACCOGLITORE_KEY):

- **Passaggio con la stessa identità** (`/sso?t=…`): il Raccoglitore firma un gettone monouso {u, exp, n, to} con HMAC-SHA256;
  qui si controllano firma, scadenza (al massimo 2 minuti), che il gettone non sia già stato usato e che il profilo esista, poi
  si entra come quel profilo senza password. Il Raccoglitore lo firma solo per una sessione già verificata con il secondo
  fattore, e i nomi dei profili sono gli stessi dei suoi account.
- **API per il Raccoglitore** (`/api/ext/v1/*`, oggi il meteo di WeatherKit): ogni richiesta porta l'intestazione
  `X-Raccoglitore-Firma: <secondi>.<hmac di "secondi|METODO|percorso|query">`, valida per 2 minuti.

Senza chiave non funziona niente dei due: le pagine rispondono 404."""
import base64, hashlib, hmac, json, os, sqlite3, time

APP_DIR = os.environ.get("APP_DIR", "/app")
KEY_FILE = os.path.join(APP_DIR, "state", "raccoglitore.key")
NONCE_DB = os.path.join(APP_DIR, "state", "raccoglitore-nonces.db")
MAX_AGE = 120


def key():
    k = os.environ.get("RACCOGLITORE_KEY", "").strip()
    if not k:
        try:
            k = open(KEY_FILE).read().strip()
        except OSError:
            return b""
    return k.encode() if len(k) >= 32 else b""


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(k, data):
    return base64.urlsafe_b64encode(hmac.new(k, data, hashlib.sha256).digest()).rstrip(b"=").decode()


def make_token(k, user, to="/", now=None, nonce=None):
    """Lo stesso calcolo del Raccoglitore (crm/icloudcontrol.py): serve alle prove."""
    now = int(now or time.time())
    body = base64.urlsafe_b64encode(json.dumps({"u": user, "exp": now + 60, "n": nonce or os.urandom(12).hex(), "to": to},
                                               separators=(",", ":")).encode()).rstrip(b"=").decode()
    return body + "." + _sig(k, body.encode())


def _seen(nonce, exp, db=None):
    """True se il gettone è già stato usato; altrimenti lo segna (un file SQLite: vale fra i processi di gunicorn)."""
    con = sqlite3.connect(db or NONCE_DB, timeout=5)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS n (nonce TEXT PRIMARY KEY, exp INTEGER)")
        con.execute("DELETE FROM n WHERE exp < ?", (int(time.time()) - MAX_AGE,))
        try:
            con.execute("INSERT INTO n VALUES (?, ?)", (nonce, int(exp)))
            con.commit()
            return False
        except sqlite3.IntegrityError:
            return True
    finally:
        con.close()
        try:
            os.chmod(db or NONCE_DB, 0o600)
        except OSError:
            pass


def check_token(token, k=None, now=None, nonce_db=None):
    """Il profilo e la pagina di destinazione, o un'eccezione ValueError con il motivo (per il log, non per la pagina)."""
    k = key() if k is None else k
    if not k:
        raise ValueError("chiave mancante")
    try:
        body, sig = (token or "").split(".", 1)
    except ValueError:
        raise ValueError("gettone malformato")
    if not hmac.compare_digest(sig, _sig(k, body.encode())):
        raise ValueError("firma errata")
    try:
        p = json.loads(_b64d(body))
        user, exp, nonce, to = str(p["u"]), int(p["exp"]), str(p["n"]), str(p.get("to") or "/")
    except (ValueError, KeyError, TypeError):
        raise ValueError("contenuto illeggibile")
    now = now or time.time()
    if exp < now or exp > now + MAX_AGE:
        raise ValueError("scaduto")
    if len(nonce) < 16 or _seen(nonce, exp, nonce_db):
        raise ValueError("già usato")
    return user, to


def sign_request(k, method, path, query="", now=None):
    ts = str(int(now or time.time()))
    return ts + "." + _sig(k, f"{ts}|{method.upper()}|{path}|{query}".encode())


def check_request(header, method, path, query="", k=None, now=None):
    k = key() if k is None else k
    if not k or not header or "." not in header:
        return False
    ts, sig = header.split(".", 1)
    if not ts.isdigit() or abs((now or time.time()) - int(ts)) > MAX_AGE:
        return False
    return hmac.compare_digest(sig, _sig(k, f"{ts}|{method.upper()}|{path}|{query}".encode()))
