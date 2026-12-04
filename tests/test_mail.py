"""Prove dell'invio di email (3.41.0): destinatari, oggetto, invio con un server SMTP finto, avvisi e scheda Amministrazione.
Solo dati SINTETICI (indirizzi example.invalid, password finta); nessuna connessione vera."""
import os, shutil, sys, tempfile, time, unittest

GUI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")
sys.path.insert(0, GUI)
import mailer as MAIL  # noqa: E402

SMTP_ENV = {"SMTP_HOST": "smtp.example.invalid", "SMTP_PORT": "587", "SMTP_SECURITY": "starttls", "SMTP_USER": "utente@example.invalid",
            "SMTP_PASSWORD": "password-finta", "SMTP_FROM": "iCloud Control <icloud@example.invalid>"}


class FakeSMTP:
    sent = []
    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.log = host, port, []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, context=None): self.log.append("starttls")
    def login(self, u, p): self.log.append(("login", u, p))
    def send_message(self, m): FakeSMTP.sent.append((self, m))


class TestMailer(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.get(k) for k in SMTP_ENV}; os.environ.update(SMTP_ENV)
        self.real = MAIL.smtplib.SMTP; MAIL.smtplib.SMTP = FakeSMTP; FakeSMTP.sent = []
    def tearDown(self):
        MAIL.smtplib.SMTP = self.real
        for k, v in self.old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def test_destinatari(self):
        ok, bad = MAIL.parse_recipients("a@example.invalid, b@example.invalid;a@example.invalid\nnon-valido  c@x")
        self.assertEqual(ok, ["a@example.invalid", "b@example.invalid"]); self.assertEqual(bad, ["non-valido", "c@x"])
        self.assertEqual(MAIL.parse_recipients(""), ([], []))

    def test_oggetto(self):
        self.assertEqual(MAIL.subject_for("ICLOUD: 🔁 simone: riavviato\naltro"), "iCloud Control: 🔁 simone: riavviato")
        self.assertTrue(MAIL.subject_for("x" * 200).endswith("…")); self.assertEqual(MAIL.subject_for(""), "iCloud Control")

    def test_invio_starttls(self):
        n = MAIL.send(["a@example.invalid", "sbagliato"], "Oggetto", "Testo")
        self.assertEqual(n, 1); s, m = FakeSMTP.sent[0]
        self.assertEqual((s.host, s.port), ("smtp.example.invalid", 587))
        self.assertEqual(s.log, ["starttls", ("login", "utente@example.invalid", "password-finta")])
        self.assertEqual(m["To"], "a@example.invalid"); self.assertEqual(m["From"], "iCloud Control <icloud@example.invalid>")
        self.assertEqual(m["Auto-Submitted"], "auto-generated"); self.assertIn("@example.invalid>", m["Message-ID"])

    def test_spento_senza_server(self):
        os.environ["SMTP_HOST"] = ""
        self.assertFalse(MAIL.ready())
        with self.assertRaises(RuntimeError): MAIL.send(["a@example.invalid"], "o", "t")
        os.environ["SMTP_HOST"] = "smtp.example.invalid"
        with self.assertRaises(ValueError): MAIL.send(["niente"], "o", "t")

    def test_errore_in_background_va_nel_log(self):
        class Rotto(FakeSMTP):
            def login(self, u, p): raise MAIL.smtplib.SMTPAuthenticationError(535, b"no")
        MAIL.smtplib.SMTP = Rotto; righe = []
        MAIL.send_bg(["a@example.invalid"], "o", "t", log=righe.append).join(5)
        self.assertEqual(len(righe), 1); self.assertIn("SMTPAuthenticationError", righe[0]); self.assertNotIn("password-finta", righe[0])


class TestAvvisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "app" not in sys.modules:
            os.environ.update(APP_DIR=tempfile.mkdtemp()); os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
            shutil.copy(os.path.join(GUI, "config.example.json"), os.path.join(os.environ["APP_DIR"], "config.json"))
        import app as A
        cls.A = A
        if not A.accounts.get("admin-mail"): A.accounts.add("admin-mail", "admin", "password-di-prova-3")

    def setUp(self):
        os.environ.update(SMTP_ENV); self.inviate = []
        self.real_bg = self.A.MAIL.send_bg
        self.A.MAIL.send_bg = lambda to, sub, body, log=None: self.inviate.append((to, sub, body))
        self.A.save_nset({**self.A.nset(), "chat": "", "email": "a@example.invalid"})
    def tearDown(self):
        self.A.MAIL.send_bg = self.real_bg
        for k in SMTP_ENV: os.environ.pop(k, None)

    def test_avviso_anche_per_email(self):
        self.A.notify(self.A.cfg(), "🔁 prova: riavviato in automatico")
        self.assertEqual(self.inviate[0][0], ["a@example.invalid"]); self.assertEqual(self.inviate[0][1], "iCloud Control: 🔁 prova: riavviato in automatico")

    def test_niente_email_senza_server_o_destinatari(self):
        os.environ["SMTP_HOST"] = ""; self.A.notify(self.A.cfg(), "x"); self.assertEqual(self.inviate, [])
        os.environ["SMTP_HOST"] = "smtp.example.invalid"; self.A.save_nset({**self.A.nset(), "email": ""})
        self.A.notify(self.A.cfg(), "x"); self.assertEqual(self.inviate, [])

    def _admin(self):
        c = self.A.app.test_client()
        with c.session_transaction() as s: s.update(user="admin-mail", login_ts=time.time(), seen_ts=time.time())
        return c

    def test_amministrazione(self):
        c = self._admin()
        r = c.post("/admin/notify", data={"chat": "", "email": "x@example.invalid, rotto", "quiet": ""})
        self.assertEqual(r.status_code, 302); self.assertEqual(self.A.nset()["email"], "a@example.invalid")   # non salvato
        c.post("/admin/notify", data={"chat": "", "email": "x@example.invalid; y@example.invalid", "quiet": ""})
        self.assertEqual(self.A.nset()["email"], "x@example.invalid, y@example.invalid")
        pagina = c.get("/account").data.decode()
        self.assertIn('name="email"', pagina); self.assertIn("/admin/notify/test-email", pagina)

    def test_email_di_prova(self):
        real = self.A.MAIL.smtplib.SMTP; self.A.MAIL.smtplib.SMTP = FakeSMTP; FakeSMTP.sent = []
        try:
            r = self._admin().post("/admin/notify/test-email")
            self.assertEqual(r.status_code, 302); self.assertEqual(FakeSMTP.sent[0][1]["To"], "a@example.invalid")
        finally: self.A.MAIL.smtplib.SMTP = real


if __name__ == "__main__":
    unittest.main()
