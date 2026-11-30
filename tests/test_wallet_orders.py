"""Prove automatiche del PoC Wallet Orders (python3 -m unittest discover -s tests).

Usano una CA e un certificato di PROVA generati al volo (Wallet non li accetta): verificano formato, firma, web service,
autenticazione, monotonia di updatedAt, link temporanei e la composizione della richiesta APNs, senza rete.
"""
import io, json, os, shutil, subprocess, sys, tempfile, time, unittest, zipfile
from email.utils import formatdate

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")   # bridge/ e wallet_orders/ stanno in gui/
POC = os.path.join(os.path.dirname(ROOT), "tools", "wallet-poc", "poc.py")
sys.path.insert(0, ROOT)
from wallet_orders import MIME_ORDER, apns, certs, model, package, png, validate  # noqa: E402
from wallet_orders.store import Store  # noqa: E402
from wallet_orders.webservice import WebService  # noqa: E402

OTID = "order.com.example.test"
CFG = {"orderTypeIdentifier": OTID, "merchantIdentifier": "merchant.com.example.test",
       "managementBaseURL": "https://example.invalid/spedizioni/", "webServiceURL": "https://example.invalid/",
       "merchantLogo": "logo"}


def wsgi(app, method, path, body=b"", headers=None):
    env = {"REQUEST_METHOD": method, "PATH_INFO": path.split("?")[0], "QUERY_STRING": path.split("?", 1)[1] if "?" in path else "",
           "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
    for k, v in (headers or {}).items():
        env["HTTP_" + k.upper().replace("-", "_")] = v
    out = {}
    def start(status, hdrs):
        out["status"] = int(status.split()[0]); out["headers"] = dict(hdrs)
    out["body"] = b"".join(app(env, start))
    return out


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wsb-test-")
        subprocess.run([sys.executable, POC, "test-certs", cls.tmp], check=True, capture_output=True)
        cls.signer = package.Signer(wwdr=f"{cls.tmp}/ca.pem", cert=f"{cls.tmp}/order.pem", key=f"{cls.tmp}/order.key")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.store = Store(os.path.join(self.tmp, f"db-{self._testMethodName}.sqlite"))
        self.oid = self.store.upsert_shipment("simone", "gls", "GLS", "TEST 0000-000001", shop_name="Negozio di prova",
                                              tracking_url="https://www.gls-italy.com/", status="in_transit")

    def build(self, oid):
        o = self.store.order(oid)
        return package.build(model.build_order(o, CFG), png.logo_set("logo"), self.signer)


class TestModelAndPackage(Base):
    def test_order_json_is_valid_and_signed(self):
        pkg = self.build(self.oid)
        order = package.verify(pkg, f"{self.tmp}/ca.pem")
        self.assertEqual(order["orderTypeIdentifier"], OTID)
        self.assertEqual(order["fulfillments"][0]["status"], "onTheWay")
        self.assertEqual(order["status"], "open")
        self.assertNotIn("estimatedDeliveryAt", order["fulfillments"][0])   # niente ETA inventate
        names = zipfile.ZipFile(io.BytesIO(pkg)).namelist()
        self.assertEqual(set(names), {"order.json", "manifest.json", "signature", "logo.png", "logo@2x.png", "logo@3x.png"})
        self.assertFalse(any("/" in n for n in names if n != "order.json"))   # niente cartella contenitore
        self.assertLess(len(pkg), package.MAX_SIZE)

    def test_tamper_is_detected(self):
        pkg = self.build(self.oid)
        z = zipfile.ZipFile(io.BytesIO(pkg)); buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as w:
            for n in z.namelist():
                w.writestr(n, z.read(n).replace(b"onTheWay", b"delivered") if n == "order.json" else z.read(n))
        with self.assertRaises(package.SignError):
            package.verify(buf.getvalue(), f"{self.tmp}/ca.pem")

    def test_status_mapping_covers_all_states(self):
        for st in model.STATES:
            o = model.build_order({**self.store.order(self.oid), "status": st, "delivered_at": time.time()}, CFG)
            self.assertEqual(validate.validate(o, {"logo"}), [], st)
        o = model.build_order({**self.store.order(self.oid), "status": "delivered", "delivered_at": time.time()}, CFG)
        self.assertEqual((o["status"], o["fulfillments"][0]["status"]), ("open", "delivered"))   # una settimana in vista
        o = model.build_order({**self.store.order(self.oid), "status": "delivered", "delivered_at": time.time(), "wallet_closed": True}, CFG)
        self.assertEqual(o["status"], "completed")
        self.assertIn("deliveredAt", o["fulfillments"][0])

    def test_validator_catches_errors(self):
        o = model.build_order(self.store.order(self.oid), CFG)
        bad = {**o, "orderType": "food", "status": "shipped", "webServiceURL": "http://x/", "updatedAt": "ieri"}
        errs = " ".join(validate.validate(bad, {"logo"}))
        for frag in ("orderType", "order.status", "https://", "RFC 3339"):
            self.assertIn(frag, errs)
        self.assertIn("immagine", " ".join(validate.validate(o, set())))
        with self.assertRaises(ValueError):
            package.build(bad, png.logo_set("logo"), self.signer)

    def test_stable_identifier_and_dedup(self):
        again = self.store.upsert_shipment("simone", "gls", "GLS", "test0000000001", status="out_for_delivery")
        self.assertEqual(again, self.oid)   # stesso tracking normalizzato → stesso ordine
        other = self.store.upsert_shipment("daniela", "gls", "GLS", "TEST0000000001")
        self.assertNotEqual(other, self.oid)   # persone isolate
        c = self.store.conn(); n = c.execute("select count(*) from shipments").fetchone()[0]; c.close()
        self.assertEqual(n, 2)

    def test_updated_at_monotonic(self):
        before = self.store.order(self.oid)["updated_at"]
        self.store.upsert_shipment("simone", "gls", "GLS", "TEST0000000001", status="delivered", delivered_at=time.time())
        after = self.store.order(self.oid)["updated_at"]
        self.assertGreaterEqual(after - before, 1.0)
        o = model.build_order(self.store.order(self.oid), CFG)
        self.assertGreater(o["updatedAt"], o["createdAt"])

    def test_cert_diagnostics(self):
        probs, d = certs.check(f"{self.tmp}/order.pem", OTID, "TEAMTEST01", f"{self.tmp}/ca.pem")
        self.assertEqual(probs, [])
        self.assertEqual(d["uid"], OTID)
        probs, _ = certs.check(f"{self.tmp}/order.pem", "order.com.altro", "TEAMOTHER1")   # tipo e team diversi: 2 problemi
        self.assertEqual(len(probs), 2)


class TestWebService(Base):
    def setUp(self):
        super().setUp()
        self.ws = WebService(self.store, {"orderTypeIdentifier": OTID, "download_secret": "s3cret"}, self.build)
        self.auth = {"Authorization": "AppleOrder " + self.store.order(self.oid)["auth_token"]}
        self.reg = f"/v1/devices/dev123/registrations/{OTID}/{self.oid}"

    def test_register_flow(self):
        body = json.dumps({"pushToken": "ab" * 32}).encode()
        self.assertEqual(wsgi(self.ws, "POST", self.reg, body)["status"], 401)   # senza token
        self.assertEqual(wsgi(self.ws, "POST", self.reg, body, {"Authorization": "AppleOrder sbagliato"})["status"], 401)
        self.assertEqual(wsgi(self.ws, "POST", self.reg, body, self.auth)["status"], 201)
        self.assertEqual(wsgi(self.ws, "POST", self.reg, body, self.auth)["status"], 200)   # già registrato
        r = wsgi(self.ws, "GET", f"/v1/devices/dev123/registrations/{OTID}")
        self.assertEqual(r["status"], 200)
        d = json.loads(r["body"])
        self.assertEqual(d["orderIdentifiers"], [self.oid])
        r2 = wsgi(self.ws, "GET", f"/v1/devices/dev123/registrations/{OTID}?ordersModifiedSince={d['lastModified']}")
        self.assertEqual(r2["status"], 204)   # niente di nuovo
        self.store.upsert_shipment("simone", "gls", "GLS", "TEST0000000001", status="delivered", delivered_at=time.time())
        r3 = wsgi(self.ws, "GET", f"/v1/devices/dev123/registrations/{OTID}?ordersModifiedSince={d['lastModified']}")
        self.assertEqual(json.loads(r3["body"])["orderIdentifiers"], [self.oid])
        self.assertEqual(self.store.push_tokens(self.oid), ["ab" * 32])
        self.assertEqual(wsgi(self.ws, "DELETE", self.reg, headers=self.auth)["status"], 200)
        self.assertEqual(wsgi(self.ws, "GET", f"/v1/devices/dev123/registrations/{OTID}")["status"], 204)

    def test_wrong_order_type_or_token_of_other_order(self):
        other = self.store.upsert_shipment("daniela", "brt", "BRT", "BRT0001")
        bad = f"/v1/devices/dev123/registrations/{OTID}/{other}"
        self.assertEqual(wsgi(self.ws, "POST", bad, b'{"pushToken":"abcdabcdabcdabcd"}', self.auth)["status"], 401)
        self.assertEqual(wsgi(self.ws, "GET", f"/v1/orders/order.com.altro/{self.oid}", headers=self.auth)["status"], 401)
        self.assertEqual(wsgi(self.ws, "POST", self.reg, b'{"pushToken":"<script>"}', self.auth)["status"], 400)

    def test_get_order_and_caching(self):
        r = wsgi(self.ws, "GET", f"/v1/orders/{OTID}/{self.oid}", headers=self.auth)
        self.assertEqual(r["status"], 200)
        self.assertEqual(r["headers"]["Content-Type"], MIME_ORDER)
        package.verify(r["body"], f"{self.tmp}/ca.pem")
        lm = r["headers"]["Last-Modified"]
        r2 = wsgi(self.ws, "GET", f"/v1/orders/{OTID}/{self.oid}", headers={**self.auth, "If-Modified-Since": lm})
        self.assertEqual(r2["status"], 304)
        self.store.upsert_shipment("simone", "gls", "GLS", "TEST0000000001", status="delivered", delivered_at=time.time())
        r3 = wsgi(self.ws, "GET", f"/v1/orders/{OTID}/{self.oid}", headers={**self.auth, "If-Modified-Since": lm})
        self.assertEqual(r3["status"], 200)
        o = package.verify(r3["body"], f"{self.tmp}/ca.pem")
        self.assertEqual(o["fulfillments"][0]["status"], "delivered")
        self.assertEqual(self.store.order(self.oid)["generated"], 2)   # un pacchetto per versione, poi dalla cache

    def test_update_in_same_second_is_not_hidden(self):
        # regressione della prova HTTP del 30/11: pacchetto costruito e ordine aggiornato nello stesso secondo
        wsgi(self.ws, "GET", f"/v1/orders/{OTID}/{self.oid}", headers=self.auth)
        self.store.upsert_shipment("simone", "gls", "GLS", "TEST0000000001", status="delivered", delivered_at=time.time())
        r = wsgi(self.ws, "GET", f"/v1/orders/{OTID}/{self.oid}", headers=self.auth)
        self.assertEqual(package.verify(r["body"], f"{self.tmp}/ca.pem")["fulfillments"][0]["status"], "delivered")

    def test_proposals_page(self):
        # in arrivo e non consegnata → proposta; consegnata, in uscita o vecchia → no; link di un'altra persona → niente
        self.store.upsert_shipment("simone", "bartol", "BRT", "99912345678901", shop_name="Venditrice <finta>",
                                   status="available_for_pickup", pickup_note="BRT-fermopoint Bar — fino al 05/12",
                                   direction="in", last_update=time.time())
        self.store.upsert_shipment("simone", "ups", "UPS", "1Z999AA10123456784", status="delivered", direction="in", last_update=time.time())
        self.store.upsert_shipment("simone", "inpostit", "InPost", "39900000000000000000000001", status="in_transit",
                                   direction="out", last_update=time.time())
        self.store.upsert_shipment("simone", "it", "Poste", "1AB2CDEFGH9JK", status="in_transit", direction="in",
                                   last_update=time.time() - 40 * 86400)
        r = wsgi(self.ws, "GET", "/poc/proposals/" + self.ws.page_token("simone"))
        page = r["body"].decode()
        self.assertEqual(r["status"], 200)
        self.assertIn("99912345678901", page); self.assertIn("TEST 0000-000001", page)
        self.assertIn("Venditrice &lt;finta&gt;", page)   # testo dalle email sempre con escape
        for absent in ("1Z999AA10123456784", "39900000000000000000000001", "1AB2CDEFGH9JK"):
            self.assertNotIn(absent, page)
        self.assertEqual(page.count("Aggiungi a Wallet"), 2)
        other = wsgi(self.ws, "GET", "/poc/proposals/" + self.ws.page_token("daniela"))["body"].decode()
        self.assertNotIn("99912345678901", other)
        bad = self.ws.page_token("simone")[:-3] + "AAA"
        self.assertEqual(wsgi(self.ws, "GET", "/poc/proposals/" + bad)["status"], 404)
        # il pacco in giacenza diventa un ritiro in Wallet, con il QR dell'email e il PIN
        self.store.upsert_shipment("simone", "bartol", "BRT", "99912345678901", pickup_code="123456", qr_text="XX:3.00;111;123456")
        o = model.build_order(self.store.order(model.order_identifier("simone", "bartol", "99912345678901")), CFG)
        f = o["fulfillments"][0]
        self.assertEqual((f["fulfillmentType"], f["status"]), ("pickup", "readyForPickup"))
        self.assertEqual(f["barcode"], {"format": "qr", "message": "XX:3.00;111;123456", "messageEncoding": "iso-8859-1", "altText": "PIN 123456"})
        self.assertIn("PIN 123456", f["notes"])
        self.assertEqual(validate.validate(o, {"logo"}), [])
        bad = {**o, "fulfillments": [{**f, "barcode": {"format": "jpeg", "message": "x"}}]}
        self.assertTrue(validate.validate(bad, {"logo"}))
        # Amazon da ritirare: lo stesso Code 128 dell'email (contiene il codice di ritiro), numero d'ordine come tracking
        self.store.upsert_shipment("simone", "amzlit", "Amazon", "9991234567765432TABCD1234", status="available_for_pickup",
                                   shop_name="Amazon", order_number="999-1234567-7654321", pickup_code="AB12CD", qr_text="AB12CD",
                                   tracking_display="999-1234567-7654321", pickup_note="PuntoPoste FINTO — sabato: 08:00 - 13:00")
        o = model.build_order(self.store.order(model.order_identifier("simone", "amzlit", "9991234567765432TABCD1234")), CFG)
        f = o["fulfillments"][0]
        self.assertEqual(f["barcode"], {"format": "code128", "message": "AB12CD", "messageEncoding": "iso-8859-1", "altText": "PIN AB12CD"})
        self.assertEqual((f["displayName"], o["orderNumber"], o["merchant"]["displayName"]), ("PuntoPoste FINTO", "999-1234567-7654321", "Amazon"))
        self.assertIn("Amazon 999-1234567-7654321", f["notes"])
        self.assertEqual(validate.validate(o, {"logo"}), [])

    def test_log_endpoint(self):
        r = wsgi(self.ws, "POST", "/v1/log", json.dumps({"logs": ["errore di prova"]}).encode())
        self.assertEqual(r["status"], 200)
        self.assertEqual(self.store.logs(1)[0]["message"], "errore di prova")
        self.assertEqual(wsgi(self.ws, "POST", "/v1/log", b"non json")["status"], 200)
        self.assertTrue(self.store.logs(1)[0]["message"].startswith("[corpo non riconosciuto] non json"))
        self.assertEqual(wsgi(self.ws, "POST", "/v1/log", b"", headers={"User-Agent": "walletd"})["status"], 200)
        self.assertIn("[corpo vuoto]", self.store.logs(1)[0]["message"])
        self.assertIn("walletd", self.store.logs(1)[0]["message"])
        self.assertEqual(wsgi(self.ws, "POST", "/v1/log", b"x" * (70 * 1024))["status"], 400)

    def test_chunked_body(self):
        # 0.5.1: Wallet attraverso il tunnel manda il corpo senza Content-Length; prima andava perso (log vuoti)
        def post(path, body, headers=None):
            env = {"REQUEST_METHOD": "POST", "PATH_INFO": path, "QUERY_STRING": "", "wsgi.input": io.BytesIO(body),
                   "wsgi.input_terminated": True}
            for k, v in (headers or {}).items():
                env["HTTP_" + k.upper().replace("-", "_")] = v
            out = {}
            self.ws(env, lambda st, h: out.update(status=int(st.split()[0])))
            return out["status"]
        self.assertEqual(post("/v1/log", json.dumps({"logs": ["arrivato a blocchi"]}).encode()), 200)
        self.assertEqual(self.store.logs(1)[0]["message"], "arrivato a blocchi")
        self.assertEqual(post("/v1/log", b"x" * (70 * 1024)), 400)
        # 0.5.3: dal tunnel il corpo arriva con la cornice dei blocchi: va tolta
        body = json.dumps({"logs": ["con cornice"]}).encode()
        framed = b"%x\r\n" % len(body) + body + b"\r\n0\r\n\r\n"
        self.assertEqual(wsgi(self.ws, "POST", "/v1/log", framed)["status"], 200)
        self.assertEqual(self.store.logs(1)[0]["message"], "con cornice")
        # la verifica periodica manda {"logs": []}: nessuna riga nuova
        n = len(self.store.logs(100))
        wsgi(self.ws, "POST", "/v1/log", b'{"logs":[]}')
        self.assertEqual(len(self.store.logs(100)), n)

    def test_log_is_capped(self):
        # 0.4.3: /v1/log è pubblico; chi lo bombarda non fa crescere il database oltre LOG_KEEP righe
        self.store.LOG_KEEP = 120
        for i in range(5):
            wsgi(self.ws, "POST", "/v1/log", json.dumps({"logs": [f"m{i}-{j}" for j in range(60)]}).encode())
        c = self.store.conn()
        try:
            n = c.execute("select count(*) from wallet_logs").fetchone()[0]
        finally:
            c.close()
        self.assertEqual(n, 120)
        self.assertEqual(self.store.logs(1)[0]["message"], "m4-49")   # al massimo 50 messaggi per richiesta, l'ultimo resta

    def test_temporary_download_link(self):
        tok = self.ws.download_token(self.oid, ttl=60)
        r = wsgi(self.ws, "GET", "/poc/download/" + tok)
        self.assertEqual((r["status"], r["headers"]["Content-Type"]), (200, MIME_ORDER))
        self.assertIn("attachment", r["headers"]["Content-Disposition"])
        self.assertEqual(wsgi(self.ws, "GET", "/poc/download/" + tok[:-2] + "xx")["status"], 404)
        expired = self.ws.download_token(self.oid, ttl=-1)
        self.assertEqual(wsgi(self.ws, "GET", "/poc/download/" + expired)["status"], 404)
        self.assertEqual(wsgi(self.ws, "GET", "/api/shipments")["status"], 404)   # niente API interne qui


class TestImportOnlyPending(unittest.TestCase):
    def test_import_skips_delivered_unless_known(self):
        d = tempfile.mkdtemp()
        cfgp = os.path.join(d, "c.json")
        json.dump({"orderTypeIdentifier": OTID, "merchantIdentifier": "m", "managementBaseURL": "https://x.invalid/",
                   "db": "db.sqlite", "download_secret_file": "k", "signer": {}, "apns": {}}, open(cfgp, "w"))
        now = time.time()
        sh = lambda tr, st, di="in": {"person": "Mario", "carrier": "glsit", "carrier_name": "GLS", "tracking": tr,
                                      "tracking_display": tr, "status": st, "direction": di, "last_update": now, "events": []}
        scan = os.path.join(d, "s.json")
        json.dump({"stats": {}, "shipments": [sh("ZZ11111111", "in_transit"), sh("ZZ22222222", "delivered"),
                                              sh("ZZ33333333", "in_transit", "out")]}, open(scan, "w"))
        run = lambda *a: subprocess.run([sys.executable, POC, "--config", cfgp, *a],
                                        capture_output=True, text=True, check=True).stdout
        self.assertIn("importate 1", run("import-scan", scan))
        st = Store(os.path.join(d, "db.sqlite"))
        self.assertEqual([s["tracking"] for s in st.shipments()], ["ZZ11111111"])
        # la stessa spedizione poi consegnata: si aggiorna (ultimo stato per Wallet), le altre consegnate restano fuori
        json.dump({"stats": {}, "shipments": [sh("ZZ11111111", "delivered"), sh("ZZ22222222", "delivered")]}, open(scan, "w"))
        self.assertIn("importate 1", run("import-scan", scan))
        self.assertEqual([(s["tracking"], s["status"]) for s in st.shipments()], [("ZZ11111111", "delivered")])


class TestApns(Base):
    def test_curl_config_cert_and_token(self):
        cfg = {"orderTypeIdentifier": OTID, "cert": "/s/c.pem", "key": "/s/k.pem"}
        txt = apns.curl_config(cfg, "ab" * 32)
        self.assertIn(f"apns-topic: {OTID}", txt)
        self.assertIn('url = "https://api.push.apple.com/3/device/' + "ab" * 32, txt)
        self.assertIn('data = "{}"', txt)
        self.assertIn("http2", txt)
        # token: chiave EC di prova al posto della .p8 di Apple
        p8 = os.path.join(self.tmp, "test.p8")
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", p8], check=True, capture_output=True)
        txt = apns.curl_config({"orderTypeIdentifier": OTID, "auth": "token", "p8": p8, "key_id": "KEYID12345",
                                "team_id": "TEAMTEST01", "environment": "sandbox"}, "cd" * 32)
        self.assertIn("authorization: bearer ey", txt)
        self.assertIn("api.sandbox.push.apple.com", txt)
        jwt = txt.split("bearer ")[1].split('"')[0]
        self.assertEqual(len(jwt.split(".")), 3)


if __name__ == "__main__":
    unittest.main()
