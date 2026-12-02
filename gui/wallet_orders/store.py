"""SQLite (WAL) del PoC: spedizioni di prova, ordini Wallet, registrazioni dei dispositivi, log di Wallet.

Tabelle (sottoinsieme del modello della specifica §8): shipments, wallet_orders, wallet_registrations, wallet_logs.
Il token di autenticazione per ordine è casuale (secrets.token_urlsafe(32)); il push token del dispositivo sta solo qui.
updated_at è monotono per costruzione (max(adesso, precedente + 1 s)), come chiede Order.updatedAt.
"""
import json, os, secrets, sqlite3, threading, time

SCHEMA = """
create table if not exists shipments(
  id integer primary key, person text not null, carrier text not null, carrier_name text not null, tracking text not null,
  tracking_norm text not null, shop_name text, shop_url text, order_number text, tracking_url text, status text not null,
  status_text text, eta text, delivered_at real, data text, created_at real not null, updated_at real not null,
  unique(person, carrier, tracking_norm));
create table if not exists wallet_orders(
  order_identifier text primary key, shipment_id integer not null references shipments(id), auth_token text not null,
  created_at real not null, updated_at real not null, package blob, package_updated real, generated integer default 0);
create table if not exists wallet_registrations(
  device_id text not null, order_type_id text not null, order_identifier text not null, push_token text not null,
  created_at real not null, primary key(device_id, order_type_id, order_identifier));
create table if not exists wallet_logs(id integer primary key, at real not null, message text not null);
create table if not exists tracking_events(
  id integer primary key, shipment_id integer not null references shipments(id) on delete cascade, t text not null,
  place text, text text not null, status text, source text not null, unique(shipment_id, t, text));
"""


# campi senza colonna propria (in shipments.data): niente testo delle email, solo ciò che serve a Wallet e alla dashboard
DATA_KEYS = ("items", "source_note", "shipped_at", "eta_window", "direction", "pickup_note", "first_seen", "last_update",
             "events", "source", "tracking_display", "pickup_until", "carrier_last", "dest", "pickup_code", "qr_text", "qr_image", "wallet_closed",
             "ref_carrier", "ref_tracking", "ref_carrier_name")


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        c = self.conn()
        c.executescript(SCHEMA)
        c.commit(); c.close()

    def conn(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("pragma journal_mode=wal")
        c.execute("pragma foreign_keys=on")
        return c

    @staticmethod
    def _next_ts(prev):
        # almeno 1 s in più: Last-Modified/If-Modified-Since lavorano a secondi interi
        now = float(int(time.time()))
        return now if prev is None else max(now, float(int(prev)) + 1.0)

    # ---- spedizioni + ordini
    def upsert_shipment(self, person, carrier, carrier_name, tracking, **kw):
        from .model import normalize_tracking, order_identifier
        norm = normalize_tracking(tracking)
        with self._lock:
            c = self.conn()
            try:
                row = c.execute("select * from shipments where person=? and carrier=? and tracking_norm=?",
                                (person, carrier, norm)).fetchone()
                fields = {k: kw.get(k) for k in ("shop_name", "shop_url", "order_number", "tracking_url", "status",
                                                 "status_text", "eta", "delivered_at")}
                fields["status"] = fields["status"] or (row["status"] if row else "detected")
                old = json.loads(row["data"] or "{}") if row else {}
                old.update({k: v for k, v in kw.items() if k in DATA_KEYS and v is not None})
                data = json.dumps(old, ensure_ascii=False)
                if row and all((fields[k] is None or fields[k] == row[k]) for k in fields) and data == (row["data"] or "{}"):
                    # niente di nuovo: nessun aggiornamento della data (altrimenti Wallet riceverebbe push inutili)
                    from .model import order_identifier as _oid
                    return _oid(person, carrier, tracking)
                if row:
                    upd = self._next_ts(row["updated_at"])
                    sets = ", ".join(f"{k}=coalesce(?, {k})" for k in fields)
                    c.execute(f"update shipments set {sets}, data=?, updated_at=? where id=?",
                              (*fields.values(), data, upd, row["id"]))
                    sid = row["id"]
                else:
                    now = float(int(time.time()))
                    cur = c.execute("insert into shipments(person, carrier, carrier_name, tracking, tracking_norm, shop_name, shop_url, "
                                    "order_number, tracking_url, status, status_text, eta, delivered_at, data, created_at, updated_at) "
                                    "values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (person, carrier, carrier_name, tracking, norm, *fields.values(), data, now, now))
                    sid = cur.lastrowid
                oid = order_identifier(person, carrier, tracking)
                o = c.execute("select * from wallet_orders where order_identifier=?", (oid,)).fetchone()
                sh = c.execute("select * from shipments where id=?", (sid,)).fetchone()
                if not o:
                    c.execute("insert into wallet_orders(order_identifier, shipment_id, auth_token, created_at, updated_at) values (?,?,?,?,?)",
                              (oid, sid, secrets.token_urlsafe(32), sh["created_at"], sh["created_at"]))
                else:
                    c.execute("update wallet_orders set updated_at=? where order_identifier=?",
                              (max(sh["updated_at"], self._next_ts(o["updated_at"]) if row else o["updated_at"]), oid))
                c.commit()
                return oid
            finally:
                c.close()

    def order(self, oid):
        c = self.conn()
        try:
            r = c.execute("select o.*, s.person, s.carrier, s.carrier_name, s.tracking, s.shop_name, s.shop_url, s.order_number, "
                          "s.tracking_url, s.status, s.status_text, s.eta, s.delivered_at, s.data from wallet_orders o "
                          "join shipments s on s.id=o.shipment_id where o.order_identifier=?", (oid,)).fetchone()
            if not r:
                return None
            d = dict(r)
            d.update(json.loads(d.pop("data") or "{}"))
            d["order_identifier"] = oid
            return d
        finally:
            c.close()

    def save_package(self, oid, pkg, version):
        """version: updated_at dell'ordine per cui il pacchetto è stato costruito."""
        c = self.conn()
        try:
            c.execute("update wallet_orders set package=?, package_updated=?, generated=generated+1 where order_identifier=?",
                      (pkg, version, oid))
            c.commit()
        finally:
            c.close()

    # ---- registrazioni (web service Apple)
    def register(self, device, otid, oid, push_token):
        """True se nuova (201), False se c'era già (200)."""
        c = self.conn()
        try:
            r = c.execute("select push_token from wallet_registrations where device_id=? and order_type_id=? and order_identifier=?",
                          (device, otid, oid)).fetchone()
            if r:
                if r["push_token"] != push_token:
                    c.execute("update wallet_registrations set push_token=? where device_id=? and order_type_id=? and order_identifier=?",
                              (push_token, device, otid, oid)); c.commit()
                return False
            c.execute("insert into wallet_registrations values (?,?,?,?,?)", (device, otid, oid, push_token, time.time()))
            c.commit()
            return True
        finally:
            c.close()

    def unregister(self, device, otid, oid):
        c = self.conn()
        try:
            c.execute("delete from wallet_registrations where device_id=? and order_type_id=? and order_identifier=?", (device, otid, oid))
            c.commit()
        finally:
            c.close()

    def registrations_for_device(self, device, otid, since=None):
        c = self.conn()
        try:
            q = ("select o.order_identifier, o.updated_at from wallet_registrations r join wallet_orders o "
                 "on o.order_identifier=r.order_identifier where r.device_id=? and r.order_type_id=?")
            args = [device, otid]
            if since is not None:
                q += " and o.updated_at > ?"; args.append(since)
            return [dict(x) for x in c.execute(q, args)]
        finally:
            c.close()

    def push_tokens(self, oid):
        c = self.conn()
        try:
            return [r["push_token"] for r in c.execute("select distinct push_token from wallet_registrations where order_identifier=?", (oid,))]
        finally:
            c.close()

    def registrations(self, oid):
        c = self.conn()
        try:
            return [dict(r) for r in c.execute("select device_id, order_type_id, created_at from wallet_registrations where order_identifier=?", (oid,))]
        finally:
            c.close()

    LOG_KEEP = 1000   # 0.4.3: POST /v1/log è pubblico e senza token (come vuole Apple): si tengono solo gli ultimi messaggi

    def log(self, messages):
        c = self.conn()
        try:
            for m in messages[:50]:
                c.execute("insert into wallet_logs(at, message) values (?, ?)", (time.time(), str(m)[:1000]))
            c.execute("delete from wallet_logs where id <= (select max(id) from wallet_logs) - ?", (self.LOG_KEEP,))
            c.commit()
        finally:
            c.close()

    def known(self, person, carrier, tracking):
        """La spedizione è già nel database (quindi forse già proposta o in Wallet)?"""
        from .model import normalize_tracking
        c = self.conn()
        try:
            return c.execute("select 1 from shipments where person=? and carrier=? and tracking_norm=?",
                             (person, carrier, normalize_tracking(tracking))).fetchone() is not None
        finally:
            c.close()

    def shipments(self, person=None):
        c = self.conn()
        try:
            q = "select s.*, o.order_identifier, o.generated from shipments s left join wallet_orders o on o.shipment_id=s.id"
            rows = c.execute(q + (" where s.person=?" if person else "") + " order by s.updated_at desc", (person,) if person else ()).fetchall()
            out = []
            for r in rows:
                d = dict(r); d.update(json.loads(d.pop("data") or "{}")); out.append(d)
            return out
        finally:
            c.close()

    def add_events(self, shipment_id, events, source):
        """Eventi del corriere (dedup per data+testo). Ritorna quanti erano nuovi."""
        c = self.conn()
        try:
            n = 0
            for e in events:
                cur = c.execute("insert or ignore into tracking_events(shipment_id, t, place, text, status, source) values (?,?,?,?,?,?)",
                                (shipment_id, e["t"], e.get("place") or "", e["text"][:500], e.get("status"), source))
                n += cur.rowcount
            c.commit()
            return n
        finally:
            c.close()

    def events(self, shipment_id):
        c = self.conn()
        try:
            return [dict(r) for r in c.execute("select t, place, text, status, source from tracking_events where shipment_id=? order by t desc, id desc", (shipment_id,))]
        finally:
            c.close()

    def set_data(self, shipment_id, **kw):
        """Campi di servizio in shipments.data (nome dato dall'utente, ultimo controllo del corriere, email inviata…)
        senza toccare updated_at."""
        c = self.conn()
        try:
            r = c.execute("select data from shipments where id=?", (shipment_id,)).fetchone()
            d = json.loads(r["data"] or "{}") if r else {}
            d.update(kw)
            c.execute("update shipments set data=? where id=?", (json.dumps(d, ensure_ascii=False), shipment_id))
            c.commit()
        finally:
            c.close()

    def delete_shipment(self, shipment_id):
        c = self.conn()
        try:
            c.execute("delete from wallet_registrations where order_identifier in (select order_identifier from wallet_orders where shipment_id=?)", (shipment_id,))
            c.execute("delete from wallet_orders where shipment_id=?", (shipment_id,))
            c.execute("delete from tracking_events where shipment_id=?", (shipment_id,))
            c.execute("delete from shipments where id=?", (shipment_id,))
            c.commit()
        finally:
            c.close()

    def logs(self, n=50):
        c = self.conn()
        try:
            return [dict(r) for r in c.execute("select at, message from wallet_logs order by id desc limit ?", (n,))]
        finally:
            c.close()
