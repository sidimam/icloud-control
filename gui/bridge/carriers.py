"""Corrieri: codici uguali a quelli di Parcel (api.parcel.app/external/supported_carriers.json), così una spedizione
trovata nella posta si può passare tale e quale all'API ufficiale di Parcel.

Qui ci sono solo i corrieri con un parser deterministico (formati visti nelle email reali di famiglia, novembre 2026).
Tutti gli altri del catalogo Parcel (310 al 30/11/2026) li riconosce il parser generico per nome (vedi parcel.py):
il catalogo si legge da Parcel quando serve e resta in cache in data/, non viene copiato nel repository.
"""
import re

# code: nome, domini dei mittenti, espressioni del tracking (gruppo 1 = numero; per GLS gruppi 1+2), link ufficiali
CARRIERS = {
    "glsit": {
        "name": "GLS", "domains": ("gls-italy.com", "gls-rtt.com", "gls-group.eu", "gls-group.com"),
        "names": (r"\bGLS\b",),
        "tracking": (r"\b(?:spedizione|Numero di spedizione|shipment)\s+([A-Z][A-Z0-9]) ?(\d{8,9})\b",
                     r"[?&]loc=([A-Z][A-Z0-9])&num=(\d{8,9})\b"),
        "link_hosts": ("gls-italy.com",),
    },
    "bartol": {
        "name": "BRT", "domains": ("brt.it", "mybrt.it", "spedizioni.brt.it"),
        "names": (r"\bBRT\b", r"\bBartolini\b"),
        "tracking": (r"BRT ?code:?\s*(\d{11,19})\b", r"\b(\d{11,19}) \(BRT Code\)", r"affidamento spedizione (\d{11,19})\b"),
        "link_hosts": ("mybrt.it", "brt.it"),
        "link_any": True,   # il link myBRT dell'email porta un codice, non il numero di spedizione
    },
    "it": {
        "name": "Poste Italiane", "domains": ("posteitaliane.it", "poste.it"),
        "names": (r"\bPoste Italiane\b", r"\bPoste Delivery\b", r"\bSDA\b"),
        "tracking": (r"\bspedizione\s+([0-9A-Z]{11,15})\b(?= (?:da|inviata|è|ha|$))", r"risultati-spedizioni/([0-9A-Z]{11,15})\b",
                     r"Codice spedizione\s+([0-9A-Z]{11,15})\b"),
        "link_hosts": ("poste.it",),
    },
    "inpostit": {
        "name": "InPost", "domains": ("inpost.it", "easypack24.net"),
        "names": (r"\bInPost\b",),
        "tracking": (r"Numero di tracciamento:?\s*(\d{18,26})\b",),
        "link_hosts": ("inpost.it",),
    },
    "ups": {
        "name": "UPS", "domains": ("ups.com",),
        "names": (r"\bUPS\b",),
        "tracking": (r"\b(1Z[0-9A-Z]{16})\b",),
        "link_hosts": ("ups.com",),
    },
    "dhl": {
        "name": "DHL", "domains": ("dhl.com", "dhl.it", "dhl.de"),
        "names": (r"\bDHL\b",),
        "tracking": (r"DHL Express N°\s*(\d{10})\b", r"Lettera di vettura n\.?\s*(\d{10})\b", r"[Ww]aybill(?: number)?:?\s*(\d{10})\b"),
        "link_hosts": ("dhl.com", "dhl.it"),
    },
    "fedex": {
        "name": "FedEx", "domains": ("fedex.com",), "names": (r"\bFedEx\b",),
        "tracking": (r"(?i:tracking|spedizione|tracciamento)\D{0,20}(\d{12}|\d{15})\b",), "link_hosts": ("fedex.com",),
    },
    "tntit": {
        "name": "TNT", "domains": ("tnt.it", "tnt.com"), "names": (r"\bTNT\b",),
        "tracking": (r"(?:consignment|spedizione|lettera di vettura)\D{0,20}([A-Z]{2}\d{9}[A-Z]{2}|\d{9})\b",), "link_hosts": ("tnt.com", "tnt.it"),
    },
    "dpditpcode": {
        "name": "DPD", "domains": ("dpd.com", "dpd.it"), "names": (r"\bDPD\b",),
        "tracking": (r"\b(0\d{13})\b",), "link_hosts": ("dpd.com",),
    },
    "vinted": {
        "name": "Vinted Go", "domains": ("vintedgo.com",), "names": (r"\bVinted Go\b",),
        "tracking": (r"\b(VG[0-9A-Z]{8,20})\b",), "link_hosts": ("vintedgo.com",),
    },
    # Amazon: solo i pacchi da ritirare a un punto (parsers.parse_amazon_pickup), mai riconosciuto per dominio o per nome.
    # Tracking = numero d'ordine + shipmentId del link «Traccia il pacco» (un ordine può avere più pacchi)
    "amzlit": {"name": "Amazon", "domains": (), "names": (), "tracking": (), "link_hosts": ()},
    # Apple Store (parsers.parse_apple, 2/12/2026): un ordine = numero d'ordine W…, dall'email «Stiamo elaborando il tuo
    # ordine» in poi; corriere e tracking dell'email di spedizione entrano nello STESSO ordine Wallet (ref_carrier/ref_tracking)
    "applestore": {"name": "Apple Store", "domains": (), "names": (), "tracking": (), "link_hosts": ()},
}
BARCODE_FORMAT = {"amzlit": "code128"}   # formato del codice dell'email, se non è un QR (Amazon: Code 128 col codice di ritiro)

# pagine pubbliche di tracking, nei formati che i corrieri stessi usano nelle loro email (mai inventati):
# GLS «Traccia la tua spedizione» = tracktraceuser/<sede>/<numero> (porta al track & trace pubblico, verificato il 30/11/2026)
TRACKING_URL = {
    "glsit": "https://www.gls-italy.com/tracktraceuser/{sede}/{num}",
    "it": "https://www.poste.it/cerca/index.html#/risultati-spedizioni/{n}",
    "ups": "https://www.ups.com/track?loc=it_IT&tracknum={n}",
}
# sito pubblico del corriere (ultima scelta per «Monitora» e per la pagina dell'ordine; mai indirizzi di casa dietro Access)
SITE = {"glsit": "https://www.gls-italy.com/", "bartol": "https://www.brt.it/", "it": "https://www.poste.it/",
        "inpostit": "https://inpost.it/", "ups": "https://www.ups.com/it/it", "dhl": "https://www.dhl.com/it-it/",
        "fedex": "https://www.fedex.com/it-it/", "tntit": "https://www.tnt.it/", "dpditpcode": "https://www.dpd.com/it/",
        "vinted": "https://vintedgo.com/", "amzlit": "https://www.amazon.it/gp/css/order-history",
        "applestore": "https://www.apple.com/it/shop/order/list"}
# link delle email che CAMBIANO la consegna (conferma punto di ritiro, personalizza): mai usarli come tracking
ACTION_LINK = re.compile(r"flexdelivery|bestshop|personaliz|conferma|reschedul|riprogramm|changedelivery|action=", re.I)


def tracking_url(code, number):
    n = normalize(code, number)
    fmt = TRACKING_URL.get(code)
    if not fmt:
        return ""
    if code == "glsit":
        return fmt.format(sede=n[:2], num=n[2:]) if len(n) >= 10 else ""
    return fmt.format(n=n)

# negozi che inoltrano o mandano avvisi di spedizione con il tracking dentro (corriere da riconoscere nel testo)
FORWARDERS = ("relay.vinted.com", "vinted.it", "sendcloud.com", "sendcloud.sc", "shopifyemail.com", "shop.app",
              "ovs-email.com", "umgstores.com", "orders.apple.com", "email.apple.com", "paccofacile.it", "email.mango")

# Amazon è già in Wallet da solo (richiesta di Simone del 30/11/2026): queste email non generano spedizioni, tranne i pacchi
# da ritirare (pickup-point@amazon.*), di cui Wallet non mostra il codice di ritiro (Simone, 30/11/2026 pomeriggio)
AMAZON = re.compile(r"(^|\.)amazon\.[a-z.]+$|(^|\.)amazon(ses)?\.com$|marketplace\.amazon\.")
APPLE_STORE_FROM = re.compile(r"@orders\.apple\.com$", re.I)   # your_order_IT@, shipping_notification_IT@ …
AMAZON_TEXT = re.compile(r"\bAMAZON EU\b|\bAmazon\.it\b|\bAmazon Logistics\b|\bda Amazon\b", re.I)


def normalize(code, number):
    return re.sub(r"[^0-9A-Z]", "", (number or "").upper())


def display(code, number):
    n = normalize(code, number)
    if code == "amzlit" and len(n) > 17 and n[:17].isdigit():   # si mostra il numero d'ordine Amazon
        return f"{n[:3]}-{n[3:10]}-{n[10:17]}"
    if code == "glsit" and len(n) >= 10 and n[:2].isalnum() and not n[:2].isdigit():
        return f"{n[:2]} {n[2:]}"
    return n
