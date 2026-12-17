"""Prove delle correzioni di sicurezza della 3.45.0 (audit del 5/12/2026): C1 (Apple ID → comandi), A2 (nessuna password),
M5 (profili nuovi). Solo dati SINTETICI. Si lanciano nell'immagine (servono Flask, pyotp, qrcode):
docker run --rm -v "$PWD":/src -w /src --entrypoint python3 ghcr.io/sidimam/icloud-control:latest -m unittest discover -s tests"""
import json, os, shutil, stat, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)

MALEVOLI = ["x$(touch /tmp/pwned)@icloud.com", "a`id`@icloud.com", "a@icloud.com; reboot", "a@icloud.com\nreboot",
            "a@icloud.com' || true '", 'a"@icloud.com', "a @icloud.com", "--help", "", "a@b", "$(id)", "a@icloud.com&"]
BUONI = ["simone.dimambro@icloud.com", "Nome.Cognome+x@me.com", "a_b-c@mail.example.co.uk", "+393331234567", "3331234567"]


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class TestAppleID(unittest.TestCase):
    def test_validazione(self):
        A = _app()
        for a in BUONI:
            self.assertTrue(A.valid_apple(a), a)
        for a in MALEVOLI:
            self.assertFalse(A.valid_apple(a), repr(a))

    def test_bot_sh_stessa_regola(self):
        """bot.sh ha la sua valid_apple in bash: stesse risposte di quella in Python."""
        fn = [l for l in open(os.path.join(ROOT, "bot.sh")) if l.startswith("valid_apple()")]
        self.assertEqual(len(fn), 1)
        for a, atteso in [(x, True) for x in BUONI] + [(x, False) for x in MALEVOLI]:
            r = subprocess.run(["bash", "-c", fn[0] + '\nvalid_apple "$1"', "_", a], capture_output=True)
            self.assertEqual(r.returncode == 0, atteso, repr(a))

    def test_start_auth_rifiuta_prima_di_eseguire(self):
        A = _app(); chiamate = []
        orig = A.sh
        A.sh = lambda *a, **k: chiamate.append(a) or (0, "", "")
        try:
            for a in MALEVOLI:
                with self.assertRaises(ValueError):
                    A.d_start_auth("iclouddr-prova", a)
            self.assertEqual(chiamate, [])
            st, _msg = A.d_set_password("iclouddr-prova", "x$(id)@icloud.com", "una-password")
            self.assertEqual(st, "error"); self.assertEqual(chiamate, [])
        finally:
            A.sh = orig

    def test_start_auth_apple_id_come_argomento(self):
        """L'Apple ID non sta mai nel testo del comando: arriva a «sh -c» come $1, separato."""
        A = _app(); chiamate = []
        orig = A.sh
        A.sh = lambda args, *a, **k: chiamate.append(args) or (0, "", "")
        try:
            A.d_start_auth("iclouddr-prova", "persona@icloud.com", force=True)
        finally:
            A.sh = orig
        # 3.57.1: prima la guardia «un accesso alla volta» (comando a sé, senza Apple ID), poi il lancio
        self.assertEqual(len(chiamate), 2)
        self.assertNotIn("persona@icloud.com", " ".join(chiamate[0]))
        args = chiamate[1]
        self.assertIsInstance(args, list)
        self.assertEqual(args[:5], ["docker", "exec", "iclouddr-prova", "sh", "-c"])
        self.assertNotIn("persona@icloud.com", args[5])
        self.assertEqual(args[6:], ["sh", "persona@icloud.com", A.NEW_SESS])


class TestSenzaShell(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        # finto «docker»: «docker exec <container> prog args…» esegue prog args… qui, come farebbe dentro il container
        fake = os.path.join(self.d, "docker")
        with open(fake, "w") as h:
            h.write('#!/bin/sh\n[ "$1" = exec ] || exit 0\nshift; shift\nexec "$@"\n')
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        self.path = os.environ["PATH"]; os.environ["PATH"] = self.d + os.pathsep + self.path

    def tearDown(self):
        os.environ["PATH"] = self.path; shutil.rmtree(self.d, ignore_errors=True)

    def test_sh_rifiuta_le_stringhe(self):
        A = _app()
        with self.assertRaises(TypeError):
            A.sh("echo ciao")

    def test_argomenti_mai_eseguiti(self):
        """Un valore con $(…), backtick, ; e a capo passa a «sh -c» come $1: viene scritto così com'è, non eseguito."""
        A = _app(); segno = os.path.join(self.d, "eseguito")
        for v in (f"x$(touch {segno})", f"x`touch {segno}`", f"x; touch {segno}", f"x\ntouch {segno}"):
            out = os.path.join(self.d, "out")
            rc, _o, _e = A.dexec("finto", 'printf "%s" "$1" > "$2"', args=(v, out))
            self.assertEqual(rc, 0)
            self.assertFalse(os.path.exists(segno), repr(v))
            self.assertEqual(open(out).read(), v)

    def test_nome_container_non_e_comando(self):
        A = _app(); segno = os.path.join(self.d, "eseguito")
        A.sh(["docker", "restart", f"c; touch {segno}"])
        A.inspect(f"c$(touch {segno})", fresh=True)
        self.assertFalse(os.path.exists(segno))


class TestProfili(unittest.TestCase):
    def setUp(self):
        A = _app(); self.A = A; acc = A.accounts
        self.old = acc.FILE; self.d = tempfile.mkdtemp()
        acc.FILE = os.path.join(self.d, "profiles.json"); acc._CACHE.update(k=None, d={}, broken=False)
        self.wiz = A.setup_wizard.active; A.setup_wizard.active = lambda: False

    def tearDown(self):
        acc = self.A.accounts; acc.FILE = self.old; acc._CACHE.update(k=None, d={}, broken=False)
        self.A.setup_wizard.active = self.wiz; shutil.rmtree(self.d, ignore_errors=True)

    def test_file_rovinato_chiude_tutto(self):
        open(self.A.accounts.FILE, "w").write("{non è json")
        c = self.A.app.test_client()
        for p in ("/", "/files", "/account", "/login"):
            self.assertEqual(c.get(p).status_code, 503, p)
        self.assertEqual(c.get("/healthz").status_code, 200)

    def test_avvio_non_riscrive_il_file_rovinato(self):
        f = self.A.accounts.FILE
        with open(f, "w") as h:
            h.write("{non è json")
        self.A.accounts.bootstrap("")
        self.assertEqual(open(f).read(), "{non è json")

    def test_nessuna_password_chiude_tutto(self):
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": ""}}}, open(self.A.accounts.FILE, "w"))
        c = self.A.app.test_client()
        for p in ("/", "/files", "/mail", "/account"):
            self.assertEqual(c.get(p).status_code, 503, p)

    def test_installazione_nuova_solo_procedura(self):
        json.dump({"seeded": True, "profiles": {}}, open(self.A.accounts.FILE, "w"))
        self.A.setup_wizard.active = lambda: True
        c = self.A.app.test_client()
        r = c.get("/files"); self.assertEqual(r.status_code, 302); self.assertIn("/setup", r.headers["Location"])
        self.assertNotEqual(c.get("/setup/welcome").status_code, 503)

    def test_privacy_pubblica(self):
        """3.47.1: /privacy si apre senza login (Google la chiede per l'app OAuth), il resto no."""
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": "x"}}}, open(self.A.accounts.FILE, "w"))
        c = self.A.app.test_client()
        r = c.get("/privacy"); self.assertEqual(r.status_code, 200)
        self.assertIn("Uso limitato", r.get_data(as_text=True))
        self.assertNotIn("Profilo e amministrazione", r.get_data(as_text=True))   # 3.47.2: niente menu senza login
        r = c.post("/prefs", data={"lang": "en", "back": "/privacy"}); self.assertTrue(r.headers["Location"].endswith("/privacy"))
        self.assertIn("Limited Use", c.get("/privacy").get_data(as_text=True))
        self.assertEqual(c.get("/account").status_code, 302)

    def test_csrf_origine_e_header(self):
        """3.48.0: un POST con la sessione deve venire da questo indirizzo; header di sicurezza su ogni risposta."""
        A = self.A
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": "x"}}}, open(A.accounts.FILE, "w"))
        c = A.app.test_client()
        with c.session_transaction() as s:
            s.update(user="admin", login_ts=__import__("time").time(), seen_ts=__import__("time").time())
        host = "icloud.example.com"
        dati = {"lang": "en", "back": "/privacy"}
        for hdr in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Referer": "https://evil.example/pagina"},
                    {"Origin": "https://icloud.example.com.evil.example"}, {"Origin": "http://icloud.example.com:8080"}):
            r = c.post("/prefs", data=dati, headers=hdr, base_url="https://" + host)
            self.assertEqual(r.status_code, 403, hdr)
        for hdr in ({"Origin": "https://icloud.example.com"}, {"Referer": "https://icloud.example.com/account"}, {}):
            r = c.post("/prefs", data=dati, headers=hdr, base_url="https://" + host)
            self.assertEqual(r.status_code, 302, hdr)
        r = c.post("/prefs", data=dati, headers={"Origin": "http://192.168.0.100:8787"}, base_url="http://192.168.0.100:8787")
        self.assertEqual(r.status_code, 302)   # in casa, indirizzo IP con la porta
        self.assertEqual(c.get("/privacy", headers={"Origin": "https://evil.example"}).status_code, 200)   # le letture passano
        r = c.get("/privacy")
        self.assertEqual(r.headers["X-Frame-Options"], "SAMEORIGIN"); self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'self'", r.headers["Content-Security-Policy"])
        self.assertTrue(A.app.config["CSRF_PROTEZIONE"])
        self.assertFalse(A.origin_ok("https://a.example", None, "b.example")); self.assertTrue(A.origin_ok(None, None, "b.example"))

    def test_profilo_nuovo_utente(self):
        acc = self.A.accounts
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": "x"}}}, open(acc.FILE, "w"))
        self.assertTrue(acc.add("nuovo"))
        self.assertEqual(acc.get("nuovo")["role"], "user")
        self.assertEqual(acc._blank()["role"], "user")

    def test_elimina_admin_se_resta_un_amministratore(self):
        """3.49.0: il profilo «admin» si elimina dalla GUI; mai il proprio né l'ultimo amministratore; l'avvio non lo ricrea."""
        import time
        A = self.A; acc = A.accounts
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": "x"}, "simone": {"role": "admin", "pw": "x"},
                                                "ospite": {"role": "user", "pw": "x"}}}, open(acc.FILE, "w"))
        c = A.app.test_client()
        with c.session_transaction() as s:
            s.update(user="simone", login_ts=time.time(), seen_ts=time.time())
        r = c.post("/admin/profile/simone/delete"); self.assertIsNotNone(acc.get("simone"))   # il proprio: no
        html = c.get("/account").get_data(as_text=True)
        self.assertIn("/admin/profile/admin/delete", html); self.assertNotIn("/admin/profile/simone/delete", html)
        r = c.post("/admin/profile/admin/delete"); self.assertEqual(r.status_code, 302)
        self.assertIsNone(acc.get("admin"))
        acc.bootstrap(""); self.assertIsNone(acc.get("admin"))   # l'avvio non lo ricrea: c'è ancora un amministratore
        self.assertFalse(acc.remove("simone"))   # ultimo amministratore
        self.assertTrue(acc.remove("ospite"))
        acc.bootstrap("nuova-password-lunga")   # GUI_RESET_PASSWORD: accesso d'emergenza, ricrea admin
        self.assertEqual(acc.get("admin")["role"], "admin"); self.assertTrue(acc.check_password("admin", "nuova-password-lunga"))
        json.dump({"seeded": True, "profiles": {"ospite": {"role": "user", "pw": "x"}}}, open(acc.FILE, "w"))
        acc.bootstrap(""); self.assertEqual(acc.get("admin")["role"], "admin")   # nessun amministratore: torna admin


if __name__ == "__main__":
    unittest.main()
