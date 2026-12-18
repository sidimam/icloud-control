"""Prove della 3.50.0: avvisi, colore della campanella e presa visione. Solo dati SINTETICI (persone e file inventati).
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)
import alerts as AV  # noqa: E402

FILE_GRANDE = {"tipo": "troppo_grande", "nome": "Tesina", "percorso": "Scuola/2025", "file": "Tesina.docx", "creato": "2025-03-04T10:00:00.000Z",
               "modificato": "2026-01-02T08:30:00Z", "dimensione": 52428800, "formato": "docx", "link": "https://docs.google.com/document/d/x/edit"}


class TestLogica(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.p = os.path.join(self.d, "state", "ack.json")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_colore_e_presa_visione(self):
        giallo = {"id": "p/a/drive/troppo-grandi", "level": "warn", "title": "2 file", "text": "t", "items": [FILE_GRANDE]}
        rosso = {"id": "p/fermo", "level": "error", "title": "fermo", "text": "t"}
        self.assertEqual(AV.level([]), "ok")
        self.assertEqual(AV.level(AV.split([giallo], {})[0]), "warn")
        self.assertEqual(AV.level(AV.split([giallo, rosso], {})[0]), "error")
        self.assertEqual(AV.ack(self.p, [giallo, rosso], [rosso["id"], "inesistente"], "simone", now=1000), 1)
        aperti, visti = AV.split([giallo, rosso], AV.load(self.p))
        self.assertEqual(([a["id"] for a in aperti], [a["id"] for a in visti]), ([giallo["id"]], [rosso["id"]]))
        self.assertEqual((visti[0]["ack_by"], visti[0]["ack_at"]), ("simone", 1000))
        self.assertEqual(AV.level(aperti), "warn")
        AV.ack(self.p, [giallo, rosso], [giallo["id"]], "simone")
        self.assertEqual(AV.level(AV.split([giallo, rosso], AV.load(self.p))[0]), "ok")
        # un file in più: l'avviso cambia e torna aperto
        altro = dict(FILE_GRANDE, nome="Altro")
        g2 = dict(giallo, items=[FILE_GRANDE, altro])
        self.assertEqual([a["id"] for a in AV.split([g2, rosso], AV.load(self.p))[0]], [giallo["id"]])
        # cambia solo la nota (giorni che mancano): resta preso visione
        r2 = dict(rosso, note="mancano 2 giorni")
        self.assertEqual(AV.split([r2], AV.load(self.p))[0], [])
        AV.unack(self.p, [rosso["id"]])
        self.assertEqual(len(AV.split([rosso], AV.load(self.p))[0]), 1)

    def test_365_3_presa_visione_che_resta(self):
        """Simone, 18/12/2026: «Quando faccio l'acknowledge di questo avviso, non mi deve riapparire»."""
        righe = {"id": "p/gmail/drive/troppo-grandi", "level": "warn", "title": {"m": "{a2} file", "a": {"a2": 1}}, "text": "t",
                 "items": [dict(FILE_GRANDE, link=FILE_GRANDE["link"] + "?usp=drivesdk")]}
        AV.ack(self.p, [righe], [righe["id"]], "simone", now=1000)
        # dettagli del file cambiati (data, dimensione, parametri del link, testo): resta preso visione
        cambiato = dict(righe, text="altro testo", items=[dict(FILE_GRANDE, modificato="2026-12-18T09:00:00Z", dimensione=None, link=FILE_GRANDE["link"] + "?usp=sharing")])
        self.assertEqual(AV.split([cambiato], AV.load(self.p))[0], [])
        # lo stesso avviso arrivato per un giro senza righe (errore di Google di iclouddr): resta preso visione
        senza = {"id": righe["id"], "level": "warn", "title": "file troppo grandi", "text": "too large to be exported"}
        self.assertEqual(AV.split([senza], AV.load(self.p))[0], [])
        # un file sparito: resta preso visione
        self.assertEqual(AV.split([dict(righe, items=[])], AV.load(self.p))[0], [])
        # un file nuovo: torna aperto; preso visione di nuovo, valgono tutti e due
        nuovo = dict(righe, items=righe["items"] + [dict(FILE_GRANDE, nome="Altro", file="Altro.pptx", link="https://docs.google.com/presentation/d/y/edit")])
        self.assertEqual(len(AV.split([nuovo], AV.load(self.p))[0]), 1)
        AV.ack(self.p, [nuovo], [righe["id"]], "simone")
        self.assertEqual(AV.split([righe], AV.load(self.p))[0], [])
        self.assertEqual(AV.split([nuovo], AV.load(self.p))[0], [])
        # più grave (da giallo a rosso): torna aperto
        self.assertEqual(len(AV.split([dict(nuovo, level="error")], AV.load(self.p))[0]), 1)
        # presa visione salvata prima della 3.65.3 (senza righe): vale ancora solo l'impronta
        vecchia = {righe["id"]: {"fp": AV.fingerprint(righe), "by": "s", "at": 1}}
        self.assertEqual(AV.split([righe], vecchia)[0], [])
        self.assertEqual(len(AV.split([cambiato], vecchia)[0]), 1)
        # un avviso senza righe con testo diverso torna aperto come prima
        AV.ack(self.p, [senza], [senza["id"]], "s")
        d = AV.load(self.p); d[senza["id"]]["keys"] = []
        self.assertEqual(len(AV.split([dict(senza, text="altro errore")], d)[0]), 1)

    def test_prune_dopo_un_giorno(self):
        a = {"id": "x", "level": "warn", "title": "t", "text": ""}
        AV.ack(self.p, [a], ["x"], "s", now=10)
        AV.prune(self.p, [], now=100)            # sparito da poco: la presa visione resta
        self.assertIn("x", AV.load(self.p))
        AV.prune(self.p, [a], now=200)           # tornato: niente più «gone»
        self.assertNotIn("gone", AV.load(self.p)["x"])
        AV.prune(self.p, [], now=300); AV.prune(self.p, [], now=300 + AV.GONE_AFTER + 1)
        self.assertNotIn("x", AV.load(self.p))


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class TestRaccolta(unittest.TestCase):
    """collect_alerts() da un pim-status.json sintetico, poi la pagina /avvisi e la campanella con un profilo di prova."""

    def setUp(self):
        A = self.A = _app()
        self.t = tempfile.mkdtemp()
        self.conf = os.path.join(self.t, "conf-anna"); os.makedirs(self.conf)
        st = {"ok": True, "accounts": {
            "g1": {"drive": {"file": 10, "scaricati": 0, "ok": True, "troppo_grandi": 1, "avvisi": [FILE_GRANDE]}, "errors": {}},
            "o1": {"errors": {"mail": "RuntimeError: mbsync: cartella sparita"}, "error": "x", "error_when": 50},
            "v1": {"errors": {"drive": "RuntimeError: 2 file non scaricati (gli altri sì), per esempio a.docx: HTTP 403 403: This file is too large to be exported."}}}}
        json.dump(st, open(os.path.join(self.conf, "pim-status.json"), "w"))
        self.saved = {k: getattr(A, k) for k in ("cfg", "inspect", "host_to_local", "drive_days", "acc_load")}
        A.cfg = lambda: {"users": {"anna": {"label": "Anna", "type": "iclouddrive", "container": "iclouddr-anna"},
                                   "foto": {"label": "Foto", "container": "icloudpd-foto"}}}
        A.inspect = lambda c, fresh=False: ({"State": {"Running": True}, "Mounts": [{"Destination": "/config", "Source": self.conf}]}
                                            if c == "iclouddr-anna" else {"State": {"Running": False}, "Mounts": []})
        A.host_to_local = lambda p: p
        A.drive_days = lambda local: "2"
        A.acc_load = lambda u: [{"id": "g1", "type": "gmail", "label": "Gmail", "drive": True, "auth": "oauth", "oauth": {"provider": "google"}},
                                {"id": "o1", "type": "outlook", "label": "Outlook", "mail": True},
                                {"id": "v1", "type": "gmail", "label": "Vecchio", "drive": True}]
        A._ALERTS.update(t=0, v=[])
        if os.path.exists(A.ALERTS_ACK):
            os.remove(A.ALERTS_ACK)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.A, k, v)
        self.A._ALERTS.update(t=0, v=[])
        shutil.rmtree(self.t, ignore_errors=True)

    def test_raccolta(self):
        al = {a["id"]: a for a in self.A.collect_alerts(fresh=True)}
        self.assertEqual(al["foto/fermo"]["level"], "error")
        self.assertEqual(al["anna/sessione"]["level"], "warn")
        g = al["anna/g1/drive/troppo-grandi"]
        self.assertEqual((g["level"], g["person"], g["items"][0]["nome"], g["items"][0]["dimensione"]), ("warn", "Anna", "Tesina", 52428800))
        self.assertEqual(al["anna/o1/mail/errore"]["level"], "error")
        self.assertEqual(al["anna/v1/drive/troppo-grandi"]["level"], "warn")   # iclouddr 0.4.2: errore di Google → giallo
        self.assertNotIn("anna/v1/drive/errore", al)

    def test_pagina_campanella_presa_visione(self):
        A = self.A; acc = A.accounts
        json.dump({"seeded": True, "profiles": {"simone": {"role": "admin", "pw": "x"}}}, open(acc.FILE, "w"))
        c = A.app.test_client()
        with c.session_transaction() as s:
            s.update(user="simone", login_ts=time.time(), seen_ts=time.time())
        A.collect_alerts(fresh=True)
        html = c.get("/avvisi").get_data(as_text=True)
        self.assertIn('class="bell error', html)
        for atteso in ("Tesina", "Il mio Drive/Scuola/2025", "04/03/2025", "50,0 MB", "/avvisi/presa-visione", "Gmail di Anna: 1 file troppo grandi"):
            self.assertIn(atteso, html)
        r = c.post("/avvisi/presa-visione", data={"tutti": "1"}, headers={"Origin": "http://localhost"})
        self.assertEqual(r.status_code, 302)
        html = c.get("/avvisi").get_data(as_text=True)
        self.assertIn('class="bell ok', html); self.assertIn("/avvisi/riapri", html)
        c.post("/avvisi/riapri", data={"id": "anna/g1/drive/troppo-grandi"}, headers={"Origin": "http://localhost"})
        self.assertIn('class="bell warn', c.get("/avvisi").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
