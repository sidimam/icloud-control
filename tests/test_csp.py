"""Prove della 3.53.0 (passo 1 del piano «root, socket, mount»): CSP con nonce, niente JavaScript negli attributi, IP del
client solo dai proxy di casa, limite anche per nome utente, cookie Secure in HTTPS. Solo dati SINTETICI.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import glob, json, os, re, shutil, sys, tempfile, time, unittest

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


HANDLER = re.compile(r"""<[^>]*\son[a-z]+\s*=\s*["']""", re.I)


class TestTemplate(unittest.TestCase):
    def test_niente_javascript_negli_attributi(self):
        """La CSP con nonce blocca onclick, onsubmit, onerror…: nessun template (né l'HTML costruito nei loro script) li usa."""
        bad = []
        for p in glob.glob(os.path.join(GUI, "templates", "*.html")):
            s = open(p).read()
            bad += [f"{os.path.basename(p)}: {m.group(0)[:60]}" for m in HANDLER.finditer(s)]
            bad += [f"{os.path.basename(p)}: javascript:" for _ in re.finditer(r"""href=["']javascript:""", s)]
            bad += [f"{os.path.basename(p)}: <script> senza nonce" for m in re.finditer(r"<script(?![^>]*nonce=)[\s>]", s)]
        self.assertEqual(bad, [])

    def test_ui_js_copre_gli_attributi_usati(self):
        js = open(os.path.join(GUI, "static", "ui.js")).read()
        used = set()
        for p in glob.glob(os.path.join(GUI, "templates", "*.html")):
            used |= set(re.findall(r"\b(data-(?:confirm|autosubmit|show-checked|show-if|mark-own|type-switch|fb|fb-html|fb-src|back))\b", open(p).read()))
        names = {"data-confirm": "data-confirm", "data-autosubmit": "data-autosubmit", "data-show-checked": "showChecked", "data-show-if": "showIf",
                 "data-mark-own": "data-mark-own", "data-type-switch": "data-type-switch", "data-fb": "d.fb ", "data-fb-html": "fbHtml",
                 "data-fb-src": "fbSrc", "data-back": "data-back"}
        for u in used:
            self.assertIn(names[u].strip(), js, u)


class TestRisposte(unittest.TestCase):
    def setUp(self):
        self.A = _app()
        json.dump({"seeded": True, "profiles": {"simone": {"role": "admin", "pw": self.A.generate_password_hash("giusta-di-prova")}}},
                  open(self.A.accounts.FILE, "w"))
        self.A.FAILS.clear(); self.old_fail_sleep = self.A.time.sleep
        self.A.time.sleep = lambda s: None

    def tearDown(self):
        self.A.time.sleep = self.old_fail_sleep; self.A.FAILS.clear()

    def test_csp_con_nonce_sulla_pagina(self):
        r = self.A.app.test_client().get("/login")
        csp = r.headers["Content-Security-Policy"]
        n = re.search(r"'nonce-([A-Za-z0-9_-]+)'", csp).group(1)
        html = r.get_data(as_text=True)
        self.assertIn(f'nonce="{n}"', html); self.assertRegex(html, r'src="/static/ui\.js\?v=[0-9.]+"')   # 3.65.0: con la versione, per la cache
        for d in ("object-src 'none'", "base-uri 'self'", "frame-ancestors 'self'", "report-uri /csp-report"):
            self.assertIn(d, csp)
        self.assertNotIn("unsafe-inline", csp.split("script-src", 1)[1].split(";", 1)[0])
        n2 = re.search(r"'nonce-([A-Za-z0-9_-]+)'", self.A.app.test_client().get("/login").headers["Content-Security-Policy"]).group(1)
        self.assertNotEqual(n, n2)   # un nonce nuovo a ogni risposta
        # i file e il JSON non ricevono la politica delle pagine
        r = self.A.app.test_client().get("/static/ui.js")
        self.assertNotIn("script-src", r.headers.get("Content-Security-Policy", "")); r.close()

    def test_segnalazioni_csp(self):
        c = self.A.app.test_client()
        r = c.post("/csp-report", data=json.dumps({"csp-report": {"blocked-uri": "inline", "violated-directive": "script-src", "document-uri": "https://x/avvisi?q=segreto"}}),
                   headers={"Content-Type": "application/csp-report"})
        self.assertEqual(r.status_code, 204)   # senza login e senza Origin
        self.assertEqual(c.post("/csp-report", data="non json").status_code, 204)

    def test_ip_del_client_solo_dai_proxy(self):
        A = self.A
        for ra, atteso in (("172.17.0.1", "203.0.113.9"), ("172.20.0.5", "203.0.113.9"), ("192.168.0.50", "192.168.0.50"), ("8.8.8.8", "8.8.8.8")):
            with A.app.test_request_context("/", headers={"CF-Connecting-IP": "203.0.113.9"}, environ_base={"REMOTE_ADDR": ra}):
                self.assertEqual(A._ip(), atteso, ra)

    def test_limite_per_utente_da_indirizzi_diversi(self):
        A = self.A
        for i in range(10):
            c = A.app.test_client()
            r = c.post("/login", data={"user": "simone", "password": "sbagliata"}, headers={"Origin": "http://localhost"},
                       environ_base={"REMOTE_ADDR": f"192.168.0.{i + 10}"})
            self.assertEqual(r.status_code, 200)
        r = A.app.test_client().post("/login", data={"user": "simone", "password": "giusta-di-prova"}, headers={"Origin": "http://localhost"},
                                     environ_base={"REMOTE_ADDR": "192.168.0.99"})
        self.assertEqual(r.status_code, 429)   # anche con la password giusta e da un indirizzo nuovo
        r = A.app.test_client().post("/login", data={"user": "altro", "password": "x"}, headers={"Origin": "http://localhost"},
                                     environ_base={"REMOTE_ADDR": "192.168.0.99"})
        self.assertEqual(r.status_code, 200)   # gli altri nomi no

    def test_cookie_secure_solo_in_https(self):
        A = self.A
        for base, secure in (("http://localhost", False), ("https://icloud.example.com", True)):
            c = A.app.test_client()
            r = c.post("/login", base_url=base, data={"user": "simone", "password": "giusta-di-prova"}, headers={"Origin": base})
            sc = [h for h in r.headers.getlist("Set-Cookie") if h.startswith("icloudcontrol_session=")]
            self.assertTrue(sc, base); self.assertEqual("Secure" in sc[0], secure, base)

    def test_avvio_in_background_una_volta(self):
        A = self.A; chiamate = []; old = A.threading.Thread; old_bg = dict(A._BG); old_ann = A.setup_wizard.announce
        class T:
            def __init__(self, *a, **k): chiamate.append(k.get("target"))
            def start(self): pass
        A.threading.Thread = T; A.setup_wizard.announce = lambda: None; A._BG["on"] = False
        try:
            A.start_background(); n = len(chiamate); A.start_background()
            self.assertGreaterEqual(n, 9); self.assertEqual(len(chiamate), n)
        finally:
            A.threading.Thread = old; A._BG.update(old_bg); A.setup_wizard.announce = old_ann


if __name__ == "__main__":
    unittest.main()
