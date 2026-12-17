"""Parser deterministici: da un messaggio (mailparse.Msg) a zero o più «avvistamenti» di spedizione.

Regole scritte sui formati reali delle email di famiglia (GLS, BRT, Poste, InPost, UPS, DHL, inoltri di Vinted, negozi
via Sendcloud/Shopify/OVS). Per i corrieri senza regole proprie vale il riconoscimento generico: nome del corriere (dal
catalogo Parcel) + numero vicino a parole come «tracking»/«spedizione». Niente intelligenza artificiale, niente rete.
Ogni avvistamento dice da dove viene lo stato (sempre «email»): nessuno stato o data stimata viene dedotto o inventato.
"""
import os, re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlparse

from . import carriers as C

TZ = ZoneInfo(os.environ.get("TZ") or "Europe/Rome")   # fuso del container (installazione da zero)
MONTHS = {m: i for i, m in enumerate(("gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"), 1)}
MONTHS.update({m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)})


@dataclass
class Finding:
    carrier: str            # codice Parcel
    tracking: str           # numero normalizzato
    status: str             # stati della specifica §5
    direction: str = "in"   # in = in arrivo; out = reso/vendita/consegna al punto
    shop: str = ""
    order_number: str = ""
    eta: str = ""           # RFC 3339, solo se scritta nell'email
    eta_window: str = ""    # durata ISO 8601
    delivered_at: str = ""
    tracking_url: str = ""
    pickup_note: str = ""   # punto di ritiro e scadenza, se scritti
    pickup_until: str = ""  # termine di ritiro (RFC 3339) se scritto nell'email
    pickup_code: str = ""   # PIN / codice di ritiro scritto nell'email
    qr_text: str = ""       # contenuto del QR di ritiro, quando si legge senza decodificare immagini (BRT)
    qr_image: dict = field(default_factory=dict)   # QR allegato come immagine: {"name", "cid", "path"} (Poste, InPost)
    event_time: float = 0.0
    message_id: str = ""
    sender_domain: str = ""
    subject_kind: str = ""  # tipo di email (per la diagnostica, senza dati personali)
    via: list = field(default_factory=list)
    shop_url: str = ""      # pagina dell'ordine sul sito del negozio (Apple Store)
    items: list = field(default_factory=list)   # [{"title", "quantity"}] se l'email li elenca (Apple Store)
    ref_carrier: str = ""   # corriere vero e suo tracking quando la spedizione è un ordine del negozio (Apple Store)
    ref_tracking: str = ""


# ---- stato e direzione dalle parole dell'oggetto e dell'inizio del testo
OUT = re.compile(r"ricevuta per i tuoi pacchi consegnati presso|Hai correttamente consegnato il tuo pacco|"
                 r"preso in carico il tuo reso|Richiesta Ritiro|richiesta di ritiro|Il ritiro \S+ è stato completato|"
                 r"Hai un ritiro oggi|Prenotare un ritiro|Abbiamo ritirato il tuo pacco|etichetta di spedizione|"
                 r"Hai venduto|Il tuo reso è in viaggio|Reso ricevuto|reso è stato|drop(?:ped)?[- ]off", re.I)
RULES = (   # (stato, espressione) nell'ordine in cui si provano
    ("delivered", r"\b(?:è stat[oa] consegnat[oa]|Pacco consegnato|Spedizione consegnata|Consegnata al destinatario|"
                  r"I tuoi pacchi sono stati consegnati|has been delivered|was delivered|ordine .{0,20} consegnato)\b"),
    ("available_for_pickup", r"\b(?:da ritirare|disponibile (?:per il ritiro|presso)|ti aspetta per il ritiro|"
                             r"Il tuo pacco è arrivato|arrivato al punto|pronto per il ritiro|ready for pick ?up)\b"),
    ("out_for_delivery", r"\b(?:in consegna oggi|Spedizione in consegna|^In consegna|arriverà oggi|pre-arrivo|prevista in consegna per oggi|è in consegna|"
                         r"Ordine in consegna|out for delivery|autista sta per arrivare)\b"),
    ("exception", r"\b(?:mancata consegna|tentativo di consegna|non è stato possibile consegnare|indirizzo errato|"
                  r"giacenza|delivery exception)\b"),
    ("in_transit", r"\b(?:in arrivo|in viaggio|stat[oa] spedit[oa]|affidat[oa] al corriere|Avviso affidamento|partenza|"
                   r"sta arrivando|consegna domani|programmato per consegna|preso in carico|on the way|has been shipped|"
                   r"in transito|ritardo)\b"),
    ("label_created", r"\b(?:preadvice|pronto per la spedizione|pronto per partire|etichetta creata|label created)\b"),
)
RULES = tuple((s, re.compile(r, re.I)) for s, r in RULES)


def status_of(subject, text):
    for chunk in (subject, text[:700]):
        for st, rx in RULES:
            if rx.search(chunk):
                return st
    return ""


# ---- campi
def _clean_shop(s):
    s = re.sub(r"\s+", " ", (s or "").strip(" .,:;-–\"'"))
    s = re.sub(r",? ?(?:UAB|S\.?P\.?A\.?|S\.?R\.?L\.?|SARL|GmbH|S\.A\.|AB|Ltd\.?|Inc\.?)$", "", s, flags=re.I).strip(" ,")
    s = re.sub(r"\s+(?:Customer )?(?:Support|Service|Team|Care)$|\s+Servizio clienti$", "", s, flags=re.I)   # 3.59.0: «Mimeo Photos Support»
    return s[:60] if 1 < len(s) <= 60 and not re.search(r"https?://|@", s) else ""


SHOP_RX = (
    r"inviata da (.+?) (?:e'|è|con numero d'ordine|sta arrivando)",
    r"da parte di (.+?) è prevista",
    r"(?:tua spedizione|spedizione) [0-9A-Z ]{8,20} da (.+?) (?:è|ha)\b",
    r"Il tuo pacco da (.+?) (?:è|non vede|sta)",
    r"\bDa ([A-Z][A-Z0-9 .&'-]{1,40}?) (?:Consegn|Ricevi|Il tuo|Hai)",
    r"spedizione DHL Express N° \d+ da (.+?) sta arrivando",
    r"(?:^|[!.]\s)([A-Z][A-Z0-9 .&'-]{1,40}?) ci ha affidato la tua spedizione",
    r"esperienza con (.+?)$",
)


def shop_of(text, subject):
    flat = re.sub(r"\s+", " ", text[:2500])   # frasi spezzate su più righe dall'HTML
    for rx in SHOP_RX:
        m = re.search(rx, flat) or re.search(rx, subject)
        if m and _clean_shop(m.group(1)):
            return _clean_shop(m.group(1))
    return ""


def _date(d, mo, y):
    y = int(y); y = y + 2000 if y < 100 else y
    return int(d), int(mo), y


def eta_of(text):
    """(eta RFC 3339, finestra ISO 8601) solo se l'email scrive data e orario."""
    pats = (
        r"consegna (?:e'|è) prevista (?:per il|il) (\d{1,2})/(\d{1,2})/(\d{2,4}).{0,200}?dalle ore (\d{1,2}):(\d{2}) alle ore (\d{1,2}):(\d{2})",
        r"Consegna stimata \w+ (\d{1,2})/(\d{1,2})/(\d{4}) fra (\d{1,2}):(\d{2}) - (\d{1,2}):(\d{2})",
    )
    for p in pats:
        m = re.search(p, text, re.S)
        if m:
            d, mo, y = _date(*m.group(1, 2, 3))
            h1, m1, h2, m2 = map(int, m.group(4, 5, 6, 7))
            try:
                start = datetime(y, mo, d, h1, m1, tzinfo=TZ)
            except ValueError:
                return "", ""
            mins = (h2 * 60 + m2) - (h1 * 60 + m1)
            return start.isoformat(timespec="seconds"), (f"PT{mins // 60}H{mins % 60}M" if mins > 0 else "")
    for p in (r"consegna (?:e'|è) prevista (?:per il|il) (\d{1,2})/(\d{1,2})/(\d{2,4})", r"Data di consegna programmata: \w+, (\d{1,2})/(\d{1,2})/(\d{4})",
              r"Consegna il giorno (\d{1,2})/(\d{1,2})/(\d{4})"):
        m = re.search(p, text)
        if m:
            d, mo, y = _date(*m.groups())
            try:
                return datetime(y, mo, d, 12, 0, tzinfo=TZ).isoformat(timespec="seconds"), "PT0H"   # solo il giorno
            except ValueError:
                return "", ""
    m = re.search(r"data di consegna prevista è il (\d{1,2}) (\w{3})\w* (\d{4})", text, re.I)
    if m and m.group(2).lower()[:3] in MONTHS:
        try:
            return datetime(int(m.group(3)), MONTHS[m.group(2).lower()[:3]], int(m.group(1)), 12, 0, tzinfo=TZ).isoformat(timespec="seconds"), "PT0H"
        except ValueError:
            pass
    return "", ""


def delivered_of(text):
    for p in (r"il giorno (\d{1,2})\.(\d{1,2})\.(\d{4}) alle ore (\d{1,2}):(\d{2})", r"Consegnato \w*\s?(\d{1,2})/(\d{1,2})/(\d{4}) (\d{1,2}):(\d{2})"):
        m = re.search(p, text)
        if m:
            d, mo, y = _date(*m.group(1, 2, 3))
            try:
                return datetime(y, mo, d, int(m.group(4)), int(m.group(5)), tzinfo=TZ).isoformat(timespec="seconds")
            except ValueError:
                return ""
    return ""


def order_of(text, subject):
    for p in (r"(?:numero d'ordine|Numero ordine|N\. Ordine:|ordine OVS|Ordine|order)\s*#?\s*([A-Z]{0,3}-?\d{5,12})\b",):
        m = re.search(p, subject, re.I) or re.search(p, text[:2000], re.I)
        if m:
            return m.group(1)
    return ""


def pickup_of(text):
    flat = re.sub(r"\s+", " ", text[:4000])
    m = re.search(r"(?:presso (?:il |l')?|al |all')((?:Punto Poste|BRT-fermopoint|InPost Point|GLS Point|UPS Access Point)"
                  r".{0,70}?)(?= per \d| fino| entro| Puoi| Orari| In caso|\. [A-Z]|$)", flat, re.I)
    return m.group(1).strip()[:120] if m else ""


def _has_number(number, href):
    h = re.sub(r"[^0-9A-Z]", "", href.upper())
    digits = re.sub(r"\D", "", number)
    return number in h or (len(digits) >= 8 and digits in h)


def pickup_until_of(text, sent):
    """Termine di ritiro scritto nell'email (BRT «fino a sabato 28 novembre 2026», InPost «Mercoledì 25.11 ore 14:08»,
    Poste «per 7 giorni lavorativi» dalla data dell'email: 7 lavorativi ≤ 9 di calendario). "" se non c'è."""
    flat = re.sub(r"\s+", " ", text[:3000])
    m = re.search(r"fino a (?:\w+ )?(\d{1,2}) (\w+) (\d{4})", flat, re.I)
    if m and m.group(2).lower()[:3] in MONTHS:
        try:
            return datetime(int(m.group(3)), MONTHS[m.group(2).lower()[:3]], int(m.group(1)), 23, 59, tzinfo=TZ).isoformat(timespec="seconds")
        except ValueError:
            pass
    m = re.search(r"ritirare il tuo pacco\? \w+ (\d{1,2})\.(\d{1,2}) ore (\d{1,2}):(\d{2})", flat)
    if m and sent:
        y = datetime.fromtimestamp(sent, TZ).year
        try:
            return datetime(y, int(m.group(2)), int(m.group(1)), int(m.group(3)), int(m.group(4)), tzinfo=TZ).isoformat(timespec="seconds")
        except ValueError:
            pass
    m = re.search(r"per (\d{1,2}) giorni lavorativi", flat)
    if m and sent:
        days = int(m.group(1)) + 2 * (int(m.group(1)) // 5 + 1)
        return datetime.fromtimestamp(sent + days * 86400, TZ).replace(hour=23, minute=59, second=0).isoformat(timespec="seconds")
    return ""


PIN_RX = (r"codice PIN\s+([A-Z0-9]{4,12})\b", r"Pin Monouso\s+(\d{4,10})\b", r"Ecco il tuo PIN\s+(\d{4,10})\b",
          r"Codice di ritiro\s+(\d{4,10})\b", r"\bBRTpin:?\s*(\d{3,10})\b", r"\bPIN:?\s+([A-Z0-9]{4,10})\b")


def pickup_code_of(text, subject):
    flat = re.sub(r"\s+", " ", text[:5000])
    for rx in PIN_RX:
        m = re.search(rx, subject) or re.search(rx, flat)
        if m and re.search(r"\d", m.group(1)):
            return m.group(1)
    return ""


def qr_of(msg):
    """(testo del QR, immagine QR allegata). BRT/Vinted: l'immagine del QR è generata da un indirizzo che contiene il testo
    del QR nel parametro d (letto, mai aperto). Poste/InPost: QR allegato come immagine (qrcode.bmp / qrcode.png)."""
    from urllib.parse import urlparse, parse_qs
    for src in msg.img_srcs:
        try:
            u = urlparse(src)
        except ValueError:
            continue
        if (u.hostname or "").endswith("pickup-services.com") and "d" in parse_qs(u.query):
            v = parse_qs(u.query)["d"][0]
            if 6 <= len(v) <= 400:
                return v, {}
    for name, ct, cid in msg.images:
        if re.search(r"qr", name or cid, re.I):
            return "", {"name": name, "cid": cid, "path": msg.path}
    return "", {}


def _official_link(code, number, links):
    fixed = C.tracking_url(code, number)   # formato pubblico del corriere, se c'è
    if fixed:
        return fixed
    hosts = C.CARRIERS.get(code, {}).get("link_hosts", ())
    for href, _ in links:
        if C.ACTION_LINK.search(href):
            continue
        try:
            u = urlparse(href)
        except ValueError:
            continue
        host = (u.hostname or "").lower()
        if u.scheme == "https" and any(host == h or host.endswith("." + h) for h in hosts) and (_has_number(number, href) or C.CARRIERS[code].get("link_any")):
            return href[:500]
    return ""


def _carrier_hint(msg):
    """Corriere dal dominio del mittente, dalla frase di inoltro di Vinted o dal nome nel testo."""
    for code, c in C.CARRIERS.items():
        if any(msg.from_domain == d or msg.from_domain.endswith("." + d) for d in c["domains"]):
            return code
    m = re.search(r"inoltrato questa email da parte di (?:Spedizioni )?([\w ]+?)\.", msg.text[:300])
    if m:
        for code, c in C.CARRIERS.items():
            if any(re.search(n, m.group(1), re.I) for n in c["names"]):
                return code
    return ""


def _numbers(code, text, links):
    found = []
    blobs = [text] + [h for h, _ in links]
    for rx in C.CARRIERS[code]["tracking"]:
        for b in blobs:
            for m in re.finditer(rx, b):
                n = C.normalize(code, "".join(g for g in m.groups() if g))
                if n and n not in found:
                    found.append(n)
    return found


OWN_MAIL = re.compile(r"Spedizioni di casa \(iCloud Control\)")
AMAZON_PICKUP_FROM = re.compile(r"^pickup-point@amazon\.[a-z.]+$")
DAYS_RX = r"(?:lunedì|martedì|mercoledì|giovedì|venerdì|sabato|domenica)"


def code128(hexdata):
    """Testo del codice a barre di Amazon: l'immagine «barcodes/…_ZX<esadecimale>,…» porta i caratteri del font Code 128."""
    from .code128 import from_font_hex
    return from_font_hex(hexdata)


def _until_day_month(d, month, sent):
    """«entro il 14 dicembre» (senza anno): l'anno dell'email, o il successivo se il mese è già passato."""
    mo = MONTHS.get(month.lower()[:3])
    if not mo or not sent:
        return ""
    ref = datetime.fromtimestamp(sent, TZ)
    y = ref.year + (1 if mo < ref.month else 0)
    try:
        return datetime(y, mo, int(d), 23, 59, tzinfo=TZ).isoformat(timespec="seconds")
    except ValueError:
        return ""


def parse_amazon_pickup(msg):
    """Amazon resta escluso tranne i pacchi da ritirare (PuntoPoste, Locker, Counter): Wallet di suo li mostra senza il
    codice di ritiro (Simone, 30/11/2026). «Pacco pronto per il ritiro» → in giacenza con codice e codice a barre;
    «Ritirato/Ritirati» → consegnata (chiude l'ordine aperto). Un pacco = ordine + shipmentId del link «Traccia il pacco»."""
    subj = msg.subject
    if re.match(r"Pacco pronto per il ritiro", subj, re.I):
        st = "available_for_pickup"
    elif re.match(r"Ritirat[oi]\b", subj, re.I):
        st = "delivered"
    else:
        return []
    pk = []
    for h, _ in msg.links:
        u = urlparse(h)
        if not (u.hostname or "").startswith("www.amazon.") or "/progress-tracker/" not in u.path:
            continue
        q = parse_qs(u.query)
        o, s = (q.get("orderId") or [""])[0], (q.get("shipmentId") or [""])[0]
        if re.fullmatch(r"\d{3}-\d{7}-\d{7}", o) and re.fullmatch(r"[A-Za-z0-9]{4,20}", s) and (o, s, u.hostname) not in pk:
            pk.append((o, s, u.hostname))
    if not pk:
        return []
    flat = re.sub(r"\s+", " ", msg.text[:6000])
    code = note = until = bar = ""
    if st == "available_for_pickup" and len(pk) == 1:
        m = re.search(r"codice di ritiro è ([A-Z0-9]{4,12})\b", flat)
        code = m.group(1) if m else ""
        for src in msg.img_srcs:   # il codice a barre si legge dall'indirizzo dell'immagine, che non viene aperta
            m = re.search(r"/barcodes/[^/]*?\._ZX([0-9a-fA-F]{6,80}),", src)
            if m and (urlparse(src).hostname or "").endswith("media-amazon.com"):
                bar = code128(m.group(1))
                break
        m = re.search(r"pronto per il ritiro: (.+?) ritiro entro", subj, re.I)
        point = re.sub(r"\s+,", ",", m.group(1)).strip()[:120] if m else ""
        hours = [h for h in re.findall(DAYS_RX + r"(?: - " + DAYS_RX + r")?: \d{2}:\d{2} - \d{2}:\d{2}", flat)
                 if not h.endswith("00:00 - 00:00")]
        note = point + (" — " + ", ".join(hours[:4]) if point and hours else "")
        m = re.search(r"[Rr]itiro entro il (\d{1,2}) (\w+)", subj + " " + flat)
        until = _until_day_month(m.group(1), m.group(2), msg.date) if m else ""
    return [Finding(carrier="amzlit", tracking=C.normalize("amzlit", o + s), status=st, shop="Amazon", order_number=o,
                    tracking_url=f"https://{host}/progress-tracker/package?orderId={o}&shipmentId={s}",
                    delivered_at=datetime.fromtimestamp(msg.date, TZ).isoformat(timespec="seconds") if st == "delivered" and msg.date else "",
                    pickup_note=note, pickup_until=until, pickup_code=code, qr_text=bar,
                    event_time=msg.date, message_id=msg.message_id, sender_domain=msg.from_domain,
                    subject_kind="Amazon: pronto per il ritiro" if st == "available_for_pickup" else "Amazon: ritirato",
                    via=["amazon-pickup"])
            for o, s, host in pk]


APPLE_ORDER = re.compile(r"\b(W\d{8,12})\b")
APPLE_STATUS = (   # (stato, espressione sull'oggetto) nell'ordine in cui si provano
    ("delivered", r"consegnat|delivered"),
    ("available_for_pickup", r"pronto per il ritiro|ready for pick ?up"),
    ("out_for_delivery", r"in consegna oggi|out for delivery"),
    ("in_transit", r"spedit|in arrivo|in viaggio|shipped|on (?:its|the) way|sta arrivando"),
    ("ordered", r"stiamo elaborando|grazie per (?:il tuo )?(?:l')?ordine|abbiamo ricevuto il tuo ordine|conferma (?:dell')?ordine|"
                r"order (?:confirmation|received)|we're processing|we are processing"),
)
APPLE_DAY = r"(?:lun|mar|mer|gio|ven|sab|dom)\w*\.?\s+(\d{1,2})\s+([A-Za-zàé]{3,})"


def _apple_eta(text, sent):
    """«Consegna: Ven 4 Dic» o «Consegna: Ven 4 Dic - Lun 7 Dic» → (eta RFC 3339, finestra ISO 8601). Solo se scritta."""
    m = re.search(r"Consegna:\s*" + APPLE_DAY + r"(?:\s*[-–]\s*" + APPLE_DAY + r")?", text, re.I)
    if not m:
        return "", ""
    first = _until_day_month(m.group(1), m.group(2), sent)
    if not first:
        return "", ""
    start = datetime.fromisoformat(first).replace(hour=9, minute=0)
    last = _until_day_month(m.group(3), m.group(4), sent) if m.group(3) else ""
    end = datetime.fromisoformat(last or first).replace(hour=19, minute=0)
    hours = max(1, round((end - start).total_seconds() / 3600))
    return start.isoformat(timespec="seconds"), f"PT{hours}H"


def _apple_items(text):
    """Articoli: la riga prima del prezzo «€ 169,00» (e la quantità subito dopo), nel blocco della spedizione."""
    lines = [x.strip() for x in text.splitlines()]
    items = []
    for i, x in enumerate(lines):
        if not re.match(r"€\s*\d", x) or i == 0:
            continue
        title = next((t for t in reversed(lines[max(0, i - 3):i]) if t and not re.match(r"[-=]{3,}|€|Consegna:|Spedizione|(?:Quantità|Qtà|Quantity)?\s*:?\s*\d{1,3}$", t, re.I)), "")
        title = re.sub(r"\s+", " ", title).strip()
        q = re.fullmatch(r"(?:Quantità|Qtà|Quantity)?\s*:?\s*(\d{1,3})", lines[i + 1], re.I) if i + 1 < len(lines) else None
        qty = q.group(1) if q else "1"
        if title and len(title) <= 120 and not re.search(r"totale|subtotale|spedizione|iva|€", title, re.I) and \
                title not in [it["title"] for it in items]:
            items.append({"title": title, "quantity": int(qty)})
    return items[:10]


def _apple_carrier(msg):
    """Email di spedizione: corriere (per nome o link ufficiale) e numero di tracking, se scritti."""
    hosts = {(urlparse(h).hostname or "").lower() for h, _ in msg.links if h.startswith("http")}
    for code, v in C.CARRIERS.items():
        if code in ("applestore", "amzlit", "vinted"):
            continue
        if not (any(re.search(n, msg.text) for n in v["names"]) or any(x == h or x.endswith("." + h) for x in hosts for h in v["link_hosts"])):
            continue
        nums = _numbers(code, msg.text, msg.links)
        if not nums:
            m = re.search(r"(?:numero di (?:tracking|tracciamento|spedizione|riferimento)|tracking(?: number)?|n\. ?di tracking)"
                          r"\D{0,30}\b([0-9A-Z]{8,30})\b", msg.text, re.I)
            nums = [C.normalize(code, m.group(1))] if m and re.search(r"\d{6}", m.group(1)) and not APPLE_ORDER.fullmatch(m.group(1)) else []
        if nums:
            return code, nums[0], _official_link(code, nums[0], msg.links)
        return code, "", ""
    return "", "", ""


def parse_apple(msg):
    """Ordini dell'Apple Store (Simone, 2/12/2026: «solo quelle di amazon si integrano con wallet»): l'ordine entra in Wallet
    dalla conferma («Stiamo elaborando il tuo ordine W…», con articoli e consegna prevista); l'email di spedizione aggiunge
    corriere e tracking allo STESSO ordine (chiave = numero W…), quella di consegna lo chiude come le altre."""
    m = APPLE_ORDER.search(msg.subject) or APPLE_ORDER.search(msg.text[:3000])
    if not m:
        return []
    st = next((s for s, rx in APPLE_STATUS if re.search(rx, msg.subject, re.I)), "")
    if not st:
        return []
    order = m.group(1)
    page = next((h[:300] for h, _ in msg.links if re.match(r"https://(?:store|www|secure\d*)\.apple\.com/.*vieworder/" + order, h)), "")
    if not page:
        u = re.search(r"https://store\.apple\.com/\S*vieworder/" + order + r"\S*", msg.text)
        page = u.group(0)[:300] if u else ""
    eta, win = _apple_eta(msg.text, msg.date) if st in ("ordered", "in_transit", "out_for_delivery") else ("", "")
    ref_c, ref_t, ref_url = _apple_carrier(msg) if st != "ordered" else ("", "", "")
    return [Finding(carrier="applestore", tracking=order, status=st, shop="Apple Store", order_number=order, eta=eta, eta_window=win,
                    delivered_at=datetime.fromtimestamp(msg.date, TZ).isoformat(timespec="seconds") if st == "delivered" and msg.date else "",
                    tracking_url=ref_url, shop_url=page, items=_apple_items(msg.text), ref_carrier=ref_c, ref_tracking=ref_t,
                    event_time=msg.date, message_id=msg.message_id, sender_domain=msg.from_domain,
                    subject_kind="Apple Store: " + st, via=["apple-store"])]


def parse(msg, catalog=None):
    """catalog: {codice: nome} del catalogo Parcel per il riconoscimento generico (facoltativo)."""
    if OWN_MAIL.search(msg.text or "") or (msg.from_name or "").strip() == "Spedizioni di casa":
        return []   # 3.59.0: le email che manda iCloud Control stesso («Spedizione in arrivo: …») non sono spedizioni nuove
    if AMAZON_PICKUP_FROM.match(msg.from_addr or ""):
        return parse_amazon_pickup(msg)
    if C.APPLE_STORE_FROM.search(msg.from_addr or ""):   # mai come «inoltro» generico: farebbe un secondo ordine in Wallet
        return parse_apple(msg)
    if C.AMAZON.search(msg.from_domain) or (C.AMAZON_TEXT.search(msg.text[:800]) and not re.search(r"vinted", msg.text[:300], re.I)):
        return []
    hint = _carrier_hint(msg)
    is_fw = any(msg.from_domain == d or msg.from_domain.endswith("." + d) for d in C.FORWARDERS)
    # 3.59.0: negozio che non è un inoltro noto ma nomina il corriere e dà il numero di tracking nel testo (Mimeo Photos:
    # «Carrier: FedEx … Tracking number: …»). Si tiene solo un numero nel formato di quel corriere, come per gli inoltri.
    shop_mail = not hint and not is_fw and bool(re.search(r"tracking|tracciamento|spedizione|shipment|shipping", msg.text, re.I))
    if not hint and not is_fw and not shop_mail:
        return []
    if hint:
        codes = [hint]
    else:   # negozio o inoltro: corrieri citati per nome o con un link ufficiale nel messaggio
        hosts = {(urlparse(h).hostname or "").lower() for h, _ in msg.links if h.startswith("http")}
        codes = [c for c, v in C.CARRIERS.items()
                 if any(re.search(n, msg.text) for n in v["names"])
                 or any(x == h or x.endswith("." + h) for x in hosts for h in v["link_hosts"])]
    st = status_of(msg.subject, msg.text)
    direction = "out" if OUT.search(msg.subject) or OUT.search(msg.text[:600]) else "in"
    shop = shop_of(msg.text, msg.subject)
    if re.search(r"\bamazon\b", shop, re.I):   # Amazon consegnato da altri corrieri (es. Poste «da Amazon»)
        return []
    if not shop and "vinted" in msg.from_domain:
        shop = "Vinted"
    if not shop and (is_fw or shop_mail) and not hint:
        shop = _clean_shop(msg.from_name)
    eta, win = eta_of(msg.text)
    qr = qr_of(msg) if st == "available_for_pickup" else ("", {})
    out = []
    for code in codes:
        for n in _numbers(code, msg.text, msg.links):
            out.append(Finding(
                carrier=code, tracking=n, status=st or "unknown", direction=direction, shop=shop,
                order_number=order_of(msg.text, msg.subject), eta=eta, eta_window=win,
                delivered_at=delivered_of(msg.text) if st == "delivered" else "",
                tracking_url=_official_link(code, n, msg.links),
                pickup_note=pickup_of(msg.text) if st == "available_for_pickup" else "",
                pickup_until=pickup_until_of(msg.text, msg.date) if st == "available_for_pickup" else "",
                pickup_code=pickup_code_of(msg.text, msg.subject) if st == "available_for_pickup" else "",
                qr_text=qr[0] if st == "available_for_pickup" else "",
                qr_image=qr[1] if st == "available_for_pickup" else {},
                event_time=msg.date, message_id=msg.message_id, sender_domain=msg.from_domain,
                subject_kind=re.sub(r"[\d#]+", "#", msg.subject)[:60], via=["forward"] if is_fw else ["shop"] if shop_mail else []))
    if not out and catalog and is_fw:   # generico: un corriere del catalogo Parcel citato per nome + un numero plausibile
        for code, name in catalog.items():
            if code in C.CARRIERS or len(name) < 3:
                continue
            if re.search(r"\b" + re.escape(name) + r"\b", msg.text):
                m = re.search(r"(?:tracking|tracciamento|spedizione|lettera di vettura|n\.|numero)\D{0,25}\b([0-9A-Z]{10,30})\b", msg.text, re.I)
                if m and re.search(r"\d{6}", m.group(1)):
                    out.append(Finding(carrier=code, tracking=m.group(1).upper(), status=st or "unknown", direction=direction,
                                       shop=shop, order_number=order_of(msg.text, msg.subject), event_time=msg.date,
                                       message_id=msg.message_id, sender_domain=msg.from_domain,
                                       subject_kind=re.sub(r"[\d#]+", "#", msg.subject)[:60], via=["generic"]))
                    break
    return out
