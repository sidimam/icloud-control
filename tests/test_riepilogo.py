"""Prove della 3.51.0: GET /api/sicurezza/riepilogo per Homepage. Token SINTETICO, nessun dato vero.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, re, shutil, sys, tempfile, unittest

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


class TestRiepilogo(unittest.TestCase):
    TOK = "token-di-prova-" + "x" * 30

    def setUp(self):
        self.A = _app(); self.c = self.A.app.test_client()
        json.dump({"seeded": True, "profiles": {"simone": {"role": "admin", "pw": "x"}}}, open(self.A.accounts.FILE, "w"))
        self.A.FAILS.clear(); self.old_fail = self.A._fail
        self.A._fail = lambda: self.A.FAILS.setdefault(self.A._ip(), []).append(__import__("time").time())   # senza la pausa di 1 s
        os.environ.pop("POSTURE_TOKEN", None)

    def tearDown(self):
        self.A._fail = self.old_fail; self.A.FAILS.clear(); os.environ.pop("POSTURE_TOKEN", None)

    def test_senza_token_non_esiste(self):
        self.assertEqual(self.c.get("/api/sicurezza/riepilogo", headers={"Authorization": "Bearer " + self.TOK}).status_code, 404)

    def test_token_sbagliato_401_e_conta(self):
        os.environ["POSTURE_TOKEN"] = self.TOK
        for h in ({}, {"Authorization": "Bearer sbagliato"}, {"Authorization": self.TOK}):
            r = self.c.get("/api/sicurezza/riepilogo", headers=h)
            self.assertEqual(r.status_code, 401); self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertEqual(len(self.A.FAILS[next(iter(self.A.FAILS))]), 3)
        self.assertNotIn("Set-Cookie", r.headers)

    def test_solo_numeri_e_stesso_calcolo(self):
        os.environ["POSTURE_TOKEN"] = self.TOK
        r = self.c.get("/api/sicurezza/riepilogo", headers={"Authorization": "Bearer " + self.TOK})
        self.assertEqual(r.status_code, 200); self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        d = r.get_json()
        self.assertEqual(set(d), {"app", "versione", "punteggio", "livello", "ok", "attenzione", "problemi", "quando"})
        self.assertEqual(d["app"], "iCloud Control")
        self.assertRegex(d["quando"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        with self.A.app.test_request_context("/api/sicurezza/riepilogo"):
            p = self.A.posture()
        self.assertEqual((d["punteggio"], d["livello"]), (p["punteggio"], p["livello"]))
        self.assertEqual(d["ok"] + d["attenzione"] + d["problemi"], len(p["controlli"]))
        # le altre pagine restano chiuse anche con il token
        self.assertEqual(self.c.get("/admin/sicurezza.json", headers={"Authorization": "Bearer " + self.TOK}).status_code, 302)

    def test_versione_uguale_al_changelog(self):
        """APP_VERSION va alzata a ogni versione: deve essere quella dell'ultima voce del changelog."""
        top = re.search(r"\*\*(\d+\.\d+\.\d+)", open(os.path.join(ROOT, "changelog.md")).read()).group(1)
        self.assertEqual(self.A.APP_VERSION, top)


if __name__ == "__main__":
    unittest.main()
