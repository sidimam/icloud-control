"""Parcel come fonte facoltativa, solo con le API ufficiali documentate (parcelapp.net/help/api-*.html):

- catalogo dei corrieri: GET https://api.parcel.app/external/supported_carriers.json (pubblico, aggiornato ogni giorno)
- aggiunta: POST https://api.parcel.app/external/add-delivery/  — Premium, 20 richieste AL GIORNO (contano anche gli errori)
- lettura:  GET  https://api.parcel.app/external/deliveries/?filter_mode=active|recent — Premium, 20 richieste ALL'ORA,
  risposta in cache (non forza l'aggiornamento)
Intestazione `api-key` con la chiave generata su web.parcelapp.net, letta da un file 600 (mai in chat, nel repo o nei log).
Nessuna API privata della web app. Con Parcel tutti i 310 corrieri del catalogo hanno eventi veri del corriere.
"""
import json, os, time, urllib.request, urllib.error

BASE = "https://api.parcel.app/external/"
UA = "wallet-shipment-bridge"
# status_code di Parcel («Delivery Status Codes», api-view-deliveries.html, letto il 30/11/2026) → stati della specifica:
# 0 completata, 1 ferma (nessun aggiornamento da tempo), 2 in transito, 3 da ritirare, 4 in consegna, 5 non trovata,
# 6 tentativo di consegna fallito, 7 eccezione, 8 il corriere ha i dati ma non ancora il pacco
STATUS = {0: "delivered", 1: "unknown", 2: "in_transit", 3: "available_for_pickup", 4: "out_for_delivery",
          5: "unknown", 6: "exception", 7: "exception", 8: "label_created"}


def catalog(cache_path, max_age=86400, fetch=None):
    """{codice: nome}; dalla cache se recente. fetch: funzione per le prove (url → bytes)."""
    try:
        if time.time() - os.stat(cache_path).st_mtime < max_age:
            return {k: v.get("name", k) for k, v in json.load(open(cache_path)).items()}
    except (OSError, ValueError):
        pass
    get = fetch or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30).read())
    data = json.loads(get(BASE + "supported_carriers.json"))
    os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(data, f)
    return {k: v.get("name", k) for k, v in data.items()}


class Client:
    def __init__(self, key_file, budget_file, opener=None):
        self.key = open(key_file).read().strip()
        self.budget_file = budget_file
        self.open = opener or urllib.request.urlopen

    # ---- limiti: si contano qui le richieste, prima di farle
    def _budget(self, kind, limit, window):
        try:
            b = json.load(open(self.budget_file))
        except (OSError, ValueError):
            b = {}
        now = time.time()
        b[kind] = [t for t in b.get(kind, []) if now - t < window]
        if len(b[kind]) >= limit:
            return False
        b[kind].append(now)
        tmp = self.budget_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(b, f)
        os.replace(tmp, self.budget_file)
        return True

    def _req(self, path, body=None):
        req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"api-key": self.key, "User-Agent": UA, "Content-Type": "application/json"},
                                     method="POST" if body is not None else "GET")
        try:
            return json.loads(self.open(req, timeout=30).read() or b"{}")
        except urllib.error.HTTPError as e:
            return {"success": False, "error_message": f"HTTP {e.code}"}

    def add(self, tracking, carrier_code, description, postcode=None):
        if not self._budget("add", 20, 86400):
            return {"success": False, "error_message": "limite di 20 aggiunte al giorno raggiunto"}
        body = {"tracking_number": tracking, "carrier_code": carrier_code, "description": description[:100],
                "language": "it", "send_push_confirmation": False}
        if postcode:
            body["postcode"] = postcode
        return self._req("add-delivery/", body)

    def deliveries(self, mode="active"):
        if not self._budget("view", 20, 3600):
            return {"success": False, "error_message": "limite di 20 letture all'ora raggiunto"}
        return self._req(f"deliveries/?filter_mode={mode}")


def merge(shipments, deliveries):
    """Aggiunge a ogni spedizione della posta lo stato e gli eventi di Parcel (stesso corriere e tracking)."""
    idx = {(d.get("carrier_code"), "".join(ch for ch in str(d.get("tracking_number", "")).upper() if ch.isalnum())): d
           for d in deliveries or []}
    for s in shipments:
        d = idx.get((s["carrier"], s["tracking"]))
        if not d:
            continue
        st = STATUS.get(d.get("status_code"), "unknown")
        if st != "unknown":
            s["status"] = st
        s["parcel_events"] = [{"event": e.get("event"), "date": e.get("date"), "location": e.get("location")} for e in d.get("events", [])][:30]
        if d.get("date_expected") and st not in ("delivered",):
            s["eta_parcel"] = d.get("date_expected")
        s["source"] = "parcel"
    return shipments
