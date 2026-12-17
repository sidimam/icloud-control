"""Prove dell'adattatore GLS (pagina sintetica con la stessa struttura di quella pubblica, dati inventati) e del ciclo di
sincronizzazione: solo spedizioni da consegnare, nessun aggiornamento a vuoto, stato dal corriere, cadenza, errori.
python3 tests/test_sync.py -v"""
import os, sys, tempfile, time, unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")   # bridge/ e wallet_orders/ stanno in gui/
sys.path.insert(0, ROOT)
from bridge import adapters, sync  # noqa: E402
from wallet_orders.store import Store  # noqa: E402

ROW = """<tr><td>{d}</td><td>{p}</td><td>{s}</td><td>{n}</td></tr>"""


def page(rows):
    return ("<html><table><tr><td><b>Sede Mittente:</b></td><td><span>ZZ &ndash; Finta</span></td></tr>"
            "<tr><td><b>Sede Destinatario:</b></td><td><span>Q1 &ndash; Deposito Finto</span></td><td><b>Destinatario:</b></td>"
            "<td colspan=\"3\"><span>Citt&agrave; Finta &ndash; XX</span></td></tr></table>"
            "<table id=\"esitoSpedizioneRS\" width=\"100%\"><tr><td><b>Data e Ora</b></td><td><b>Luogo</b></td><td><b>Stato</b></td><td><b>Note</b></td></tr>"
            + "".join(ROW.format(**r) for r in rows) + "</table></html>")


ROWS = [
    {"d": "02/12/2026 07:57", "p": "Deposito Finto", "s": "Consegna prevista nel corso della giornata odierna.", "n": ""},
    {"d": "01/12/2026 07:24", "p": "Deposito Finto", "s": "Arrivata nella Sede GLS locale.", "n": ""},
    {"d": "30/11/2026 19:57", "p": "Hub Finto", "s": "Partita dalla sede mittente. In transito.", "n": ""},
    {"d": "30/11/2026 ", "p": "Hub Finto", "s": "La spedizione e' stata creata dal mittente, attendiamo che ci venga affidata.", "n": ""},
]


class TestGLS(unittest.TestCase):
    def test_url_validation(self):
        self.assertIn("locpartenza=ZZ&numsped=12345678", adapters.gls_url("ZZ 12345678"))
        for bad in ("ZZ", "ZZ12345678&x=1", "../etc", "ZZ 1234567890123"):
            with self.assertRaises(ValueError):
                adapters.gls_url(bad)

    def test_parse(self):
        r = adapters.parse_gls(page(ROWS))
        self.assertEqual(r["dest"], "Città Finta, XX")
        self.assertEqual(r["depot_dest"], "Q1, Deposito Finto")
        self.assertEqual([e["status"] for e in r["events"]], ["out_for_delivery", "in_transit", "in_transit", "label_created"])
        self.assertEqual(r["events"][0]["t"], "2026-12-02T07:57+01:00")
        self.assertFalse(r["events"][3]["time_known"])
        self.assertEqual(adapters.gls_status("La spedizione e' stata consegnata."), "delivered")
        self.assertEqual(adapters.gls_status("Spedizione in giacenza presso il GLS Point"), "available_for_pickup")
        self.assertEqual(adapters.parse_gls("<html>niente</html>")["events"], [])

    def test_redirect_to_other_host_refused(self):
        h = adapters._SameHost("www.gls-italy.com")
        with self.assertRaises(Exception):
            h.redirect_request(None, None, 302, "", {}, "https://evil.example/x")


def shipment(tr, st, last, carrier="glsit", direction="in"):
    return {"person": "Mario", "carrier": carrier, "carrier_name": "GLS", "tracking": tr, "tracking_display": tr, "status": st,
            "direction": direction, "last_update": last, "events": [], "shop": "Negozio finto"}


class TestSync(unittest.TestCase):
    def setUp(self):
        self.st = Store(os.path.join(tempfile.mkdtemp(), "s.db"))

    def test_import_only_pending_and_no_empty_updates(self):
        now = time.time()
        res = {"shipments": [shipment("ZZ11111111", "in_transit", now), shipment("ZZ22222222", "delivered", now),
                             shipment("ZZ33333333", "in_transit", now, direction="out")]}
        n, skipped, changed = sync.import_scan(self.st, res)
        self.assertEqual((n, skipped, len(changed)), (1, 2, 1))
        n, skipped, changed = sync.import_scan(self.st, res)   # stessa scansione: niente di nuovo, niente push
        self.assertEqual((n, changed), (1, []))

    def test_stesso_tracking_altro_corriere(self):
        """3.59.0: Parcel ha già la spedizione come DPD Germania, l'email la legge come DPD Italia: niente doppione."""
        now = time.time()
        sync.import_scan(self.st, {"shipments": [shipment("02612345678901", "label_created", now - 3600, carrier="dpdpcode")]})
        sync.import_scan(self.st, {"shipments": [shipment("02612345678901", "in_transit", now, carrier="dpditpcode")]})
        rows = self.st.shipments("Mario")
        self.assertEqual([(r["carrier"], r["status"]) for r in rows], [("dpdpcode", "in_transit")])
        sync.import_scan(self.st, {"shipments": [shipment("02612345678901", "detected", now + 60, carrier="dpditpcode")]})
        self.assertEqual([r["status"] for r in self.st.shipments("Mario")], ["in_transit"])   # «rilevata» non abbassa lo stato
        sync.import_scan(self.st, {"shipments": [shipment("02699999999999", "in_transit", now, carrier="dpditpcode")]})
        self.assertEqual(len(self.st.shipments("Mario")), 2)   # numero diverso: spedizione nuova

    def test_carrier_updates_status_with_cadence_and_errors(self):
        now = time.time()
        sync.import_scan(self.st, {"shipments": [shipment("ZZ12345678", "in_transit", now - 86400 * 3)]})
        calls = []
        get = lambda url, host: calls.append((url, host)) or page(ROWS)
        changed = sync.refresh_carriers(self.st, now=now, get=get)
        self.assertEqual(len(changed), 1)
        s = self.st.shipments()[0]
        self.assertEqual((s["status"], s["status_text"]), ("out_for_delivery", "Consegna prevista nel corso della giornata odierna."))
        self.assertEqual(len(self.st.events(s["id"])), 4)
        self.assertEqual(calls[0][1], "www.gls-italy.com")
        # subito dopo: la cadenza evita un secondo controllo
        self.assertEqual(sync.refresh_carriers(self.st, now=now + 60, get=get), [])
        self.assertEqual(len(calls), 1)
        # una scansione delle email più vecchia non riporta indietro lo stato del corriere
        sync.import_scan(self.st, {"shipments": [shipment("ZZ12345678", "in_transit", now - 86400 * 3)]})
        self.assertEqual(self.st.shipments()[0]["status"], "out_for_delivery")
        # pagina che non risponde: nessun cambio, errore annotato
        def boom(url, host): raise OSError("rete giù")
        self.assertEqual(sync.refresh_carriers(self.st, now=now + 7200, get=boom), [])
        self.assertIn("OSError", self.st.shipments()[0]["carrier_error"])
        # consegnata dal corriere → stato finale, poi non si controlla più
        done = [{"d": "02/12/2026 11:00", "p": "Città Finta", "s": "La spedizione e' stata consegnata.", "n": ""}] + ROWS
        self.assertEqual(len(sync.refresh_carriers(self.st, now=now + 9000, get=lambda u, h: page(done))), 1)
        self.assertEqual(self.st.shipments()[0]["status"], "delivered")
        self.assertEqual(sync.refresh_carriers(self.st, now=now + 99999, get=lambda u, h: page(done)), [])
        # una settimana in vista: l'ordine resta «aperto» con la spedizione consegnata, poi diventa «completato» (una volta)
        from wallet_orders import model
        CFG = {"orderTypeIdentifier": "order.x", "merchantIdentifier": "m", "managementBaseURL": "https://x.invalid/"}
        o = model.build_order(self.st.order(self.st.shipments()[0]["order_identifier"]), CFG)
        self.assertEqual((o["status"], o["fulfillments"][0]["status"]), ("open", "delivered"))
        self.assertTrue(model.recently_delivered(self.st.shipments()[0]))
        self.assertEqual(sync.close_delivered(self.st, now=time.time() + 3 * 86400), [])
        self.assertEqual(len(sync.close_delivered(self.st, now=time.time() + 12 * 86400)), 1)   # consegna finta del 02/12
        self.assertEqual(sync.close_delivered(self.st, now=time.time() + 13 * 86400), [])
        o = model.build_order(self.st.order(self.st.shipments()[0]["order_identifier"]), CFG)
        self.assertEqual(o["status"], "completed")
        self.assertFalse(model.recently_delivered(self.st.shipments()[0]))


class TestParcel(unittest.TestCase):
    """Consegne di Parcel (forma di api-view-deliveries.html, dati inventati): unione senza doppioni e spedizioni nuove."""
    def setUp(self):
        self.st = Store(os.path.join(tempfile.mkdtemp(), "s.db"))
        now = time.time()
        sync.import_scan(self.st, {"shipments": [shipment("ZZ12345678", "in_transit", now - 3600)]})

    def test_merge_without_duplicates(self):
        now = time.time()
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
        dl = [
            # stessa GLS, numero senza la sede: si unisce, Parcel dice «in consegna»
            {"carrier_code": "glsit", "tracking_number": "12345678", "description": "Negozio finto", "status_code": 4,
             "events": [{"event": "In consegna", "date": fmt(now - 600), "location": "Città Finta"},
                        {"event": "Partita", "date": fmt(now - 86400)}]},
            # nuova, da consegnare: entra per il titolare dell'account Parcel
            {"carrier_code": "ups", "tracking_number": "1Z999AA10123456784", "description": "Altro negozio", "status_code": 2,
             "timestamp_expected": 1796200000, "timestamp_expected_end": 1796214400, "events": []},
            # già consegnata e mai vista: non entra
            {"carrier_code": "dhl", "tracking_number": "1234567890", "description": "x", "status_code": 0, "events": []},
            # Amazon nuovo: escluso
            {"carrier_code": "amzlit", "tracking_number": "999-1234567-7654321", "description": "x", "status_code": 2, "events": []},
        ]
        changed, new, merged = sync.merge_parcel(self.st, dl, "Mario", {"ups": "UPS"}, now=now)
        self.assertEqual((new, merged, len(changed)), (1, 1, 2))
        rows = {s["carrier"]: s for s in self.st.shipments()}
        self.assertEqual(set(rows), {"glsit", "ups"})
        self.assertEqual((rows["glsit"]["status"], rows["glsit"]["status_text"]), ("out_for_delivery", "In consegna"))
        self.assertEqual([e["text"] for e in self.st.events(rows["glsit"]["id"])], ["In consegna", "Partita"])
        # notizie di Parcel più vecchie della posta: lo stato non torna indietro
        sync.import_scan(self.st, {"shipments": [shipment("ZZ87654321", "out_for_delivery", now)]})
        old = {"carrier_code": "glsit", "tracking_number": "ZZ87654321", "status_code": 2, "events": [{"event": "Partita", "date": fmt(now - 86400)}]}
        self.assertEqual(sync.merge_parcel(self.st, [old], "Mario", now=now)[0], [])
        rows = {s["carrier"] + s["tracking"]: s for s in self.st.shipments()}
        self.assertEqual(rows["glsitZZ87654321"]["status"], "out_for_delivery")
        rows = {s["carrier"]: s for s in self.st.shipments() if s["tracking"] != "ZZ87654321"}
        u = rows["ups"]
        self.assertEqual((u["person"], u["status"], u["shop_name"], u["eta_window"], u["source"]),
                         ("Mario", "in_transit", "Altro negozio", "PT4H0M", "parcel"))
        # seconda lettura uguale: niente cambiamenti, niente push
        self.assertEqual(sync.merge_parcel(self.st, dl, "Mario", now=now + 900)[0], [])
        # Parcel in ritardo su una consegnata dalla posta: lo stato finale resta
        # consegnata secondo Parcel, poi una lettura in ritardo che dice «in transito»: lo stato finale resta
        sync.merge_parcel(self.st, [{**dl[0], "status_code": 0, "events": [{"event": "Consegnata", "date": fmt(now)}]}], "Mario")
        self.assertEqual({s["tracking"]: s["status"] for s in self.st.shipments()}["ZZ12345678"], "delivered")
        sync.merge_parcel(self.st, [{**dl[0], "status_code": 2}], "Mario")
        self.assertEqual({s["tracking"]: s["status"] for s in self.st.shipments()}["ZZ12345678"], "delivered")

    def test_match_ref_tracking_and_dates(self):
        self.assertEqual(sync._parcel_time("2026-12-02 08:10:00"), "2026-12-02T08:10+01:00")
        self.assertEqual(sync._parcel_time("02.12.2026 08:10"), "2026-12-02T08:10+01:00")
        self.assertEqual(sync._parcel_time("boh"), "")
        ships = [{"tracking": "W1234567890", "carrier": "apple", "ref_tracking": "1Z999AA10123456784", "order_number": "W1234567890"}]
        self.assertIs(sync.parcel_match(ships, {"tracking_number": "1Z999AA10123456784"}), ships[0])
        self.assertIs(sync.parcel_match(ships, {"tracking_number": "w1234567890"}), ships[0])
        self.assertIsNone(sync.parcel_match(ships, {"tracking_number": "123"}))


    def test_carrier_date_formats(self):
        # formati veri visti in Parcel il 2/12/2026 (date inventate)
        now = time.mktime((2026, 12, 2, 12, 0, 0, 0, 0, -1))
        P = lambda x: sync._parcel_time(x, now)
        self.assertEqual(P("30.11.2026 21.00"), "2026-11-30T21:00+01:00")
        self.assertEqual(P("October 28 2026 15:15"), "2026-10-28T15:15+01:00")
        self.assertEqual(P("lunedì 30 novembre 12:02"), "2026-11-30T12:02+01:00")
        self.assertEqual(P("mercoledì 2 dicembre "), "2026-12-02T00:00+01:00")
        self.assertEqual(P("giovedì 24 dicembre 9:15"), "2025-12-24T09:15+01:00")   # senza anno e nel futuro: anno prima
        self.assertEqual(P("--//--"), "")

    def test_stale_and_lost(self):
        now = time.time()
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
        dl = [{"carrier_code": "dhl", "tracking_number": "1111111111", "description": "Vecchia", "status_code": 2,
               "events": [{"event": "Spedizione ritirata", "date": fmt(now - 35 * 86400)}]},
              {"carrier_code": "vinted", "tracking_number": "TESTLOST0001", "description": "Persa", "status_code": 2,
               "events": [{"event": "Pacco smarrito", "date": fmt(now - 3 * 86400)},
                          {"event": "L'autista ha il pacco", "date": fmt(now - 30 * 86400)}]}]
        ch, new, merged = sync.merge_parcel(self.st, dl, "Mario", now=now)
        self.assertEqual((new, merged), (1, 0))
        s = next(x for x in self.st.shipments() if x["tracking_norm"] == "TESTLOST0001")
        self.assertEqual(s["status"], "exception")
        self.assertEqual(s["status_text"], "Pacco smarrito")
        # una consegna entrata da Parcel si aggiorna con notizie del corriere più nuove, anche se importata dopo
        dl2 = [{"carrier_code": "bartol", "tracking_number": "TESTBRT00001", "description": "B", "status_code": 2,
                "events": [{"event": "PARTITA", "date": fmt(now - 2 * 86400)}]}]
        sync.merge_parcel(self.st, dl2, "Mario", now=now)
        dl2[0].update(status_code=4, events=[{"event": "IN CONSEGNA", "date": fmt(now - 86400)}] + dl2[0]["events"])
        ch, new, merged = sync.merge_parcel(self.st, dl2, "Mario", now=now + 600)
        s = next(x for x in self.st.shipments() if x["tracking_norm"] == "TESTBRT00001")
        self.assertEqual((s["status"], merged), ("out_for_delivery", 1))


if __name__ == "__main__":
    unittest.main()
