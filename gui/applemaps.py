"""Apple Mappe dal lato server (3.39.0): coordinate dei luoghi e immagini delle mappe per il Raccoglitore di famiglia.

Usa la stessa chiave MapKit JS delle schede Spedizioni, Foto e Calendario (wallet-orders/mapkit.p8, Key ID e Team ID nelle
impostazioni delle spedizioni). La chiave non esce dal container:

- **Coordinate** (`geocode`): Maps Server API di Apple. Il gettone JWT firmato qui si scambia con un gettone d'accesso di 30
  minuti (`/v1/token`), poi `/v1/search` (luoghi e indirizzi; con `kind="airport"` solo aeroporti) e, se non trova niente,
  `/v1/geocode`. Risultati, anche quelli vuoti, in un piccolo SQLite (`state/applemaps.db`): un luogo si chiede una volta.
- **Immagine della mappa** (`snapshot`): Maps Web Snapshots, l'URL firmato con la stessa chiave (ES256 sul percorso con la
  query). Segnaposti numerati e, a richiesta, la linea dell'itinerario nell'ordine dato. Torna il PNG.

Limiti di Apple verificati il 3/12/2026: al più 10 segnaposti (11 danno 400 «Bad Request») e glifo di un solo carattere
(«10» dà 400); la linea accetta molti più punti (provati 60), quindi l'itinerario completo va in `path`."""
import base64, json, os, re, sqlite3, subprocess, threading, time, urllib.parse, urllib.request

import shipments as SH
from wallet_orders.apns import _b64, _der2raw

APP_DIR = os.environ.get("APP_DIR", "/app")
DB = os.path.join(APP_DIR, "state", "applemaps.db")
API = "https://maps-api.apple.com"
SNAP = "https://snapshot.apple-mapkit.com"
TIMEOUT = 12
_TOK = {"t": "", "exp": 0}
_LOCK = threading.Lock()


def ready():
    return SH.mapkit_ready()


def _sign(data):
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", SH.MAPKIT_KEY], input=data, capture_output=True, check=True).stdout
    return _der2raw(sig)


def _jwt(ttl=600):
    c = SH.conf(); now = int(time.time())
    h = _b64(json.dumps({"alg": "ES256", "kid": c["mapkit_key_id"], "typ": "JWT"}).encode())
    p = _b64(json.dumps({"iss": c["team_id"], "iat": now, "exp": now + ttl}).encode())
    si = h + b"." + p
    return (si + b"." + _b64(_sign(si))).decode()


def _access(opener=None):
    """Gettone d'accesso della Maps Server API (30 minuti), rinnovato un minuto prima della scadenza."""
    with _LOCK:
        if _TOK["t"] and _TOK["exp"] - 60 > time.time():
            return _TOK["t"]
        req = urllib.request.Request(API + "/v1/token", headers={"Authorization": "Bearer " + _jwt(), "User-Agent": "icloud-control"})
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            j = json.loads(r.read())
        _TOK.update(t=j["accessToken"], exp=time.time() + int(j.get("expiresInSeconds") or 1800))
        return _TOK["t"]


def _db():
    con = sqlite3.connect(DB, timeout=5)
    con.execute("CREATE TABLE IF NOT EXISTS geo (q TEXT, kind TEXT, lat REAL, lon REAL, name TEXT, country TEXT, ts REAL, PRIMARY KEY (q, kind))")
    return con


def _first(j):
    for r in (j or {}).get("results") or []:
        c = r.get("coordinate") or {}
        if "latitude" in c and "longitude" in c:
            return {"lat": round(float(c["latitude"]), 6), "lon": round(float(c["longitude"]), 6),
                    "name": r.get("name") or ", ".join((r.get("formattedAddressLines") or [])[:1]), "country": r.get("countryCode") or ""}
    return None


def geocode(q, kind="", lang="it-IT", opener=None, db=None):
    """{lat, lon, name, country} del luogo, o None. `kind`: "" (qualsiasi) o "airport"."""
    q = re.sub(r"\s+", " ", (q or "")).strip()[:200]
    kind = kind if kind in ("", "airport") else ""
    if not q:
        return None
    con = sqlite3.connect(db, timeout=5) if db else _db()
    if db:
        con.execute("CREATE TABLE IF NOT EXISTS geo (q TEXT, kind TEXT, lat REAL, lon REAL, name TEXT, country TEXT, ts REAL, PRIMARY KEY (q, kind))")
    try:
        hit = con.execute("SELECT lat, lon, name, country, ts FROM geo WHERE q=? AND kind=?", (q.lower(), kind)).fetchone()
        if hit and (hit[0] is not None or time.time() - hit[4] < 30 * 86400):   # i vuoti si riprovano dopo un mese
            return {"lat": hit[0], "lon": hit[1], "name": hit[2], "country": hit[3]} if hit[0] is not None else None
        tok = _access(opener)
        out = None
        tries = [("/v1/search", {"q": q, "lang": lang, **({"poiFilter": "Airport"} if kind == "airport" else {})})]
        if kind != "airport":
            tries.append(("/v1/geocode", {"q": q, "lang": lang}))
        for path, args in tries:
            req = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(args),
                                         headers={"Authorization": "Bearer " + tok, "User-Agent": "icloud-control"})
            try:
                with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
                    out = _first(json.loads(r.read()))
            except (OSError, ValueError):
                out = None
            if out:
                break
        con.execute("INSERT OR REPLACE INTO geo VALUES (?,?,?,?,?,?,?)", (q.lower(), kind, out and out["lat"], out and out["lon"],
                                                                          out and out["name"], out and out["country"], time.time()))
        con.commit()
        return out
    finally:
        con.close()
        try:
            os.chmod(db or DB, 0o600)
        except OSError:
            pass


_PT = re.compile(r"^(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)(?:,([0-9A-Fa-f]{6}))?(?:,([0-9A-Za-z]))?$")
MAX_PINS = 10          # Apple: con 11 segnaposti la richiesta è rifiutata
MAX_PATH = 100


def parse_points(s, limit=MAX_PINS):
    """«lat,lon[,RRGGBB[,glifo di un carattere]]» separati da «|», al massimo `limit`. ValueError se uno non va o sono troppi."""
    pts = []
    parts = [p for p in (s or "").split("|") if p]
    if len(parts) > limit:
        raise ValueError("troppi punti")
    for part in parts:
        m = _PT.match(part.strip())
        if not m:
            raise ValueError("punto non valido")
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("punto fuori dal mondo")
        pts.append({"lat": lat, "lon": lon, "color": (m.group(3) or "FF3B30").upper(), "glyph": m.group(4) or ""})
    if not pts:
        raise ValueError("nessun punto")
    return pts


def snapshot_url(pts, size="600x360", scheme="light", line=True, lang="it-IT", path=None):
    """L'URL firmato di Maps Web Snapshots con i segnaposti e, se `line`, la linea dell'itinerario: i punti di `path` se c'è
    (anche più dei segnaposti), altrimenti i segnaposti nell'ordine dato."""
    w, h = (int(x) for x in size.split("x"))
    if not (50 <= w <= 640 and 50 <= h <= 640):
        raise ValueError("dimensioni fuori misura")
    c = SH.conf()
    ann = [{"point": f"{p['lat']:.5f},{p['lon']:.5f}", "color": p["color"], "markerStyle": "balloon" if p["glyph"] else "dot",
            **({"glyphText": p["glyph"]} if p["glyph"] else {})} for p in pts]
    trail = [f"{p['lat']:.5f},{p['lon']:.5f}" for p in path] if path else [a["point"] for a in ann]
    wide = len(pts) > 1 or (line and len(set(trail)) > 1)
    args = {"center": "auto" if wide else f"{pts[0]['lat']:.5f},{pts[0]['lon']:.5f}", "size": f"{w}x{h}", "scale": "2",
            "colorScheme": "dark" if scheme == "dark" else "light", "lang": lang, "annotations": json.dumps(ann, separators=(",", ":"))}
    if not wide:
        args["z"] = "11"
    if line and len(set(trail)) > 1:
        args["overlays"] = json.dumps([{"points": trail, "strokeColor": "007AFF", "lineWidth": 3}], separators=(",", ":"))
    args.update(teamId=c["team_id"], keyId=c["mapkit_key_id"])
    path = "/api/v1/snapshot?" + urllib.parse.urlencode(args)
    sig = base64.urlsafe_b64encode(_sign(path.encode())).rstrip(b"=").decode()
    return SNAP + path + "&signature=" + sig


def snapshot(pts, size="600x360", scheme="light", line=True, opener=None, path=None):
    req = urllib.request.Request(snapshot_url(pts, size, scheme, line, path=path), headers={"User-Agent": "icloud-control"})
    with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT + 8) as r:
        if not (r.headers.get("Content-Type") or "").startswith("image/"):
            raise OSError("risposta non è un'immagine")
        return r.read()
