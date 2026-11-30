"""Web service Wallet Orders (WSGI, solo libreria standard). Percorsi e risposte come nella documentazione Apple:

  POST   /v1/devices/{deviceIdentifier}/registrations/{orderTypeIdentifier}/{orderIdentifier}   201 nuova, 200 già, 401
  DELETE /v1/devices/{deviceIdentifier}/registrations/{orderTypeIdentifier}/{orderIdentifier}   200, 401
  GET    /v1/devices/{deviceIdentifier}/registrations/{orderTypeIdentifier}?ordersModifiedSince=  200 JSON, 204
  GET    /v1/orders/{orderTypeIdentifier}/{orderIdentifier}   200 application/vnd.apple.finance.order, 304, 401
  POST   /v1/log   200 (se manca o non risponde 200, Wallet ignora i push per l'Order Type ID)

Autenticazione: «Authorization: AppleOrder <authenticationToken>» dell'ordine. Unico endpoint senza token: l'elenco
delle registrazioni del dispositivo (come da documentazione), che risponde solo con identificativi opachi.
Fuori da /v1 c'è solo /healthz e, nel PoC, /poc/download/<link firmato> (link temporaneo HMAC per Safari).
Sono API ufficiali Apple: la dashboard e le API interne della specifica (/api/…) stanno altrove e restano private.
"""
import base64, hashlib, hmac, json, re, time
from email.utils import formatdate, parsedate_to_datetime

from . import MIME_ORDER

RE_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
RE_PUSH = re.compile(r"^[A-Fa-f0-9]{16,256}$")
MAX_BODY = 64 * 1024


_CHUNK = re.compile(rb"[0-9a-fA-F]{1,6}(;[^\r\n]*)?\r\n")


def _dechunk(raw):
    """0.5.3: attraverso il tunnel Cloudflare un corpo «chunked» arriva con la cornice dei blocchi ancora attaccata
    («21\\r\\n{...}\\r\\n0\\r\\n\\r\\n»). Se il corpo ha esattamente quella forma si tolgono le cornici, altrimenti resta com'è."""
    if not _CHUNK.match(raw or b""):
        return raw
    out, i = bytearray(), 0
    while True:
        j = raw.find(b"\r\n", i)
        if j < 0:
            return raw
        try:
            n = int(raw[i:j].split(b";")[0], 16)
        except ValueError:
            return raw
        if n == 0:
            return bytes(out)
        if raw[j + 2 + n:j + 4 + n] != b"\r\n":
            return raw
        out += raw[j + 2:j + 2 + n]
        i = j + 4 + n


def _resp(start, status, body=b"", ctype="text/plain; charset=utf-8", headers=()):
    if isinstance(body, str):
        body = body.encode()
    h = [("Content-Length", str(len(body))), ("Cache-Control", "no-store"), *headers]
    if body or status.startswith("200"):
        h.append(("Content-Type", ctype))
    start(status, h)
    return [body]


def _eta_text(eta, window):
    """«30/11 09:25–13:25» (solo giorno se l'email non dava l'orario)."""
    import re as _re
    from datetime import datetime, timedelta
    try:
        d = datetime.fromisoformat(eta)
    except (TypeError, ValueError):
        return eta or ""
    m = _re.match(r"^PT(\d+)H(\d+)M$", window or "")
    if not m or (m.group(1), m.group(2)) == ("0", "0") or window == "PT0H":
        return d.strftime("%d/%m")
    end = d + timedelta(hours=int(m.group(1)), minutes=int(m.group(2)))
    return f"{d.strftime('%d/%m %H:%M')}–{end.strftime('%H:%M')}"


class WebService:
    def __init__(self, store, cfg, build_package):
        """cfg: orderTypeIdentifier, download_secret (bytes|str, facoltativo), download_ttl (s).
        build_package(order_identifier) -> bytes del .order aggiornato."""
        self.store, self.cfg, self.build = store, cfg, build_package
        sec = cfg.get("download_secret") or b""
        self.secret = sec.encode() if isinstance(sec, str) else sec

    # ---- link temporaneo per scaricare il pacchetto la prima volta (Safari/Mail)
    def download_token(self, oid, ttl=None):
        exp = int(time.time()) + int(ttl or self.cfg.get("download_ttl", 900))
        msg = f"{oid}.{exp}".encode()
        mac = base64.urlsafe_b64encode(hmac.new(self.secret, msg, hashlib.sha256).digest()[:18]).decode()
        return f"{oid}.{exp}.{mac}"

    def _check_download(self, tok):
        try:
            oid, exp, mac = tok.rsplit(".", 2)
            good = base64.urlsafe_b64encode(hmac.new(self.secret, f"{oid}.{exp}".encode(), hashlib.sha256).digest()[:18]).decode()
            if self.secret and hmac.compare_digest(mac, good) and int(exp) >= time.time():
                return oid
        except ValueError:
            pass
        return None

    def page_token(self, person, ttl=7 * 86400):
        """Link firmato (7 giorni) alla pagina delle proposte di una persona: chi non ha il link non vede nulla."""
        exp = int(time.time()) + ttl
        p = base64.urlsafe_b64encode(person.encode()).decode().rstrip("=")
        mac = base64.urlsafe_b64encode(hmac.new(self.secret, f"page.{p}.{exp}".encode(), hashlib.sha256).digest()[:18]).decode()
        return f"{p}.{exp}.{mac}"

    def _check_page(self, tok):
        try:
            p, exp, mac = tok.split(".")
            good = base64.urlsafe_b64encode(hmac.new(self.secret, f"page.{p}.{exp}".encode(), hashlib.sha256).digest()[:18]).decode()
            if self.secret and hmac.compare_digest(mac, good) and int(exp) >= time.time():
                return base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            pass
        return None

    def _proposals_page(self, person):
        import html as H
        from .model import STATUS_MAP, proposable
        now = time.time()
        rows = []
        for s in self.store.shipments(person):
            if not proposable(s, now)[0]:
                continue
            reg = len(self.store.registrations(s["order_identifier"])) if s.get("order_identifier") else 0
            link = f"/poc/download/{self.download_token(s['order_identifier'], 3600)}"
            button = (f"<a class=b href=\"{link}\">Aggiungi a Wallet</a>" if self.cfg.get("can_sign", True)
                      else "<span class=w>In attesa del certificato Apple</span>")
            state = "Registrata in Wallet" if reg else ("Pacchetto generato" if s.get("generated") else "Da aggiungere")
            eta = f"<div class=m>Consegna prevista: {H.escape(_eta_text(s.get('eta'), s.get('eta_window')))}</div>" if s.get("eta") else ""
            until = f"Ritiro entro il {_eta_text(s['pickup_until'], '')}" if s.get("pickup_until") else ""
            pick = " · ".join(x for x in (s.get("pickup_note") or "", until) if x)
            pick = f"<div class=m>{H.escape(pick)}</div>" if pick else ""
            trk = (f"<a href=\"{H.escape(s['tracking_url'])}\" rel=noreferrer>tracking ufficiale</a>" if s.get("tracking_url") else "")
            rows.append(f"<li><div class=t>{H.escape(s['shop_name'] or s['carrier_name'])}</div>"
                        f"<div class=m>{H.escape(s['carrier_name'])} · {H.escape(s.get('tracking_display') or s['tracking'])} · "
                        f"{H.escape(STATUS_MAP.get(s['status'], STATUS_MAP['unknown'])[1])}</div>{eta}{pick}"
                        f"<div class=a>{button} {trk} <span class=s>{state}</span></div></li>")
        body = "".join(rows) or "<li>Nessuna spedizione in arrivo da proporre.</li>"
        page = (f"<!doctype html><html lang=it><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\">"
                f"<title>Spedizioni in arrivo</title><style>:root{{color-scheme:light dark}}body{{font:-apple-system-body;font-family:system-ui;"
                f"margin:0 auto;max-width:640px;padding:16px}}ul{{list-style:none;padding:0}}li{{border-bottom:1px solid #8884;padding:12px 0}}"
                f".t{{font-weight:600}}.m{{opacity:.75;font-size:.9em}}.a{{margin-top:8px}}.b{{background:#000;color:#fff;border-radius:8px;"
                f"padding:6px 12px;text-decoration:none;margin-right:8px}}@media(prefers-color-scheme:dark){{.b{{background:#fff;color:#000}}}}"
                f".s{{font-size:.8em;opacity:.6}}.w{{border:1px dashed #8888;border-radius:8px;padding:5px 10px;margin-right:8px;font-size:.9em}}</style><h1>Spedizioni in arrivo · {H.escape(person)}</h1>"
                f"<p class=m>Stati letti dalle email, non verificati in tempo reale. Amazon è escluso (lo gestisce già Wallet), tranne i pacchi da ritirare con il loro codice.</p><ul>{body}</ul>")
        return page

    # ---- helper
    def _auth(self, env, otid, oid):
        if otid != self.cfg["orderTypeIdentifier"] or not RE_ID.match(oid or ""):
            return None
        h = env.get("HTTP_AUTHORIZATION", "")
        if not h.startswith("AppleOrder "):
            return None
        o = self.store.order(oid)
        if o and hmac.compare_digest(h[len("AppleOrder "):].strip(), o["auth_token"]):
            return o
        return None

    @staticmethod
    def _body(env):
        try:
            n = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = 0
        if n > MAX_BODY:
            raise ValueError("corpo troppo grande")
        if n:
            return _dechunk(env["wsgi.input"].read(n))
        # 0.5.1: senza Content-Length (corpo «chunked», come arriva da Wallet attraverso il tunnel Cloudflare) il server
        # WSGI ha già tolto i blocchi e segnala la fine con wsgi.input_terminated: si legge fino a MAX_BODY.
        if env.get("wsgi.input_terminated"):
            raw = env["wsgi.input"].read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise ValueError("corpo troppo grande")
            return _dechunk(raw)
        return b""

    def _package(self, o):
        # package_updated = updatedAt della versione dell'ordine dentro il pacchetto (non l'ora di costruzione:
        # con i secondi interi di Last-Modified un aggiornamento nello stesso secondo restava nascosto)
        if o["package"] is None or o["package_updated"] != o["updated_at"]:
            pkg = self.build(o["order_identifier"])
            self.store.save_package(o["order_identifier"], pkg, o["updated_at"])
            return pkg
        return o["package"]

    # ---- WSGI
    def __call__(self, env, start):
        method, path = env["REQUEST_METHOD"], env.get("PATH_INFO", "")
        parts = [p for p in path.split("/") if p]
        try:
            if path == "/healthz":
                return _resp(start, "200 OK", "ok")
            if parts[:1] == ["v1"]:
                return self._v1(env, start, method, parts[1:])
            if parts[:2] == ["poc", "proposals"] and len(parts) == 3 and method == "GET" and self.secret:
                person = self._check_page(parts[2])
                if not person:
                    return _resp(start, "404 Not Found", "link scaduto o non valido")
                return _resp(start, "200 OK", self._proposals_page(person), "text/html; charset=utf-8",
                             [("Referrer-Policy", "no-referrer"), ("X-Robots-Tag", "noindex")])
            if parts[:2] == ["poc", "download"] and len(parts) == 3 and method == "GET" and self.secret:
                oid = self._check_download(parts[2])
                o = self.store.order(oid) if oid else None
                if not o:
                    return _resp(start, "404 Not Found", "link scaduto o non valido")
                if not self.cfg.get("can_sign", True):
                    return _resp(start, "503 Service Unavailable", "certificato Order Type ID non ancora configurato")
                pkg = self._package(o)
                return _resp(start, "200 OK", pkg, MIME_ORDER,
                             [("Content-Disposition", f'attachment; filename="{o["carrier"]}-spedizione.order"')])
            return _resp(start, "404 Not Found", "not found")
        except ValueError as e:
            return _resp(start, "400 Bad Request", str(e))

    def _v1(self, env, start, method, p):
        if p == ["log"] and method == "POST":
            raw = self._body(env)   # troppo grande → 400 (fuori dal try sotto)
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                data = None
            logs = data.get("logs") if isinstance(data, dict) else None
            if isinstance(logs, list):   # lista vuota = la verifica periodica di iCloud Control: niente da salvare
                self.store.log([str(x) for x in logs])
            elif raw:   # 0.5.2: forma inattesa → si tiene il corpo (troncato) per capire cosa manda Wallet
                self.store.log(["[corpo non riconosciuto] " + raw[:800].decode("utf-8", "replace")])
            else:        # 0.5.2: corpo vuoto → come è arrivata la richiesta (lunghezza, codifica, client)
                self.store.log([f"[corpo vuoto] Content-Length={env.get('CONTENT_LENGTH')!r} "
                                f"Transfer-Encoding={env.get('HTTP_TRANSFER_ENCODING')!r} "
                                f"User-Agent={(env.get('HTTP_USER_AGENT') or '')[:80]!r}"])
            return _resp(start, "200 OK")
        if len(p) >= 4 and p[0] == "devices" and p[2] == "registrations":
            dev, otid = p[1], p[3]
            if not RE_ID.match(dev):
                return _resp(start, "401 Unauthorized")
            if len(p) == 4 and method == "GET":
                if otid != self.cfg["orderTypeIdentifier"]:
                    return _resp(start, "204 No Content")
                q = dict(x.split("=", 1) for x in (env.get("QUERY_STRING") or "").split("&") if "=" in x)
                try:
                    since = float(q.get("ordersModifiedSince")) if q.get("ordersModifiedSince") else None
                except ValueError:
                    since = None
                rows = self.store.registrations_for_device(dev, otid, since)
                if not rows:
                    return _resp(start, "204 No Content")
                last = max(r["updated_at"] for r in rows)
                body = json.dumps({"orderIdentifiers": [r["order_identifier"] for r in rows], "lastModified": f"{last:.3f}"})
                return _resp(start, "200 OK", body, "application/json")
            if len(p) == 5:
                oid = p[4]
                o = self._auth(env, otid, oid)
                if not o:
                    return _resp(start, "401 Unauthorized")
                if method == "POST":
                    raw = self._body(env)
                    try:
                        tok = json.loads(raw or b"{}").get("pushToken", "")
                    except (ValueError, AttributeError):
                        tok = ""
                    if not RE_PUSH.match(tok or ""):
                        return _resp(start, "400 Bad Request", "pushToken mancante")
                    new = self.store.register(dev, otid, oid, tok)
                    return _resp(start, "201 Created" if new else "200 OK")
                if method == "DELETE":
                    self.store.unregister(dev, otid, oid)
                    return _resp(start, "200 OK")
        if len(p) == 3 and p[0] == "orders" and method == "GET":
            o = self._auth(env, p[1], p[2])
            if not o:
                return _resp(start, "401 Unauthorized")
            lm = int(o["updated_at"])
            ims = env.get("HTTP_IF_MODIFIED_SINCE")
            if ims:
                try:
                    if lm <= int(parsedate_to_datetime(ims).timestamp()):
                        start("304 Not Modified", [("Last-Modified", formatdate(lm, usegmt=True))])
                        return [b""]
                except (TypeError, ValueError):
                    pass
            pkg = self._package(o)
            return _resp(start, "200 OK", pkg, MIME_ORDER, [("Last-Modified", formatdate(lm, usegmt=True))])
        return _resp(start, "404 Not Found", "not found")
