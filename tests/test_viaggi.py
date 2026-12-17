"""Prove della 3.60.0: Viaggi e WAF di Cloudflare. Regole e token SINTETICI, nessuna chiamata a Cloudflare (API finta).
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import copy, datetime, json, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)
import viaggi as VG   # noqa: E402

TOKEN = "tokenFintoCloudflare0123456789abcdefXYZ"
D = datetime.date
ORIG1 = '(ip.src.country ne "IT" or cf.threat_score gt 10) and not http.request.uri.path contains "/v1/"'
ORIG2 = '(not ip.src.country in {"IT" "SM"}) and http.host eq "id.example.it"'


class FakeCF:
    """Ruleset http_request_firewall_custom con due regole sul paese e una che non c'entra."""

    def __init__(self):
        self.rules = [
            {"id": "r1", "version": "3", "action": "block", "description": "Home Services solo Italia", "enabled": True,
             "expression": ORIG1, "last_updated": "x", "ref": "r1"},
            {"id": "r2", "version": "1", "action": "block", "description": "Solo Pocket ID da fuori", "enabled": True,
             "expression": ORIG2, "ref": "r2"},
            {"id": "r3", "version": "1", "action": "skip", "description": "Kuma", "enabled": True,
             "expression": 'ip.src.country eq "IT" and http.host eq "k.example.it"', "action_parameters": {"ruleset": "current"}},
        ]
        self.patches = []; self.fail = None

    def __call__(self, method, path, tok, body=None, timeout=30):
        assert tok == TOKEN
        if self.fail:
            raise VG.CFError(self.fail)
        if method == "GET" and path.startswith("/zones?"):
            return {"success": True, "result": [{"id": "z1", "name": "example.it"}]}
        if method == "GET" and path.endswith("/entrypoint"):
            return {"success": True, "result": {"id": "rs1", "rules": copy.deepcopy(self.rules)}}
        if method == "PATCH":
            rid = path.rsplit("/", 1)[1]
            self.patches.append((rid, body))
            for r in self.rules:
                if r["id"] == rid:
                    r["expression"] = body["expression"]
            return {"success": True, "result": {"id": "rs1", "rules": copy.deepcopy(self.rules)}}
        raise AssertionError((method, path))


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = mock.patch.multiple(VG, STATE=os.path.join(self.d, "state", "viaggi.json"), TOKEN_DIR=os.path.join(self.d, "cf"),
                                     TOKEN_FILE=os.path.join(self.d, "cf", "waf.token"))
        self.p.start()
        self.env = mock.patch.dict(os.environ, {"CLOUDFLARE_WAF_TOKEN": ""}); self.env.start()

    def tearDown(self):
        self.p.stop(); self.env.stop(); shutil.rmtree(self.d, ignore_errors=True)


class Espressioni(Base):
    def test_apre_e_richiude_identico(self):
        a = VG.rebuild(ORIG1, ['ip.src.country ne "IT"'], ["MY", "CN"])
        self.assertEqual(a, '(not ip.src.country in {"IT" "CN" "MY"} or cf.threat_score gt 10) and not http.request.uri.path contains "/v1/"')
        self.assertEqual(VG.rebuild(a, ['ip.src.country ne "IT"'], ["MY", "CN"]), a)   # idempotente
        self.assertEqual(VG.rebuild(a, ['ip.src.country ne "IT"'], []), ORIG1)          # fine del viaggio: identico
        self.assertEqual(VG.countries_of(a), ["IT", "CN", "MY"])

    def test_base_originale_conservata(self):
        a = VG.rebuild(ORIG2, ['not ip.src.country in {"IT" "SM"}'], ["MY"])
        self.assertIn('{"IT" "MY" "SM"}', a)
        self.assertEqual(VG.rebuild(a, ['not ip.src.country in {"IT" "SM"}'], []), ORIG2)

    def test_piu_parti_e_campo_vecchio(self):
        e = '(ip.geoip.country ne "IT" and x) or (ip.src.country != "IT" and y)'
        terms = [m.group(0) for m in VG.home_terms(e)]
        a = VG.rebuild(e, terms, ["SG"])
        self.assertEqual(a, '(not ip.geoip.country in {"IT" "SG"} and x) or (not ip.src.country in {"IT" "SG"} and y)')
        self.assertEqual(VG.rebuild(a, terms, []), e)

    def test_regole_senza_casa_ignorate(self):
        self.assertEqual(VG.home_terms('ip.src.country eq "IT"'), [])
        self.assertEqual(VG.home_terms('ip.src.country ne "FR"'), [])

    def test_bandiere(self):
        self.assertEqual(VG.flag("my"), "🇲🇾"); self.assertEqual(VG.flag("T1"), ""); self.assertEqual(VG.flag("ITA"), "")
        self.assertEqual(VG.flags(["CN", "MY"]), "🇨🇳 CN, 🇲🇾 MY")

    def test_paesi(self):
        self.assertEqual(VG.parse_countries("my, cn;sg it"), ["CN", "MY", "SG"])
        for bad in ("T1", "MYS", "1A"):
            with self.assertRaises(ValueError):
                VG.parse_countries(bad)


class Date(Base):
    def test_margine_di_un_giorno(self):
        t = {"start": "2026-12-23", "end": "2027-01-04", "countries": ["MY", "CN"]}
        self.assertEqual(VG.trip_state(t, D(2026, 12, 21)), "future")
        self.assertEqual(VG.trip_state(t, D(2026, 12, 22)), "active")
        self.assertEqual(VG.trip_state(t, D(2027, 1, 5)), "active")
        self.assertEqual(VG.trip_state(t, D(2027, 1, 6)), "past")
        self.assertEqual(VG.allowed([t], D(2027, 1, 1)), (["CN", "MY"], D(2027, 1, 5)))

    def test_viaggio_non_valido(self):
        with self.assertRaises(ValueError):
            VG.add_trip("2099-01-10", "2099-01-05", "MY")
        with self.assertRaises(ValueError):
            VG.add_trip("2099-01-01", "2099-01-05", "IT")
        with self.assertRaises(ValueError):
            VG.add_trip("2000-01-01", "2000-01-05", "MY")


class Allineamento(Base):
    def setUp(self):
        super().setUp()
        self.cf = FakeCF(); self.c = mock.patch.object(VG, "_call", self.cf); self.c.start()
        os.environ["CLOUDFLARE_WAF_TOKEN"] = TOKEN
        self.msg = []

    def tearDown(self):
        self.c.stop(); super().tearDown()

    def sync(self, day):
        return VG.sync(self.msg.append, log=lambda x: None, today=day)

    def test_giro_completo(self):
        with mock.patch.object(VG, "kick"):
            t = VG.add_trip("2099-12-23", "2100-01-04", ["MY", "CN"], "Malesia")
        r = self.sync(D(2099, 12, 1))                       # prima del viaggio: niente da fare
        self.assertTrue(r["ok"]); self.assertEqual(self.cf.patches, []); self.assertEqual(self.msg, [])
        self.assertEqual(r["countries"], ["IT"]); self.assertEqual(r["other"], ["Kuma"])
        r = self.sync(D(2099, 12, 22))                      # giorno prima: apre
        self.assertEqual(len(self.cf.patches), 2)
        rid, body = self.cf.patches[0]
        self.assertEqual(rid, "r1"); self.assertEqual(body["action"], "block"); self.assertEqual(body["description"], "Home Services solo Italia")
        self.assertNotIn("id", body); self.assertNotIn("version", body); self.assertNotIn("last_updated", body)
        self.assertEqual(r["countries"], ["IT", "CN", "MY"])
        self.assertEqual(len(self.msg), 1); self.assertIn("🇨🇳 CN, 🇲🇾 MY fino al 5/1", self.msg[0]); self.assertIn("«Malesia»", self.msg[0]); self.assertIn("attivate", self.msg[0])
        b = VG.load()["backup"]
        self.assertEqual(b["r1"]["expression"], ORIG1); self.assertEqual(b["r2"]["terms"], ['not ip.src.country in {"IT" "SM"}'])
        self.sync(D(2099, 12, 30))                          # durante: nessuna scrittura, nessun messaggio
        self.assertEqual(len(self.cf.patches), 2); self.assertEqual(len(self.msg), 1)
        r = self.sync(D(2100, 1, 6))                        # dopo: richiude, identico all'originale
        self.assertEqual(len(self.cf.patches), 4)
        self.assertEqual(self.cf.rules[0]["expression"], ORIG1); self.assertEqual(self.cf.rules[1]["expression"], ORIG2)
        self.assertEqual(r["countries"], ["IT"]); self.assertIn("richiuse", self.msg[1]); self.assertIn("🇮🇹", self.msg[1])
        self.assertEqual(self.cf.rules[2]["action_parameters"], {"ruleset": "current"})
        with mock.patch.object(VG, "kick"):
            self.assertTrue(VG.remove_trip(t["id"]))

    def test_rimuovere_il_viaggio_richiude(self):
        today = datetime.date.today()
        with mock.patch.object(VG, "kick"):
            t = VG.add_trip(today.isoformat(), today.isoformat(), "SG")
        self.sync(today); self.assertIn("SG", self.cf.rules[0]["expression"])
        with mock.patch.object(VG, "kick"):
            VG.remove_trip(t["id"])
        self.sync(today); self.assertEqual(self.cf.rules[0]["expression"], ORIG1)

    def test_richiudi_subito_e_riapri(self):
        today = datetime.date.today()
        with mock.patch.object(VG, "kick"):
            VG.add_trip(today.isoformat(), today.isoformat(), "MY")
        self.sync(today); self.assertIn('"MY"', self.cf.rules[0]["expression"])
        with mock.patch.object(VG, "kick"):
            VG.set_paused(True)
        r = self.sync(today)
        self.assertEqual(self.cf.rules[0]["expression"], ORIG1); self.assertEqual(r["countries"], ["IT"])
        v = VG.view(); self.assertTrue(v["paused"]); self.assertEqual(v["trip_countries"], ["MY"]); self.assertEqual(v["extra"], [])
        self.assertIn("richiuse", self.msg[-1]); self.assertEqual(len(VG.load()["trips"]), 1)
        with mock.patch.object(VG, "kick"):
            VG.set_paused(False)
        self.sync(today); self.assertIn('"MY"', self.cf.rules[0]["expression"]); self.assertFalse(VG.view()["paused"])

    def test_errore_annunciato_una_volta(self):
        self.cf.fail = "Cloudflare: 10000: Authentication error"
        r = self.sync(D(2099, 1, 1)); self.sync(D(2099, 1, 1))
        self.assertFalse(r["ok"]); self.assertEqual(len(self.msg), 1); self.assertIn("Authentication error", self.msg[0]); self.assertIn("🇮🇹 IT", self.msg[0])

    def test_senza_token(self):
        os.environ["CLOUDFLARE_WAF_TOKEN"] = ""
        today = datetime.date.today()
        self.sync(today); self.assertEqual(self.msg, [])     # nessun viaggio: niente avviso
        with mock.patch.object(VG, "kick"):
            VG.add_trip(today.isoformat(), today.isoformat(), "MY")
        self.sync(today); self.sync(today)
        self.assertEqual(len(self.msg), 1); self.assertIn("manca il token", self.msg[0]); self.assertIn("🇲🇾 MY", self.msg[0])
        self.assertEqual(VG.view()["level"], "warn")

    def test_token_mai_in_vista(self):
        self.sync(datetime.date.today())
        self.assertNotIn(TOKEN, json.dumps(VG.view(), default=str))
        self.assertNotIn(TOKEN, open(VG.STATE).read())

    def test_salva_token_dopo_la_prova(self):
        os.environ["CLOUDFLARE_WAF_TOKEN"] = ""
        with mock.patch.object(VG, "kick"):
            z, n = VG.save_token(TOKEN)
        self.assertEqual((z, n), ("example.it", 2))
        self.assertEqual(oct(os.stat(VG.TOKEN_FILE).st_mode & 0o777), "0o600")
        # la prova di modifica riscrive una regola IDENTICA
        self.assertEqual(len(self.cf.patches), 1); self.assertEqual(self.cf.patches[0][1]["expression"], ORIG1)
        self.assertEqual(self.cf.rules[0]["expression"], ORIG1)
        ck = VG.view()["check"]; self.assertTrue(ck["ok"]); self.assertTrue(ck["write"]); self.assertEqual(ck["zone"], "example.it")
        self.assertNotIn(TOKEN, json.dumps(VG.view(), default=str))
        with self.assertRaises(ValueError):
            VG.save_token("corto")
        self.cf.fail = "Cloudflare: 9109: Unauthorized"
        with self.assertRaises(ValueError):
            VG.verify_token()
        self.assertFalse(VG.view()["check"]["ok"])
        with mock.patch.object(VG, "kick"):
            VG.remove_token()
        self.assertFalse(VG.view()["token"]); self.assertEqual(VG.view()["check"], {})

    def test_id_zona_se_il_token_non_elenca_le_zone(self):
        os.environ["CLOUDFLARE_WAF_TOKEN"] = ""
        cf = self.cf; orig = cf.__call__
        def no_list(method, path, tok, body=None, timeout=30):
            if path.startswith("/zones?"):
                raise VG.CFError("Cloudflare: 9109: Unauthorized to access requested resource")
            return orig(method, path, tok, body, timeout)
        with mock.patch.object(VG, "_call", no_list), mock.patch.object(VG, "kick"):
            with self.assertRaises(ValueError) as e:
                VG.save_token(TOKEN, "", log=lambda x: None)
            self.assertIn("ID della zona", str(e.exception))
            self.assertIn("ID della zona", VG.view()["check"]["error"]); self.assertFalse(VG.view()["token"])
            with self.assertRaises(ValueError):
                VG.save_token(TOKEN, "non-esadecimale", log=lambda x: None)
            z, n = VG.save_token(TOKEN, "0123456789abcdef0123456789ABCDEF", log=lambda x: None)
        self.assertEqual(n, 2); self.assertEqual(VG.view()["zone_id"], "0123456789abcdef0123456789abcdef")
        self.assertTrue(VG.view()["check"]["ok"])

    def test_token_incollato_male(self):
        os.environ["CLOUDFLARE_WAF_TOKEN"] = ""
        righe = []
        with self.assertRaises(ValueError):
            VG.save_token("abc def " + "x" * 30, log=righe.append)
        self.assertIn("spazi", VG.view()["check"]["error"]); self.assertNotIn("xxxxxxxx", righe[0])

    def test_token_non_valido_non_si_salva(self):
        os.environ["CLOUDFLARE_WAF_TOKEN"] = ""
        self.cf.fail = "Cloudflare: 10000: Authentication error"
        with self.assertRaises(ValueError):
            VG.save_token(TOKEN)
        self.assertFalse(os.path.exists(VG.TOKEN_FILE))


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class Api(Base):
    def test_solo_amministratore(self):
        A = _app(); import devices as Dv
        cli = Dv.api.test_client()
        with mock.patch.object(Dv, "_device", return_value={"id": "d1", "profile": "anna"}), \
                mock.patch.object(Dv, "is_admin", return_value=False):
            self.assertEqual(cli.get("/v1/viaggi").status_code, 403)
            self.assertEqual(cli.post("/v1/viaggi", json={"start": "2099-01-01", "end": "2099-01-02", "countries": ["MY"]}).status_code, 403)
        with mock.patch.object(Dv, "_device", return_value={"id": "d1", "profile": "admin"}), \
                mock.patch.object(Dv, "is_admin", return_value=True), mock.patch.object(VG, "kick"), mock.patch.object(Dv, "audit"):
            r = cli.post("/v1/viaggi", json={"start": "2099-01-01", "end": "2099-01-02", "countries": ["MY"], "note": "prova"})
            self.assertEqual(r.status_code, 200); j = r.get_json()
            self.assertEqual(j["trips"][0]["countries"], ["MY"]); self.assertNotIn("names", j); self.assertIn("text", j)
            self.assertEqual(cli.post("/v1/viaggi", json={"start": "x", "end": "y", "countries": ["MY"]}).status_code, 400)
            self.assertEqual(cli.delete("/v1/viaggi/" + j["trip"]["id"]).status_code, 200)
            self.assertEqual(cli.delete("/v1/viaggi/nessuno").status_code, 404)
            with mock.patch.object(VG, "sync", return_value={"ok": True, "countries": ["IT"]}), mock.patch.dict(Dv._G, {"_vg_notify": lambda m: None}):
                r = cli.post("/v1/viaggi/richiudi", json={"on": True}); self.assertEqual(r.status_code, 200)
                self.assertTrue(r.get_json()["paused"])
                r = cli.post("/v1/viaggi/richiudi", json={"on": False}); self.assertFalse(r.get_json()["paused"])

    def test_sezione_in_amministrazione(self):
        A = _app()
        with A.app.test_request_context("/account"):
            html = A.render_template("_admin_sections.html", **{**self._ctx(A), "vg": VG.view()})
        self.assertIn('id="viaggi"', html); self.assertIn("Aggiungi viaggio", html)
        self.assertIn('id="impostazioni"', html); self.assertIn("Token API Cloudflare", html)
        self.assertIn('action="/admin/impostazioni"', html); self.assertNotIn('name="token" value', html)

    def test_token_impostato_si_puo_sostituire(self):
        # 3.61.1: «Token API non è più modificabile una volta impostato». Il campo resta e la riga di Viaggi porta al campo.
        os.makedirs(VG.TOKEN_DIR, exist_ok=True)
        with open(VG.TOKEN_FILE, "w") as f:
            f.write(TOKEN)
        A = _app()
        with A.app.test_request_context("/account"):
            html = A.render_template("_admin_sections.html", **{**self._ctx(A), "vg": VG.view()})
        self.assertIn('id="cf-t"', html); self.assertIn("Sostituisci il token", html)
        self.assertIn('href="#cf-t"', html); self.assertIn("Modifica", html); self.assertNotIn(TOKEN, html)

    def _ctx(self, A):
        with mock.patch.object(A, "me", return_value="admin"):
            try:
                return A._admin_ctx()
            except Exception:
                return {}


if __name__ == "__main__":
    unittest.main()
