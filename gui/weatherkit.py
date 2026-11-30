"""Meteo del Riepilogo con Apple WeatherKit (API REST), 3.35.0. Facoltativo: senza chiave resta Open-Meteo.

Serve, dal portale Apple Developer dello stesso team delle altre chiavi (Order Type ID, MapKit JS):
  - una chiave (.p8) con il servizio «WeatherKit» abilitato → /app/wallet-orders/weatherkit.p8 (600), come le altre chiavi Apple;
  - un identificativo registrato con WeatherKit (Services ID o App ID, es. com.sdimambro.icloudcontrol) → «sub» del gettone.
Key ID e identificativo stanno in /app/state/weatherkit.json. Il gettone JWT ES256 viene firmato qui dentro con openssl e
non esce mai dal container. Apple chiede di mostrare il marchio Apple Weather e il link alle fonti dei dati (attribution).
Codici delle condizioni: https://developer.apple.com/documentation/weatherkitrestapi/conditioncode
"""
import datetime, json, os, re, subprocess, time, urllib.parse, urllib.request

APP_DIR = os.environ.get("APP_DIR", "/app")
KIT = os.environ.get("WALLET_DIR", os.path.join(APP_DIR, "wallet-orders"))
KEY = os.path.join(KIT, "weatherkit.p8")
CONF = os.path.join(APP_DIR, "state", "weatherkit.json")
ATTRIBUTION = "https://weatherkit.apple.com/legal-attribution.html"
_TOK = {"v": "", "exp": 0}

# conditionCode → (testo italiano, icona di giorno, icona di notte); i testi passano da _() nell'app
CONDITIONS = {
    "Clear": ("Sereno", "☀️", "🌙"), "MostlyClear": ("Poco nuvoloso", "🌤️", "🌙"), "PartlyCloudy": ("Parzialmente nuvoloso", "⛅", "☁️"),
    "MostlyCloudy": ("Nuvoloso", "🌥️", "☁️"), "Cloudy": ("Coperto", "☁️", "☁️"), "Foggy": ("Nebbia", "🌫️", "🌫️"), "Haze": ("Foschia", "🌫️", "🌫️"),
    "Smoky": ("Fumo", "🌫️", "🌫️"), "BlowingDust": ("Polvere", "🌫️", "🌫️"), "Breezy": ("Brezza", "🍃", "🍃"), "Windy": ("Vento", "💨", "💨"),
    "Drizzle": ("Pioviggine", "🌦️", "🌧️"), "Rain": ("Pioggia", "🌧️", "🌧️"), "HeavyRain": ("Pioggia forte", "🌧️", "🌧️"),
    "SunShowers": ("Rovesci con schiarite", "🌦️", "🌧️"), "IsolatedThunderstorms": ("Temporali isolati", "⛈️", "⛈️"),
    "ScatteredThunderstorms": ("Temporali sparsi", "⛈️", "⛈️"), "Thunderstorms": ("Temporale", "⛈️", "⛈️"), "StrongStorms": ("Temporali forti", "⛈️", "⛈️"),
    "Hail": ("Grandine", "🌨️", "🌨️"), "Flurries": ("Neve leggera", "🌨️", "🌨️"), "SunFlurries": ("Neve leggera con schiarite", "🌨️", "🌨️"),
    "Snow": ("Neve", "🌨️", "🌨️"), "HeavySnow": ("Neve forte", "❄️", "❄️"), "BlowingSnow": ("Neve e vento", "❄️", "❄️"), "Blizzard": ("Tormenta", "❄️", "❄️"),
    "Sleet": ("Nevischio", "🌨️", "🌨️"), "WintryMix": ("Pioggia e neve", "🌨️", "🌨️"), "FreezingDrizzle": ("Pioviggine gelata", "🌧️", "🌧️"),
    "FreezingRain": ("Pioggia gelata", "🌧️", "🌧️"), "Frigid": ("Gelo", "🥶", "🥶"), "Hot": ("Caldo intenso", "🥵", "🥵"),
    "TropicalStorm": ("Tempesta tropicale", "🌀", "🌀"), "Hurricane": ("Uragano", "🌀", "🌀"),
}


def conf():
    try:
        c = json.load(open(CONF))
    except (OSError, ValueError):
        c = {}
    return {"key_id": c.get("key_id", ""), "service_id": c.get("service_id", "")}


def ready(team_id):
    c = conf()
    return bool(team_id and c["key_id"] and c["service_id"] and os.path.exists(KEY))


def save(data, key_id, service_id):
    if data and (b"BEGIN PRIVATE KEY" not in data or len(data) > 4096):
        raise RuntimeError("serve il file .p8 della chiave WeatherKit scaricato dal portale Apple")
    if not re.fullmatch(r"[A-Z0-9]{10}", key_id or ""):
        raise RuntimeError("il Key ID è di 10 caratteri (lettere maiuscole e numeri)")
    if not re.fullmatch(r"[A-Za-z0-9.-]{3,200}", service_id or ""):
        raise RuntimeError("identificativo con WeatherKit mancante (es. com.esempio.meteo)")
    if data:
        os.makedirs(KIT, mode=0o700, exist_ok=True)
        with open(KEY + ".tmp", "wb") as f:
            f.write(data)
        os.chmod(KEY + ".tmp", 0o600); os.replace(KEY + ".tmp", KEY)
    elif not os.path.exists(KEY):
        raise RuntimeError("manca il file .p8")
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    with open(CONF + ".tmp", "w") as f:
        json.dump({"key_id": key_id, "service_id": service_id}, f)
    os.chmod(CONF + ".tmp", 0o600); os.replace(CONF + ".tmp", CONF)
    _TOK.update(v="", exp=0)


def _token(team_id, ttl=3600):
    if _TOK["v"] and _TOK["exp"] - time.time() > 120:
        return _TOK["v"]
    from wallet_orders.apns import _b64, _der2raw
    c = conf(); now = int(time.time())
    h = _b64(json.dumps({"alg": "ES256", "kid": c["key_id"], "id": f"{team_id}.{c['service_id']}"}).encode())
    p = _b64(json.dumps({"iss": team_id, "iat": now, "exp": now + ttl, "sub": c["service_id"]}).encode())
    si = h + b"." + p
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", KEY], input=si, capture_output=True, check=True).stdout
    _TOK.update(v=(si + b"." + _b64(_der2raw(sig))).decode(), exp=now + ttl)
    return _TOK["v"]


def fetch(team_id, lat, lon, lang="it", tz="Europe/Rome", days=5):
    """Dati grezzi di WeatherKit: currentWeather + forecastDaily (gradi °C, vento km/h, probabilità 0–1, orari in UTC)."""
    url = (f"https://weatherkit.apple.com/api/v1/weather/{urllib.parse.quote(lang)}/{float(lat):.4f}/{float(lon):.4f}"
           f"?dataSets=currentWeather,forecastDaily&timezone={urllib.parse.quote(tz, safe='')}")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _token(team_id), "User-Agent": "icloud-control"})
    d = json.loads(urllib.request.urlopen(req, timeout=10).read())
    d["forecastDaily"]["days"] = d["forecastDaily"]["days"][:days]
    return d


def local_hm(iso, tz):
    """Orario «HH:MM» locale da un istante ISO in UTC (alba, tramonto)."""
    if not iso:
        return ""
    t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    try:
        from zoneinfo import ZoneInfo
        t = t.astimezone(ZoneInfo(tz))
    except Exception:
        t = t.astimezone()
    return t.strftime("%H:%M")


def local_date(iso, tz):
    t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    try:
        from zoneinfo import ZoneInfo
        t = t.astimezone(ZoneInfo(tz))
    except Exception:
        pass
    return t.date().isoformat()
