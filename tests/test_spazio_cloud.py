"""Prove della 3.56.0: spazio nel cloud (iCloud, Google, OneDrive) nella scheda della persona e avvisi di spazio pieno, da un
pim-status.json SINTETICO come lo scrive iclouddr 0.4.6. Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)

TB, GB = 2 ** 40, 2 ** 30
ICLOUD = {"servizio": "icloud", "usato": 1500 * GB, "totale": 2 * TB, "when": 1_800_000_000,
          "per_tipo": [{"chiave": "photos", "nome": "Photos and Videos", "byte": 600 * GB}, {"chiave": "docs", "nome": "Docs", "byte": 40 * GB}],
          "famiglia": {"byte": 860 * GB, "membri": [{"nome": "Luca", "byte": 800 * GB}, {"nome": "Anna", "byte": 60 * GB}]},
          "quasi_pieno": False, "pieno": False}
GOOGLE = {"servizio": "google", "usato": 15 * GB, "totale": 15 * GB, "when": 1_800_000_000,
          "per_tipo": [{"chiave": "drive", "byte": GB // 4}, {"chiave": "gmail_foto", "byte": 15 * GB - GB // 4}]}
ONEDRIVE = {"servizio": "onedrive", "usato": 5 * GB, "totale": 1024 * GB, "per_tipo": [{"chiave": "onedrive", "byte": 5 * GB}], "when": 1_800_000_000}
ACCS = [{"id": "g1", "type": "gmail", "label": "Gmail", "email": "anna@example.com", "auth": "oauth", "oauth": {"provider": "google"}},
        {"id": "o1", "type": "outlook", "label": "Outlook", "email": "anna@example.net", "auth": "oauth", "oauth": {"provider": "microsoft"}},
        {"id": "i1", "type": "icloud", "label": "iCloud - Anna", "mail": True}]


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class Righe(unittest.TestCase):
    def setUp(self):
        self.A = _app()
        self.ctx = self.A.app.test_request_context("/"); self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def test_icloud_google_onedrive(self):
        ps = {"ok": True, "spazio": ICLOUD, "accounts": {"g1": {"spazio": GOOGLE}, "o1": {"spazio": ONEDRIVE}, "i1": {}}}
        r = {x["key"]: x for x in self.A.cloud_rows("Sofia", ps, ACCS)}
        self.assertEqual(list(r), ["icloud", "g1", "o1"])   # iCloud via IMAP non c'è: il piano lo dà la sessione Apple
        i = r["icloud"]
        self.assertEqual((i["pct"], i["level"]), (73, "ok"))
        self.assertEqual([p[0] for p in i["parts"]], ["Foto e video", "iCloud Drive e documenti", "Altri della famiglia"])
        self.assertIn("Sofia 640.0 GB · Luca 800.0 GB · Anna 60.0 GB", i["info"])
        self.assertEqual(i["free"], 2 * TB - 1500 * GB)
        g = r["g1"]
        self.assertEqual((g["pct"], g["level"], g["sub"]), (100, "bad", "Google"))
        self.assertIn("Gmail, Google Drive e Google Foto", g["info"])
        self.assertEqual((r["o1"]["level"], r["o1"]["sub"]), ("ok", "OneDrive"))

    def test_piu_id_apple_della_stessa_persona(self):
        fam = {"byte": 900 * GB, "membri": [{"nome": "Sofia", "byte": 90 * GB}, {"nome": "Luca", "byte": 800 * GB}, {"nome": "Luca", "byte": 10 * GB}]}
        i = self.A.cloud_rows("Sofia", {"spazio": {**ICLOUD, "famiglia": fam}}, [])[0]
        self.assertIn("Sofia 640.0 GB · Sofia (altro ID Apple) 90.0 GB · Luca 800.0 GB · Luca (altro ID Apple) 10.0 GB", i["info"])

    def test_soglie(self):
        L = self.A.space_level
        self.assertEqual(L({"usato": 84, "totale": 100}), "ok")
        self.assertEqual(L({"usato": 85, "totale": 100}), "warn")
        self.assertEqual(L({"usato": 10, "totale": 100, "quasi_pieno": True}), "warn")
        self.assertEqual(L({"usato": 95, "totale": 100}), "bad")
        self.assertEqual(L({"usato": 1, "totale": 100, "pieno": True}), "bad")

    def test_icloud_non_ancora_letto(self):
        r = self.A.cloud_rows("Sofia", {"ok": False, "accounts": {}}, ACCS)
        self.assertEqual((r[0]["key"], r[0]["total"]), ("icloud", 0))
        self.assertIn("sessione Apple", r[0]["note"])
        self.assertEqual(self.A.cloud_rows("Sofia", {}, ACCS, pim_on=False), [])

    def test_errore_di_lettura_nei_dettagli(self):
        ps = {"spazio": ICLOUD, "accounts": {"g1": {"spazio": GOOGLE, "spazio_errore": "HTTPErrore: 403 insufficient scopes"}}}
        g = [x for x in self.A.cloud_rows("Sofia", ps, ACCS) if x["key"] == "g1"][0]
        self.assertIn("Ultima lettura non riuscita: 403 insufficient scopes", g["info"])

    def test_scheda_html(self):
        A = self.A
        ps = {"ok": True, "spazio": ICLOUD, "accounts": {"g1": {"spazio": GOOGLE}}}
        u = {"name": "anna", "label": "Sofia", "exists": True, "type": "iclouddrive", "running": True, "acct_groups": [], "photo_libs": [],
             "cloud": A.cloud_rows("Sofia", ps, ACCS), "storage": [], "cycles": [], "autoheal": None}
        from flask import render_template_string
        html = render_template_string('{% include "_user_card.html" %}', u=u, fmt_size=A._fmt_size)
        self.assertIn("Spazio nel cloud", html)
        self.assertIn('<span class="tag bad">100%</span>', html)
        self.assertIn("15.0 GB di 15.0 GB", html)
        self.assertIn("Dettagli dello spazio di Gmail", html)


class Avvisi(unittest.TestCase):
    def setUp(self):
        A = self.A = _app()
        self.t = tempfile.mkdtemp()
        self.saved = {k: getattr(A, k) for k in ("cfg", "inspect", "host_to_local", "drive_days", "acc_load")}
        self.confs = {}
        for p in ("anna", "luca"):
            d = os.path.join(self.t, p); os.makedirs(d); self.confs["iclouddr-" + p] = d
        full_icloud = {**ICLOUD, "usato": int(2 * TB * 0.93)}
        json.dump({"ok": True, "spazio": full_icloud, "accounts": {"g1": {"spazio": GOOGLE, "errors": {}}, "o1": {"spazio": ONEDRIVE, "errors": {}}}},
                  open(os.path.join(self.confs["iclouddr-anna"], "pim-status.json"), "w"))
        json.dump({"ok": True, "spazio": full_icloud, "accounts": {}}, open(os.path.join(self.confs["iclouddr-luca"], "pim-status.json"), "w"))
        A.cfg = lambda: {"users": {"anna": {"label": "Anna", "type": "iclouddrive", "container": "iclouddr-anna"},
                                   "luca": {"label": "Luca", "type": "iclouddrive", "container": "iclouddr-luca"}}}
        A.inspect = lambda c, fresh=False: {"State": {"Running": True}, "Mounts": [{"Destination": "/config", "Source": self.confs[c]}]}
        A.host_to_local = lambda p: p
        A.drive_days = lambda local: ""
        A.acc_load = lambda u: ACCS if u["label"] == "Anna" else []
        A._ALERTS.update(t=0, v=[])

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.A, k, v)
        self.A._ALERTS.update(t=0, v=[])
        shutil.rmtree(self.t, ignore_errors=True)

    def test_spazio_pieno_e_famiglia_una_volta(self):
        al = {a["id"]: a for a in self.A.collect_alerts(fresh=True) if a.get("kind") == "spazio"}
        self.assertEqual(sorted(al), ["anna/g1/spazio", "famiglia/icloud/spazio"])   # OneDrive all'1%: niente avviso
        self.assertEqual(al["anna/g1/spazio"]["level"], "error")   # Google al 100%
        self.assertEqual(al["famiglia/icloud/spazio"]["level"], "warn")   # 93%, un solo avviso per il piano condiviso
        with self.A.app.test_request_context("/"):
            self.assertEqual(self.A.tr(al["anna/g1/spazio"]["title"]), "Spazio Gmail di Anna pieno")
            self.assertEqual(self.A.tr(al["famiglia/icloud/spazio"]["title"]), "Spazio iCloud della famiglia quasi pieno")
            self.assertIn("93%", self.A.tr(al["famiglia/icloud/spazio"]["note"]))


if __name__ == "__main__":
    unittest.main()
