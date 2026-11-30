"""Push APNs per Wallet Orders: avvisa il dispositivo che l'ordine è cambiato; il contenuto lo scarica Wallet da /v1/orders.

Documentazione Apple: topic = Order Type ID, payload vuoto. Due modi di autenticarsi, entrambi citati da Apple:
- «cert»: il certificato Order Type ID con la sua chiave (TLS client) — tech talk «Implement Apple Pay and order management»;
- «token»: chiave APNs .p8 del team (JWT ES256) — demo applepaydemo.apple.com/order-tracking.
Quale funzioni davvero con Wallet va provato sul dispositivo (passo 6 del PoC). HTTP/2 tramite curl (la libreria standard
non lo ha); intestazioni e chiavi passano a curl dallo stdin (-K -), non sulla riga di comando.
"""
import base64, json, os, subprocess, time

HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
CURL = os.environ.get("CURL", "curl")
OPENSSL = os.environ.get("OPENSSL", "openssl")


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def _der2raw(der):
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    out = b""
    for _ in range(2):
        assert der[i] == 2
        n = der[i + 1]; v = der[i + 2:i + 2 + n]; i += 2 + n
        out += v.lstrip(b"\x00").rjust(32, b"\x00")
    return out


def jwt_token(p8_path, key_id, team_id, now=None):
    h = _b64(json.dumps({"alg": "ES256", "kid": key_id}).encode())
    p = _b64(json.dumps({"iss": team_id, "iat": int(now or time.time())}).encode())
    si = h + b"." + p
    sig = subprocess.run([OPENSSL, "dgst", "-sha256", "-sign", p8_path], input=si, capture_output=True, check=True).stdout
    return (si + b"." + _b64(_der2raw(sig))).decode()


def curl_config(cfg, push_token):
    """Testo del file di configurazione di curl per una notifica (usato anche dalle prove a secco)."""
    url = f"{HOSTS[cfg.get('environment', 'production')]}/3/device/{push_token}"
    lines = [f'url = "{url}"', "http2", "silent", 'request = "POST"', 'write-out = "\\n%{http_code}"',
             f'header = "apns-topic: {cfg["orderTypeIdentifier"]}"', 'header = "apns-priority: 10"',
             'data = "' + cfg.get("payload", "{}").replace("\\", "\\\\").replace('"', '\\"') + '"']
    if cfg.get("push_type"):
        lines.append(f'header = "apns-push-type: {cfg["push_type"]}"')
    if cfg.get("auth", "cert") == "token":
        tok = jwt_token(cfg["p8"], cfg["key_id"], cfg["team_id"])
        lines.append(f'header = "authorization: bearer {tok}"')
    else:
        lines += [f'cert = "{cfg["cert"]}"', f'key = "{cfg["key"]}"']
    return "\n".join(lines) + "\n"


def send(cfg, push_token, timeout=30):
    """Ritorna (codice HTTP, motivo). 200 = consegnata ad APNs (non vuol dire che Wallet abbia aggiornato)."""
    r = subprocess.run([CURL, "-K", "-"], input=curl_config(cfg, push_token).encode(), capture_output=True, timeout=timeout)
    out = r.stdout.decode("utf-8", "replace").rsplit("\n", 1)
    code = int(out[-1]) if out and out[-1].isdigit() else 0
    reason = ""
    if len(out) > 1 and out[0].strip():
        try:
            reason = json.loads(out[0]).get("reason", out[0][:200])
        except ValueError:
            reason = out[0][:200]
    if r.returncode != 0 and not code:
        reason = (r.stderr.decode("utf-8", "replace").strip().splitlines() or ["curl"])[-1]
    return code, reason


def notify_order(store, cfg, oid):
    """Push a tutti i dispositivi registrati per l'ordine; 410 (token non più valido) → registrazione tolta."""
    res = []
    for tok in store.push_tokens(oid):
        code, reason = send(cfg, tok)
        if code == 410:
            c = store.conn()
            c.execute("delete from wallet_registrations where push_token=?", (tok,)); c.commit(); c.close()
        res.append({"token": tok[:8] + "…", "status": code, "reason": reason})
    return res
