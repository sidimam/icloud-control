"""Eventi del corriere dalle pagine PUBBLICHE ufficiali di tracking (le stesse che si aprono con «Monitora»).

Regole: solo host ufficiali fissi, numero validato prima di costruire l'indirizzo (mai URL presi dalle email), nessun login,
nessuna API privata, nessun redirect verso altri host, risposta al massimo 1 MB, timeout breve, User-Agent onesto. La
cadenza la decide chi chiama (sync.py): al massimo un controllo ogni 30–60 minuti per spedizione.

GLS Italy (verificato il 30/11/2026): `index.php?option=com_gls&view=track_e_trace&mode=search&diretto=yes&locpartenza=<sede>
&numsped=<numero>&lang=it` è la pagina a cui porta `tracktraceuser/<sede>/<numero>`; tabella `esitoSpedizioneRS` con
«Data e Ora», «Luogo», «Stato», «Note»; sopra, sedi mittente e destinatario.
"""
import html, os, re, urllib.error, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("TZ") or "Europe/Rome")   # fuso del container (installazione da zero)
UA = "iCloudControl-Spedizioni/1.0 (uso domestico; tracking delle proprie spedizioni)"
MAX = 1024 * 1024


class _SameHost(urllib.request.HTTPRedirectHandler):
    def __init__(self, host):
        self.host = host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from urllib.parse import urlparse
        if (urlparse(newurl).hostname or "").lower() != self.host or not newurl.startswith("https://"):
            raise urllib.error.HTTPError(newurl, code, "redirect verso un altro host rifiutato", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, host):
    op = urllib.request.build_opener(_SameHost(host))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with op.open(req, timeout=20) as r:
        return r.read(MAX).decode("utf-8", "replace")


def _txt(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


# testo dello stato GLS → stato della specifica (prima regola che corrisponde)
GLS_RULES = (
    ("delivered", r"\bconsegnat[ao]\b(?! prevista)|consegna effettuata"),
    ("returned", r"\breso\b|rientrat[ao] al mittente|restituit[ao] al mittente"),
    ("exception", r"mancata consegna|destinatario assente|indirizzo (errato|insufficiente)|non consegnat|danneggiat|smarrit"),
    ("available_for_pickup", r"giacenza|disponibile (per il ritiro|presso)|in attesa di ritiro|GLS Point"),
    ("out_for_delivery", r"consegna prevista nel corso della giornata|in consegna|affidata al corriere per la consegna"),
    ("label_created", r"creata dal mittente|attendiamo che ci venga affidata"),
    ("in_transit", r"in transito|partit[ao]|arrivat[ao]|smistat|in lavorazione"),
)


def gls_status(text):
    for st, rx in GLS_RULES:
        if re.search(rx, text, re.I):
            return st
    return "unknown"


def gls_url(number):
    n = re.sub(r"[^0-9A-Z]", "", (number or "").upper())
    m = re.fullmatch(r"([A-Z][A-Z0-9])(\d{6,9})", n)
    if not m:
        raise ValueError("numero GLS non valido")
    return ("https://www.gls-italy.com/index.php?option=com_gls&view=track_e_trace&mode=search&diretto=yes"
            f"&locpartenza={m.group(1)}&numsped={m.group(2)}&lang=it")


def parse_gls(page):
    """{"events": [{"t", "place", "text", "status"}] dal più recente, "dest", "depot_dest", "depot_from"}."""
    out = {"events": [], "dest": "", "depot_dest": "", "depot_from": ""}
    for key, label in (("depot_from", "Sede Mittente"), ("depot_dest", "Sede Destinatario"), ("dest", "Destinatario")):
        m = re.search(r"<b>\s*" + label + r":\s*</b>\s*</td>\s*<td[^>]*>(.*?)</td>", page, re.S | re.I)
        if m:
            out[key] = _txt(m.group(1)).replace(" – ", ", ").replace("–", ",")
    t = re.search(r'<table[^>]+id="esitoSpedizioneRS"[^>]*>(.*?)</table>', page, re.S | re.I)
    if not t:
        return out
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", t.group(1), re.S | re.I):
        cells = [_txt(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        if len(cells) < 3 or not re.match(r"\d{1,2}/\d{1,2}/\d{4}", cells[0]):
            continue
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", cells[0])
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        h, mi = (int(m.group(4)), int(m.group(5))) if m.group(4) else (0, 0)
        try:
            ts = datetime(y, mo, d, h, mi, tzinfo=TZ)
        except ValueError:
            continue
        text = cells[2] + (f" ({cells[3]})" if len(cells) > 3 and cells[3] else "")
        out["events"].append({"t": ts.isoformat(timespec="minutes"), "time_known": bool(m.group(4)), "place": cells[1],
                              "text": text, "status": gls_status(text)})
    return out


def gls_events(number, get=None):
    page = (get or fetch)(gls_url(number), "www.gls-italy.com")
    return parse_gls(page)


ADAPTERS = {"glsit": gls_events}   # codice Parcel → funzione (numero) → eventi
