"""Controllo di order.json secondo la documentazione Apple (chiavi obbligatorie, valori ammessi, formati).

Non sostituisce Wallet: serve a fermare prima della firma gli errori elencati in «Troubleshoot issues» di
«Building a distributable order package». Valori ammessi copiati dalla documentazione del 30/11/2026.
"""
import re

ORDER_STATUS = {"open", "completed", "cancelled"}
SHIPPING_STATUS = {"open", "processing", "onTheWay", "outForDelivery", "delivered", "shipped", "issue", "cancelled"}
PICKUP_STATUS = {"open", "processing", "readyForPickup", "pickedUp", "issue", "cancelled"}
SHIPPING_TYPE = {"shipping", "delivery"}
CHANGE_NOTIFICATIONS = {"enabled", "disabledIfAppInstalled"}

ORDER_REQUIRED = ("createdAt", "merchant", "orderIdentifier", "orderManagementURL", "orderType", "orderTypeIdentifier",
                  "status", "schemaVersion", "updatedAt")
MERCHANT_REQUIRED = ("displayName", "merchantIdentifier", "url")
PROVIDER_REQUIRED = ("displayName", "trackingLogoNameDarkColorScheme", "trackingLogoNameLightColorScheme", "url")
SHIPPING_REQUIRED = ("fulfillmentIdentifier", "fulfillmentType", "status")
PICKUP_REQUIRED = ("displayName", "fulfillmentIdentifier", "fulfillmentType", "status")
LINEITEM_REQUIRED = ("quantity", "title")

RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
ISO_DURATION = re.compile(r"^P(?!$)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?$")
DATE_KEYS = {"createdAt", "updatedAt", "deliveredAt", "estimatedDeliveryAt", "shippedAt", "pickedUpAt", "pickupAt"}
URL_KEYS = {"orderManagementURL", "url", "trackingURL", "contactURL", "webServiceURL", "businessChatURL"}


def _req(obj, keys, where, errs):
    for k in keys:
        if k not in obj or obj[k] in (None, ""):
            errs.append(f"{where}: manca «{k}»")


def _formats(obj, where, errs):
    for k, v in obj.items():
        if k in DATE_KEYS and not (isinstance(v, str) and RFC3339.match(v)):
            errs.append(f"{where}.{k}: data non in formato RFC 3339 ({v!r})")
        if k in URL_KEYS and not (isinstance(v, str) and re.match(r"^https?://[^\s]+$", v)):
            errs.append(f"{where}.{k}: URL non valido ({v!r})")
        if k in ("estimatedDeliveryWindowDuration", "pickupWindowDuration") and not (isinstance(v, str) and ISO_DURATION.match(v)):
            errs.append(f"{where}.{k}: durata non ISO 8601 ({v!r})")


def validate(order, images=()):
    """Elenco degli errori (vuoto = valido). images: nomi base delle immagini presenti nel pacchetto (senza @2x/.png)."""
    errs = []
    if not isinstance(order, dict):
        return ["order.json non è un oggetto"]
    _req(order, ORDER_REQUIRED, "order", errs)
    _formats(order, "order", errs)
    if order.get("orderType") not in (None, "ecommerce"):
        errs.append("order.orderType: l'unico valore ammesso è «ecommerce»")
    if order.get("schemaVersion") not in (None, 1):
        errs.append("order.schemaVersion: deve essere 1")
    if order.get("status") and order["status"] not in ORDER_STATUS:
        errs.append(f"order.status: {order['status']!r} non ammesso")
    if order.get("changeNotifications") and order["changeNotifications"] not in CHANGE_NOTIFICATIONS:
        errs.append("order.changeNotifications: valore non ammesso")
    if "webServiceURL" in order:
        if not str(order["webServiceURL"]).lower().startswith("https://"):
            errs.append("order.webServiceURL: deve iniziare con https://")
        if not order.get("authenticationToken"):
            errs.append("order.authenticationToken: obbligatorio se c'è webServiceURL")
        elif len(order["authenticationToken"]) < 16:
            errs.append("order.authenticationToken: troppo corto (almeno 16 caratteri)")
    if order.get("createdAt") and order.get("updatedAt") and RFC3339.match(order["createdAt"]) and RFC3339.match(order["updatedAt"]):
        from datetime import datetime
        p = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
        if p(order["updatedAt"]) < p(order["createdAt"]):
            errs.append("order.updatedAt precede createdAt")
    m = order.get("merchant")
    if isinstance(m, dict):
        _req(m, MERCHANT_REQUIRED, "merchant", errs); _formats(m, "merchant", errs)
        if m.get("logo") and m["logo"] not in images:
            errs.append(f"merchant.logo: immagine «{m['logo']}» assente dal pacchetto")
    elif m is not None:
        errs.append("merchant: deve essere un oggetto")
    op = order.get("orderProvider")
    if op is not None:
        _req(op, PROVIDER_REQUIRED, "orderProvider", errs); _formats(op, "orderProvider", errs)
        for k in ("trackingLogoNameDarkColorScheme", "trackingLogoNameLightColorScheme"):
            if op.get(k) and op[k] not in images:
                errs.append(f"orderProvider.{k}: immagine «{op[k]}» assente dal pacchetto")
    for i, li in enumerate(order.get("lineItems") or []):
        _req(li, LINEITEM_REQUIRED, f"lineItems[{i}]", errs)
        if li.get("image") and li["image"] not in images:
            errs.append(f"lineItems[{i}].image: immagine assente")
    seen = set()
    for i, f in enumerate(order.get("fulfillments") or []):
        w = f"fulfillments[{i}]"
        t = f.get("fulfillmentType")
        if t == "shipping":
            _req(f, SHIPPING_REQUIRED, w, errs)
            if f.get("status") and f["status"] not in SHIPPING_STATUS:
                errs.append(f"{w}.status: {f['status']!r} non ammesso per shipping")
            if f.get("shippingType") and f["shippingType"] not in SHIPPING_TYPE:
                errs.append(f"{w}.shippingType: valore non ammesso")
        elif t == "pickup":
            _req(f, PICKUP_REQUIRED, w, errs)
            b = f.get("barcode")
            if b is not None:
                _req(b, ("format", "message", "messageEncoding"), w + ".barcode", errs)
                if b.get("format") not in ("qr", "pdf417", "aztec", "code128"):
                    errs.append(f"{w}.barcode.format: valore non ammesso")
            if f.get("status") and f["status"] not in PICKUP_STATUS:
                errs.append(f"{w}.status: {f['status']!r} non ammesso per pickup")
        else:
            errs.append(f"{w}.fulfillmentType: deve essere «shipping» o «pickup»")
        _formats(f, w, errs)
        fid = f.get("fulfillmentIdentifier")
        if fid in seen:
            errs.append(f"{w}.fulfillmentIdentifier duplicato")
        seen.add(fid)
    return errs
