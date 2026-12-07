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

    def test_ambito_iclouddr(self):
        """3.52.0: ?ambito=iclouddr dà lo stesso contratto con i soli controlli dei container iclouddr."""
        os.environ["POSTURE_TOKEN"] = self.TOK
        h = {"Authorization": "Bearer " + self.TOK}
        d = self.c.get("/api/sicurezza/riepilogo?ambito=iclouddr", headers=h).get_json()
        self.assertEqual(d["app"], "iclouddr")
        with self.A.app.test_request_context("/"):
            p = self.A.posture()
        sub = self.A.PO.riassunto([x for x in p["controlli"] if x["area"] == "iclouddr"])
        self.assertEqual((d["punteggio"], d["livello"], d["ok"] + d["attenzione"] + d["problemi"]),
                         (sub["punteggio"], sub["livello"], sum(1 for x in p["controlli"] if x["area"] == "iclouddr")))
        self.assertEqual(self.c.get("/api/sicurezza/riepilogo?ambito=altro", headers=h).status_code, 404)
        self.assertEqual(self.c.get("/api/sicurezza/riepilogo?ambito=iclouddr").status_code, 401)

    def test_etichetta_solo_admin(self):
        """3.52.0, punto 4: un profilo «Utente» non rinomina la propria persona; un amministratore non crea doppioni."""
        import time
        A = self.A; saved = {k: getattr(A, k) for k in ("cfg", "inspect", "save", "sh", "yaml_set", "host_to_local", "_own_icloud")}
        c = {"users": {"anna": {"label": "Anna", "type": "iclouddrive", "container": "iclouddr-anna"},
                       "bea": {"label": "Bea", "type": "iclouddrive", "container": "iclouddr-bea"}}, "aliases": {}}
        salvati = []
        A.cfg = lambda: c; A.inspect = lambda *a, **k: {"Mounts": [], "State": {"Running": True}}
        A.save = lambda x: salvati.append(json.loads(json.dumps(x))); A.sh = lambda *a, **k: (0, "", "")
        A.yaml_set = lambda *a, **k: None; A.host_to_local = lambda p: p; A._own_icloud = lambda: "anna"
        try:
            json.dump({"seeded": True, "profiles": {"simone": {"role": "admin", "pw": "x"}, "anna": {"role": "user", "pw": "x"}}},
                      open(A.accounts.FILE, "w"))
            for who in ("anna", "simone"):
                cl = A.app.test_client()
                with cl.session_transaction() as s:
                    s.update(user=who, login_ts=time.time(), seen_ts=time.time())
                cl.post("/u/anna/settings", data={"label": "Bea"}, headers={"Origin": "http://localhost"})
                self.assertEqual(c["users"]["anna"]["label"], "Anna", who)   # «Utente»: rifiutato; admin: doppione rifiutato
            cl.post("/u/anna/settings", data={"label": "Anna Maria"}, headers={"Origin": "http://localhost"})
            self.assertEqual(c["users"]["anna"]["label"], "Anna Maria")   # l'amministratore la cambia
        finally:
            for k, v in saved.items(): setattr(A, k, v)

    def test_versione_uguale_al_changelog(self):
        """APP_VERSION va alzata a ogni versione: deve essere quella dell'ultima voce del changelog."""
        top = re.search(r"\*\*(\d+\.\d+\.\d+)", open(os.path.join(ROOT, "changelog.md")).read()).group(1)
        self.assertEqual(self.A.APP_VERSION, top)


if __name__ == "__main__":
    unittest.main()
