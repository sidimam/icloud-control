"""Prove della 3.59.0: una chiave di Parcel per persona. Chiavi e consegne SINTETICHE, nessuna chiamata a Parcel (Client finto).
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


CHIAVE = "chiaveFinta0123456789abcdef"


class Chiavi(unittest.TestCase):
    def setUp(self):
        A = _app(); self.SH = A.SH; self.d = tempfile.mkdtemp()
        self.p = mock.patch.multiple(self.SH, KIT=self.d, PARCEL_KEY=os.path.join(self.d, "parcel.key"), PARCEL_DIR=os.path.join(self.d, "parcel"),
                                     PARCEL_BUDGET=os.path.join(self.d, "budget.json"), APP_DIR=self.d)
        self.p.start(); os.makedirs(os.path.join(self.d, "state")); self.SH._PST.clear()

    def tearDown(self):
        self.p.stop(); self.SH._PST.clear()

    def test_una_chiave_per_persona(self):
        SH = self.SH
        self.assertEqual(SH.parcel_persons(), []); self.assertFalse(SH.parcel_ready())
        SH.save_parcel_key(CHIAVE, "Sofia"); SH.save_parcel_key(CHIAVE + "x", "Simone")
        self.assertEqual(SH.parcel_persons(), ["Simone", "Sofia"])
        self.assertEqual(oct(os.stat(SH.parcel_key_path("Sofia")).st_mode & 0o777), "0o600")
        self.assertTrue(SH.parcel_status("Sofia")["on"]); self.assertFalse(SH.parcel_status("Maria")["on"])
        self.assertNotIn(CHIAVE, json.dumps(SH.parcel_status("Sofia")))   # la chiave non esce mai
        SH.remove_parcel_key("Sofia")
        self.assertEqual(SH.parcel_persons(), ["Simone"])

    def test_nomi_non_validi(self):
        for bad in ("../x", "a/b", "", ".nascosto", "x" * 61, "Sofia."):
            with self.assertRaises(RuntimeError):
                self.SH.save_parcel_key(CHIAVE, bad)
        with self.assertRaises(RuntimeError):
            self.SH.save_parcel_key("corta", "Sofia")

    def test_chiave_unica_di_prima_va_al_titolare(self):
        SH = self.SH
        open(SH.PARCEL_KEY, "w").write(CHIAVE); open(SH.PARCEL_BUDGET, "w").write("{}")
        with mock.patch.object(SH, "conf", return_value={**SH.DEFAULTS, "parcel_person": "Simone"}):
            self.assertEqual(SH.parcel_persons(), ["Simone"])
        self.assertFalse(os.path.exists(SH.PARCEL_KEY))
        self.assertEqual(open(SH.parcel_key_path("Simone")).read(), CHIAVE)
        self.assertTrue(os.path.exists(SH.parcel_budget_path("Simone")))

    def test_lettura_per_persona(self):
        SH = self.SH
        SH.save_parcel_key(CHIAVE, "Sofia"); SH.save_parcel_key(CHIAVE + "x", "Simone")
        chiamate = []

        class Client:
            def __init__(self, key, budget):
                self.key, self.budget = key, budget

            def deliveries(self, mode):
                chiamate.append((os.path.basename(self.key), os.path.basename(self.budget)))
                if "Simone" in self.key:
                    return {"success": False, "error_message": "chiave non valida"}
                return {"success": True, "deliveries": [{"tracking_number": "X1"}]}

        fake = mock.MagicMock(Client=Client, catalog=lambda p: {})
        merged = []
        with mock.patch.dict(sys.modules, {"bridge.parcel": fake}), mock.patch("bridge.parcel", fake, create=True), \
                mock.patch.object(SH.BSY, "merge_parcel", side_effect=lambda st, d, who, names, log=None: (merged.append(who) or ["o1"], 1, 0)):
            ch = SH.parcel_once(log=lambda *a: None)
            self.assertEqual(SH.parcel_once(log=lambda *a: None), [])   # entro 10 minuti nessuna nuova lettura
        self.assertEqual(sorted(chiamate), [("Simone.key", "parcel-budget-Simone.json"), ("Sofia.key", "parcel-budget-Sofia.json")])
        self.assertEqual(merged, ["Sofia"]); self.assertEqual(ch, ["o1"])   # le consegne vanno alla persona della chiave
        self.assertTrue(SH.parcel_status("Sofia")["ok"])
        self.assertIs(SH.parcel_status("Simone")["ok"], False)
        A = _app()
        with A.app.test_request_context("/"):
            self.assertEqual(A.parcel_view("Simone")["lv"], "bad"); self.assertEqual(A.parcel_view("Sofia")["lv"], "ok")
            self.assertEqual(A.parcel_view("Maria")["lv"], "off")


class Permessi(unittest.TestCase):
    def test_solo_la_propria_persona(self):
        A = _app()
        conf = {"users": {"anna": {"label": "Anna", "container": "iclouddr-anna"}, "bruno": {"label": "Bruno", "container": "iclouddr-bruno"}}}
        cli = A.app.test_client()
        with mock.patch.object(A, "cfg", return_value=conf), mock.patch.object(A, "me", return_value="anna"), \
                mock.patch.object(A.accounts, "is_admin", return_value=False), mock.patch.object(A.accounts, "any_password", return_value=True), mock.patch.object(A, "_own_icloud", return_value="anna"), \
                mock.patch.object(A.SH, "save_parcel_key") as sv:
            r = cli.post("/u/bruno/parcel", data={"parcel_key": CHIAVE})
            self.assertEqual(r.status_code, 403); sv.assert_not_called()
            r = cli.post("/u/anna/parcel", data={"parcel_key": CHIAVE})
            self.assertEqual(r.status_code, 302); sv.assert_called_once_with(CHIAVE, "Anna")


class Api(unittest.TestCase):
    def test_livelli_per_app(self):
        A = _app(); import devices as D
        v = {"sess_lv": "bad", "sess_txt": "sessione", "parcel": {"on": True, "lv": "ok", "lv_txt": "letta"},
             "acct_groups": [{"title": "Gmail", "lv": "warn", "lv_txt": "Drive", "rows": [{"name": "Posta", "lv": "ok", "lv_txt": "x", "paths": ["/segreto"]}]}],
             "accounts": [{"id": "1", "label": "Gmail", "type": "gmail", "lv": "warn", "lv_txt": "Drive", "password": "non-deve-uscire"}]}
        with mock.patch.dict(D._G, {"lv_worst": A.lv_worst}):
            s = D.status_levels(v)
        self.assertEqual(s["level"], "bad")
        self.assertEqual(s["session"], {"level": "bad", "text": "sessione"})
        self.assertEqual(s["groups"][0]["services"], [{"name": "Posta", "level": "ok", "text": "x"}])
        self.assertEqual(s["parcel"], {"on": True, "level": "ok", "text": "letta"})
        self.assertNotIn("non-deve-uscire", json.dumps(s)); self.assertNotIn("/segreto", json.dumps(s))


if __name__ == "__main__":
    unittest.main()
