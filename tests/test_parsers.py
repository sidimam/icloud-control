"""Prove dei parser sulla forma delle email reali (novembre 2026), con dati INVENTATI: nomi, indirizzi, numeri e codici
non sono quelli veri. python3 tests/test_parsers.py -v
"""
import json, os, sys, tempfile, time, unittest
from email.message import EmailMessage
from email.utils import formatdate

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")   # bridge/ e wallet_orders/ stanno in gui/
sys.path.insert(0, ROOT)
from bridge import parcel, scan  # noqa: E402
from bridge.mailparse import parse_file  # noqa: E402
from bridge.parsers import parse  # noqa: E402


def eml(sender, subject, html=None, plain=None, when=None, mid=None):
    m = EmailMessage()
    m["From"] = sender; m["To"] = "mario.rossi@example.com"; m["Subject"] = subject
    m["Date"] = formatdate(when or time.time(), localtime=True); m["Message-ID"] = mid or f"<{abs(hash((sender, subject, when)))}@test>"
    if plain is not None:
        m.set_content(plain)
    if html is not None:
        if plain is None:
            m.set_content("")
        m.add_alternative(html, subtype="html")
    return m


GLS_ARRIVO = ("GLS Italy <noreply@gls-italy.com>", "Spedizione in arrivo - apri per personalizzare la consegna",
              "<p>Ciao MARIO ROSSI, La tua spedizione ZZ 12345678 inviata da NEGOZIO FINTO e' in arrivo! La consegna e' prevista "
              "per il 02/12/26. Il nostro autista potra' raggiungere l'indirizzo di destinazione indicativamente dalle ore 09:25 "
              "alle ore 13:25.</p><a href=\"https://www.gls-italy.com/flexdelivery?loc=ZZ&amp;num=12345678&amp;tkn=abc\">personalizza</a>")
GLS_OGGI = ("GLS Italy <noreply@gls-italy.com>", "GLS Italy - Notifica consegna spedizione ZZ 12345678",
            "<p>La tua spedizione non potrà essere consegnata Ciao Mario Rossi , La tua spedizione da parte di NEGOZIO FINTO è prevista "
            "in consegna per oggi! ● Numero di spedizione ZZ 12345678</p>")
BRT = ("Vinted <no-reply@relay.vinted.com>", "BRT - Avviso affidamento spedizione 99912345678901 (ID1)",
       None, "Vinted ha inoltrato questa email da parte di Spedizioni BRT. Ciao MARIA ROSSI, La tua spedizione è in viaggio! "
       "VENDITRICE FINTA ci ha affidato la tua spedizione che potrai ritirare presso il BRT-Fermopoint da te scelto. "
       "Per monitorare accedi a myBRT <https://www.mybrt.it/it/mybrt/fmp/pin?code=XYZ> BRTcode: 99912345678901 BRTpin: 111")
BRT_RITIRO = ("Vinted <no-reply@relay.vinted.com>", "La tua spedizione VINTED è disponibile per il ritiro",
              "<style>body{}</style><p>Vinted ha inoltrato questa email da parte di BRT.</p><p>Ciao Maria Rossi, La tua spedizione "
              "VINTED 111 (ID collo) / 99912345678901 (BRT Code) ti aspetta per il ritiro presso il BRT-fermopoint Bar Finto "
              "fino a sabato 05 dicembre 2026 .</p><img src=\"https://qr.pickup-services.com/api/qr/x?d=XX:3.00:IT00000;111;;;;H;;;123456;email\">"
              "<p>Codice di ritiro 123456</p>")
POSTE_RITIRARE = ("Poste Italiane <noreply@posteitaliane.it>", "Spedizione da ritirare",
                  "<p>Gentile Maria Rossi, ti informiamo che la tua spedizione 1AB2CDEFGH9JK da Vinted Go, UAB è disponibile presso il "
                  "Punto Poste TABACCHI FINTI in VIA FINTA 1 per 7 giorni lavorativi.</p>"
                  "<a href=\"https://www.poste.it/cerca/index.html#/risultati-spedizioni/1AB2CDEFGH9JK\">Verifica spedizione</a>")
POSTE_AMAZON = ("Poste Italiane <noreply@posteitaliane.it>", "Scegli Tu - Spedizione in consegna",
                "<p>Gentile Mario Rossi, ti informiamo che la tua spedizione F999C00000001 da AMAZON EU SARL è in consegna.</p>")
INPOST_OUT = ("InPost <noreply@inpost.it>", "Pacco preso in carico",
              "<p>Ben fatto! Hai correttamente consegnato il tuo pacco ad InPost! Numero di tracciamento: 39900000000000000000000001</p>")
UPS_OGGI = ("UPS <mcinfo@ups.com>", "Il tuo pacco arriverà oggi",
            "<p>Hai dei pacchi in arrivo oggi. Da NEGOZIO TEST Consegna stimata Mercoledì 02/12/2026 fra 09:45 - 11:45</p>"
            "<a href=\"https://www.ups.com/track?loc=it_IT&amp;tracknum=1Z999AA10123456784\">Monitora il pacco</a> UPS Standard 1Z999AA10123456784")
UPS_FATTO = ("UPS <mcinfo@ups.com>", "Aggiornamento UPS: Pacco consegnato",
             "<p>I tuoi pacchi sono stati consegnati. Da NEGOZIO TEST Consegnato Mercoledì 02/12/2026 10:42 UPS Standard 1Z999AA10123456784</p>")
AMAZON = ("Amazon.it <spedizione@amazon.it>", "Il tuo pacco è in consegna", "<p>Spedizione UPS 1Z999AA10123456799</p>")


def with_qr_image(spec):
    """Email come quella di InPost/Poste: QR allegato come immagine (byte finti)."""
    sender, subj, html, *rest = spec
    m = eml(sender, subj, html, None)
    m.add_attachment(b"\x89PNG finto", maintype="image", subtype="png", filename="qrcode.png", cid="<qr-1@test>")
    return m


def msg_file(d, spec, when=None, mid=None, name=None):
    sender, subj, html, *rest = spec
    plain = rest[0] if rest else None
    p = os.path.join(d, name or f"{int(when or time.time())}.{abs(hash((subj, mid)))}.host:2,S")
    with open(p, "wb") as f:
        f.write(bytes(eml(sender, subj, html, plain, when, mid)))
    return p


def _c128(text):   # codice a barre come lo scrive Amazon nell'indirizzo dell'immagine (font Code 128, set B)
    chk = (104 + sum(i * (ord(c) - 32) for i, c in enumerate(text, 1))) % 103
    return (bytes([0xCC]) + text.encode() + bytes([chk + 32 if chk < 95 else chk + 100, 0xCE])).hex()


AMZ_LINK = "https://www.amazon.it/progress-tracker/package?_encoding=UTF8&orderId=999-1234567-7654321&packageIndex=0&shipmentId=TabcD1234&vt=NOTIFICATIONS"
AMAZON_RITIRO = ("Amazon <pickup-point@amazon.it>",
                 "Pacco pronto per il ritiro: PuntoPoste TABACCHERIA FINTA VIA FINTA 1 , 00100 ritiro entro il 4 gennaio",
                 f"<p>Il pacco è pronto per il ritiro</p><p>Il tuo codice di ritiro è AB12CD</p>"
                 f"<img src=\"https://m.media-amazon.com/images/G/01/barcodes/blank003._ZX{_c128('AB12CD')},0,0,0,0,advc128d,30,0,0,0_AC_.jpg\">"
                 f"<p>Ritiro entro il 4 gennaio</p><p>PuntoPoste TABACCHERIA FINTA VIA FINTA 1 , 00100</p>"
                 f"<p>lunedì - venerdì: 07:00 - 19:30</p><p>sabato: 08:00 - 13:00</p><p>domenica: 00:00 - 00:00</p>"
                 f"<p>Ordine # 999-1234567-7654321</p><a href=\"{AMZ_LINK}\">Traccia il pacco</a>")
AMAZON_RITIRATO = ("Amazon <pickup-point@amazon.it>", "Ritirato: Articolo finto per prove...",
                   f"<p>Ordine # 999-1234567-7654321</p><a href=\"{AMZ_LINK}\">Traccia il pacco</a>")


# 3.59.0: negozio che nomina il corriere solo nel testo (forma dell'email di Mimeo Photos del 17/12/2026, dati inventati)
NEGOZIO_FEDEX = ("Negozio Foto Support <support@negoziofoto.example>", "Your order 9999999 is out for delivery \U0001F69A",
                 "<p>The moment is near</p><p>Hi Mario, your Negozio Foto Order 9999999 is out for delivery.</p>"
                 "<p>Track Package</p><p>Shipping Summary</p><p>SHIPPING DESTINATION</p><p>To: Mario Rossi</p>"
                 "<p>SHIPPING METHOD</p><p>Carrier: FedEx - Type: FedEx Regional Economy</p><p>Tracking number: 123456789012</p>")


# 3.66.2: email finale di consegna dello stesso negozio (forma dell'email di Mimeo Photos del 17/12/2026, dati inventati):
# l'oggetto non ha le parole tipiche delle spedizioni, la scansione la scartava e Wallet restava «In consegna».
NEGOZIO_ARRIVATO = ("Negozio Foto Support <no-reply@negoziofoto.example>", "Your photo project from order 9999999 has arrived! \U0001F389",
                    "<p>Your photo project has arrived!</p><p>Mario the wait is over! Your Negozio Foto Project has been delivered "
                    "successfully.</p><p>SHIPPING METHOD</p><p>Carrier: FedEx - Type: FedEx Regional Economy</p>"
                    "<p>Tracking number: 123456789012</p><p>Order: 9999999</p>")


class TestParsers(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="wsb-mail-")

    def one(self, spec):
        return parse(parse_file(msg_file(self.d, spec)))

    def test_corriere_solo_nel_testo(self):
        self.assertTrue(scan.SENDER_HINT.search(NEGOZIO_FEDEX[0] + " " + NEGOZIO_FEDEX[1]))   # prima veniva scartata qui
        f = self.one(NEGOZIO_FEDEX)
        self.assertEqual([(x.carrier, x.tracking, x.status, x.shop) for x in f], [("fedex", "123456789012", "out_for_delivery", "Negozio Foto")])
        self.assertFalse(scan.SENDER_HINT.search("Banca Finta <info@banca.example> Bonifico in uscita"))
        propria = ("Spedizioni di casa <mario.rossi@example.com>", "Spedizione in arrivo: Negozio Foto", None,
                   "C'è una spedizione non consegnata: FedEx tracking 123456789012\n\n— Spedizioni di casa (iCloud Control)\n")
        self.assertEqual(self.one(propria), [])   # le email di iCloud Control non diventano spedizioni

    def test_consegna_negozio_366_2(self):
        self.assertTrue(scan.SENDER_HINT.search(NEGOZIO_ARRIVATO[0] + " " + NEGOZIO_ARRIVATO[1]))   # prima veniva scartata qui
        f = self.one(NEGOZIO_ARRIVATO)
        self.assertEqual([(x.carrier, x.tracking, x.status) for x in f], [("fedex", "123456789012", "delivered")])
        t0 = time.time() - 7200
        prima = self.one(NEGOZIO_FEDEX)
        agg = scan.aggregate([("Mario", dict(x.__dict__, event_time=t0)) for x in prima] +
                             [("Mario", dict(x.__dict__, event_time=t0 + 3600)) for x in f])
        self.assertEqual([s["status"] for s in agg], ["delivered"])   # la consegna vince su «in consegna»

    def test_gls(self):
        f = self.one(GLS_ARRIVO)
        self.assertEqual([(x.carrier, x.tracking, x.status, x.shop) for x in f], [("glsit", "ZZ12345678", "in_transit", "NEGOZIO FINTO")])
        self.assertEqual((f[0].eta, f[0].eta_window), ("2026-12-02T09:25:00+01:00", "PT4H0M"))
        self.assertTrue(f[0].tracking_url.startswith("https://www.gls-italy.com/"))
        g = self.one(GLS_OGGI)[0]
        self.assertEqual((g.status, g.shop), ("out_for_delivery", "NEGOZIO FINTO"))

    def test_brt_via_vinted(self):
        f = self.one(BRT)[0]
        self.assertEqual((f.carrier, f.tracking, f.status, f.shop, f.direction), ("bartol", "99912345678901", "in_transit", "VENDITRICE FINTA", "in"))
        self.assertIn("mybrt.it", f.tracking_url)
        r = self.one(BRT_RITIRO)[0]
        self.assertEqual((r.tracking, r.status), ("99912345678901", "available_for_pickup"))
        self.assertIn("BRT-fermopoint", r.pickup_note)
        self.assertEqual(r.pickup_until, "2026-12-05T23:59:00+01:00")

    def test_poste_and_amazon_excluded(self):
        f = self.one(POSTE_RITIRARE)[0]
        self.assertEqual((f.carrier, f.tracking, f.status, f.shop), ("it", "1AB2CDEFGH9JK", "available_for_pickup", "Vinted Go"))
        self.assertEqual(self.one(POSTE_AMAZON), [])   # Amazon: già in Wallet da solo
        self.assertEqual(self.one(AMAZON), [])

    def test_amazon_pickup(self):
        from bridge.parsers import code128
        self.assertEqual(code128(_c128("K9PBY2")), "K9PBY2")
        self.assertEqual(code128(_c128("K9PBY2")[:-4] + "41ce"), "")   # controllo sbagliato: nessun codice
        from bridge import code128 as K
        w = K.widths("K9PBY2")   # Start B + 6 caratteri + controllo + Stop = 9 simboli, 101 moduli
        self.assertEqual((len(w), sum(map(int, w))), (8 * 6 + 7, 101))
        self.assertTrue(K.svg("K9PBY2").startswith("<svg") and K.svg("K9PBY2").count("<rect") == 1 + (8 * 3 + 4))
        with self.assertRaises(ValueError):
            K.widths("città")
        dec = time.mktime((2026, 12, 20, 12, 0, 0, 0, 0, -1))
        f = parse(parse_file(msg_file(self.d, AMAZON_RITIRO, when=dec)))
        self.assertEqual(len(f), 1)
        f = f[0]
        self.assertEqual((f.carrier, f.status, f.order_number, f.shop, f.pickup_code, f.qr_text),
                         ("amzlit", "available_for_pickup", "999-1234567-7654321", "Amazon", "AB12CD", "AB12CD"))
        self.assertEqual(f.pickup_until, "2027-01-04T23:59:00+01:00")   # gennaio dopo un'email di dicembre: anno dopo
        self.assertEqual(f.pickup_note, "PuntoPoste TABACCHERIA FINTA VIA FINTA 1, 00100 — lunedì - venerdì: 07:00 - 19:30, sabato: 08:00 - 13:00")
        from bridge import carriers as C
        self.assertEqual(C.display("amzlit", f.tracking), "999-1234567-7654321")
        r = self.one(AMAZON_RITIRATO)[0]
        self.assertEqual((r.tracking, r.status, r.pickup_code), (f.tracking, "delivered", ""))
        # le altre email Amazon restano escluse, anche dallo stesso indirizzo
        self.assertEqual(self.one(("Amazon <pickup-point@amazon.it>", "Il tuo pacco arriverà al punto di ritiro", AMAZON_RITIRO[2])), [])
        self.assertEqual(self.one(("Amazon.it <order-update@amazon.it>", AMAZON_RITIRO[1], AMAZON_RITIRO[2])), [])

    def test_pickup_codes_and_qr(self):
        r = self.one(BRT_RITIRO)[0]
        self.assertEqual((r.pickup_code, r.qr_text), ("123456", "XX:3.00:IT00000;111;;;;H;;;123456;email"))
        self.assertEqual(self.one(POSTE_RITIRARE)[0].pickup_code, "")   # nel testo di prova non c'è il PIN
        poste = (POSTE_RITIRARE[0], POSTE_RITIRARE[1], POSTE_RITIRARE[2].replace("per 7 giorni", "per 7 giorni. Puoi ritirarla utilizzando il codice PIN AB12CD oppure"))
        self.assertEqual(self.one(poste)[0].pickup_code, "AB12CD")
        p = os.path.join(self.d, "inpost.eml")
        inpost = ("InPost <noreply@inpost.it>", "Il tuo pacco è arrivato. Ecco il tuo PIN 654321",
                  "<p>Il tuo pacco da Negozio Finto è arrivato. Numero di tracciamento: 800000000000000000000001 Pin Monouso 654321</p>")
        with open(p, "wb") as f:
            f.write(bytes(with_qr_image(inpost)))
        f = parse(parse_file(p))[0]
        self.assertEqual((f.status, f.pickup_code, f.qr_text), ("available_for_pickup", "654321", ""))
        self.assertEqual((f.qr_image["name"], f.qr_image["cid"]), ("qrcode.png", "qr-1@test"))
        from bridge.mailparse import image_part
        self.assertEqual(image_part(p, name="qrcode.png"), (b"\x89PNG finto", "image/png"))

    def test_outgoing(self):
        f = self.one(INPOST_OUT)[0]
        self.assertEqual((f.carrier, f.direction), ("inpostit", "out"))

    def test_ups_eta_then_delivered(self):
        f = self.one(UPS_OGGI)[0]
        self.assertEqual((f.carrier, f.tracking, f.status, f.shop), ("ups", "1Z999AA10123456784", "out_for_delivery", "NEGOZIO TEST"))
        self.assertEqual(f.eta, "2026-12-02T09:45:00+01:00")
        d = self.one(UPS_FATTO)[0]
        self.assertEqual((d.status, d.delivered_at), ("delivered", "2026-12-02T10:42:00+01:00"))


APPLE_ORDINE = ("Apple Store <your_order_IT@orders.apple.com>", "Stiamo elaborando il tuo ordine W1000000001", None,
                "Numero ordine W1000000001 \nhttps://store.apple.com/xc/it/vieworder/W1000000001/mario.rossi@example.com/\n"
                "Data ordine 02/12/2026\nGrazie per il tuo ordine.\nArticoli da spedire a Mario Rossi\nSpedizione 1:\n"
                "------------------------------\nSpedizione: 1 giorno lavorativo\nConsegna: Ven 4 Dic con Consegna senza firma\n"
                "Prodotto finto (RED) - Rosso\n€ 169,00\n1\n € 169,00 \nIndirizzo spedizione\nMario Rossi\nVia Finta 1\n"
                "Subtotale :\n€ 169,00Spedizione gratuita :€ 0,00Totale ordine :€ 169,00\n")
APPLE_SPEDITO = ("Apple Store <shipping_notification_IT@orders.apple.com>", "Il tuo ordine W1000000001 è stato spedito",
                 "<p>Numero ordine W1000000001</p><p>Consegna: Ven 4 Dic</p><p>Prodotto finto (RED) - Rosso</p><p>€ 169,00</p>"
                 "<p>Corriere: UPS</p><p>Numero di tracking: 1Z999AA10123456784</p>"
                 "<a href=\"https://www.ups.com/track?loc=it_IT&amp;tracknum=1Z999AA10123456784\">Traccia</a>"
                 "<a href=\"https://store.apple.com/xc/it/vieworder/W1000000001/mario.rossi@example.com/\">Stato dell'ordine</a>")
APPLE_CONSEGNATO = ("Apple Store <shipping_notification_IT@orders.apple.com>", "Il tuo ordine W1000000001 è stato consegnato",
                    "<p>Numero ordine W1000000001</p><p>Corriere: UPS 1Z999AA10123456784</p>")
TESTFLIGHT = ("Mario Rossi via TestFlight <testflight_no_reply@email.apple.com>", "App finta 1.0 (3) for iOS is now available to test.",
              "<p>Order W1000000002? No: just a build.</p>")


class TestAppleStore(unittest.TestCase):
    """Ordini dell'Apple Store (2/12/2026): conferma → spedito → consegnato nello stesso ordine Wallet, dati inventati."""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="wsb-apple-")

    def test_order_ship_deliver_same_wallet_order(self):
        from dataclasses import asdict
        from wallet_orders import model
        from wallet_orders.store import Store
        from wallet_orders.validate import validate
        from bridge import sync
        dec1 = time.mktime((2026, 12, 2, 7, 15, 0, 0, 0, -1))
        o = parse(parse_file(msg_file(self.d, APPLE_ORDINE, when=dec1)))
        self.assertEqual(len(o), 1)
        o = o[0]
        self.assertEqual((o.carrier, o.tracking, o.status, o.shop), ("applestore", "W1000000001", "ordered", "Apple Store"))
        self.assertTrue(o.eta.startswith("2026-12-04T09:00"))
        self.assertEqual(o.items, [{"title": "Prodotto finto (RED) - Rosso", "quantity": 1}])
        self.assertIn("vieworder/W1000000001", o.shop_url)
        self.assertEqual((o.ref_carrier, o.ref_tracking), ("", ""))
        s = parse(parse_file(msg_file(self.d, APPLE_SPEDITO, when=dec1 + 86400)))
        self.assertEqual(len(s), 1, "l'email di spedizione non deve creare anche un ordine UPS separato")
        s = s[0]
        self.assertEqual((s.carrier, s.tracking, s.status, s.ref_carrier, s.ref_tracking),
                         ("applestore", "W1000000001", "in_transit", "ups", "1Z999AA10123456784"))
        self.assertIn("ups.com", s.tracking_url)
        self.assertEqual(parse(parse_file(msg_file(self.d, TESTFLIGHT))), [])
        st = Store(os.path.join(self.d, "s.db"))
        cfg = {"orderTypeIdentifier": "order.example.prova", "merchantIdentifier": "merchant.example.prova",
               "webServiceURL": "https://example.com/"}
        # 1) solo la conferma: ordine «in preparazione», senza corriere né tracking finti
        sync.import_scan(st, {"shipments": scan.aggregate([("Mario", asdict(o))])})
        key = model.order_identifier("Mario", "applestore", "W1000000001")
        order = model.build_order(st.order(key), cfg)
        f = order["fulfillments"][0]
        self.assertEqual((f["status"], order["merchant"]["displayName"], order["orderNumber"]), ("processing", "Apple Store", "W1000000001"))
        self.assertNotIn("carrier", f); self.assertNotIn("trackingNumber", f)
        self.assertTrue(f["notes"].startswith("Prodotto finto (RED) - Rosso · "))
        self.assertNotIn("lineItems", f)
        self.assertIn("vieworder/W1000000001", order["orderManagementURL"])
        self.assertEqual(validate(order), [])
        oid, fid = order["orderIdentifier"], f["fulfillmentIdentifier"]
        # 2) spedito: stesso ordine e stessa spedizione in Wallet, con UPS e il suo tracking
        sync.import_scan(st, {"shipments": scan.aggregate([("Mario", asdict(o)), ("Mario", asdict(s))])})
        self.assertEqual(len(st.shipments()), 1)
        order = model.build_order(st.order(key), cfg)
        f = order["fulfillments"][0]
        self.assertEqual((order["orderIdentifier"], f["fulfillmentIdentifier"]), (oid, fid))
        self.assertEqual((f["status"], f["carrier"], f["trackingNumber"]), ("onTheWay", "UPS", "1Z999AA10123456784"))
        self.assertIn("ups.com", f["trackingURL"])
        self.assertEqual(validate(order), [])
        # 3) consegnato
        c = parse(parse_file(msg_file(self.d, APPLE_CONSEGNATO, when=dec1 + 2 * 86400)))[0]
        sync.import_scan(st, {"shipments": scan.aggregate([("Mario", asdict(x)) for x in (o, s, c)])})
        order = model.build_order(st.order(key), cfg)
        self.assertEqual((order["orderIdentifier"], order["fulfillments"][0]["status"]), (oid, "delivered"))


class TestScan(unittest.TestCase):
    def test_scan_dedup_order_and_isolation(self):
        root = tempfile.mkdtemp(prefix="wsb-root-")
        now = time.time()
        for person in ("Mario", "Maria"):
            for folder in ("INBOX", "Commerce"):   # stesso messaggio in due cartelle (come su iCloud)
                os.makedirs(os.path.join(root, person, "iCloud", "Posta", folder, "cur"))
        mbox = lambda p, f: os.path.join(root, p, "iCloud", "Posta", f, "cur")
        # Mario: UPS in arrivo poi consegnato (email arrivate fuori ordine nelle cartelle); GLS in arrivo
        msg_file(mbox("Mario", "INBOX"), UPS_FATTO, now - 3600, "<u2@t>")
        msg_file(mbox("Mario", "Commerce"), UPS_OGGI, now - 7200, "<u1@t>")
        msg_file(mbox("Mario", "INBOX"), UPS_OGGI, now - 7200, "<u1@t>")
        msg_file(mbox("Mario", "INBOX"), GLS_ARRIVO, now - 600, "<g1@t>")
        msg_file(mbox("Mario", "INBOX"), AMAZON, now - 500, "<a1@t>")
        # Maria: BRT affidata poi da ritirare; un'email vecchia di 60 giorni non conta
        msg_file(mbox("Maria", "INBOX"), BRT, now - 86400, "<b1@t>")
        msg_file(mbox("Maria", "INBOX"), BRT_RITIRO, now - 3600, "<b2@t>")
        msg_file(mbox("Maria", "INBOX"), POSTE_RITIRARE, now - 60 * 86400, "<p1@t>")
        res = scan.scan(root, 30, log=open(os.devnull, "w"))
        got = {(s["person"], s["carrier"], s["tracking"]): s for s in res["shipments"]}
        self.assertEqual(set(got), {("Mario", "ups", "1Z999AA10123456784"), ("Mario", "glsit", "ZZ12345678"), ("Maria", "bartol", "99912345678901")})
        ups = got[("Mario", "ups", "1Z999AA10123456784")]
        self.assertEqual((ups["status"], len(ups["events"])), ("delivered", 2))   # doppione tolto, ordine giusto
        self.assertEqual(ups["eta"], "")                                            # niente ETA a consegna avvenuta
        self.assertEqual(got[("Maria", "bartol", "99912345678901")]["status"], "available_for_pickup")
        dump = json.dumps(res)                                                      # nessun testo delle email nel risultato
        for phrase in ("Il nostro autista", "ci ha affidato la tua spedizione", "Hai dei pacchi in arrivo"):
            self.assertNotIn(phrase, dump)
        self.assertEqual(scan.scan(root, 30, persons=["Maria"], log=open(os.devnull, "w"))["stats"]["shipments"], 1)


class TestQRImages(unittest.TestCase):
    """Decodifica di BMP e PNG in scala di grigi (senza libzbar sul Mac: decode() deve solo tornare "")."""
    def test_bmp_png_gray_and_decode_without_lib(self):
        import struct, zlib
        from bridge import qrdecode
        w, h = 3, 2   # BMP 24 bit dal basso: riga in basso nera, in alto bianca
        row = lambda v: bytes([v] * 9) + b"\x00" * 3   # 3 pixel BGR + allineamento a 4 byte
        pix = row(0) + row(255)
        bmp = b"BM" + struct.pack("<IHHI", 54 + len(pix), 0, 0, 54) + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pix), 0, 0, 0, 0) + pix
        self.assertEqual(qrdecode.bmp_gray(bmp), (3, 2, bytes([255] * 3 + [0] * 3)))
        rows = b"".join(b"\x00" + bytes(v for g in r for v in (g, g, g, 255)) for r in ([255] * 3, [0] * 3))
        ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        png = b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + ch(b"IDAT", zlib.compress(rows)) + ch(b"IEND", b"")
        self.assertEqual(qrdecode.png_gray(png), (3, 2, bytes([255] * 3 + [0] * 3)))
        with self.assertRaises(ValueError):
            qrdecode.png_gray(b"non un png")
        if not qrdecode.available():
            self.assertEqual(qrdecode.decode(png), "")


class TestParcel(unittest.TestCase):
    def test_catalog_cache_and_merge(self):
        d = tempfile.mkdtemp()
        calls = []
        fetch = lambda u: calls.append(u) or json.dumps({"glsit": {"name": "GLS Italy"}, "bartol": {"name": "BRT"}}).encode()
        self.assertEqual(parcel.catalog(os.path.join(d, "c.json"), fetch=fetch), {"glsit": "GLS Italy", "bartol": "BRT"})
        parcel.catalog(os.path.join(d, "c.json"), fetch=fetch)
        self.assertEqual(len(calls), 1)   # seconda volta dalla cache
        sh = [{"carrier": "glsit", "tracking": "ZZ12345678", "status": "in_transit"}]
        parcel.merge(sh, [{"carrier_code": "glsit", "tracking_number": "ZZ 12345678", "status_code": 4, "events": [{"event": "In consegna", "date": "oggi"}]}])
        self.assertEqual((sh[0]["status"], sh[0]["source"]), ("out_for_delivery", "parcel"))

    def test_budget(self):
        d = tempfile.mkdtemp()
        key = os.path.join(d, "k"); open(key, "w").write("chiave-di-prova")
        sent = []

        class R:
            def read(self): return b'{"success": true}'
        cl = parcel.Client(key, os.path.join(d, "b.json"), opener=lambda req, timeout: sent.append(req) or R())
        for i in range(20):
            self.assertTrue(cl.add(f"ZZ{i:08d}", "glsit", "prova")["success"])
        self.assertIn("20 aggiunte", cl.add("ZZ99999999", "glsit", "prova")["error_message"])
        self.assertEqual(len(sent), 20)
        self.assertEqual(sent[0].get_header("Api-key"), "chiave-di-prova")


class DepotPlaces(unittest.TestCase):
    """3.36.3: luoghi di Parcel scritti come sigle di deposito, che la geocodifica non trova così come sono."""
    def test_alternatives(self):
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        import shipments
        self.assertEqual(shipments.place_alternatives("CHR-FR NORD, Italy"), ["Nord, Francia", "Francia"])
        self.assertEqual(shipments.place_alternatives("DPD-GE-SPAGNA, Italy"), ["Spagna"])
        self.assertEqual(shipments.place_alternatives("BRT-ROMA EST"), ["Roma Est, Italia"])
        self.assertEqual(shipments.place_alternatives("Ardeatina"), [])


if __name__ == "__main__":
    unittest.main()
