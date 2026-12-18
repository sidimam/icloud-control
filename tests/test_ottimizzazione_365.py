"""Prove della 3.65.0 (ottimizzazione): lingua letta una volta per pagina, icone in /icons.svg, CSS e script in cache,
un solo caricatore degli elenchi di iCloud, pacchetti del Confronto con la memoria delle cartelle, Contatti a pagine.
Solo dati SINTETICI. python3 -m unittest discover -s tests"""
import gzip, json, os, re, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_csp import _app, GUI  # noqa: E402
from test_allinea import Base, elenco, w  # noqa: E402


class Lingua(unittest.TestCase):
    def setUp(self):
        self.A = _app()

    def test_profilo_letto_una_volta_per_richiesta(self):
        A = self.A; calls = []
        orig = A.accounts.peek
        A.accounts.peek = lambda n: calls.append(n) or {"lang": "en"}
        try:
            with A.app.test_request_context("/"):
                A.session["user"] = "x"
                for _ in range(500):
                    self.assertEqual(A.ui.current_lang(), "en")
                self.assertEqual(A._("Chiudi"), "Close")
                self.assertEqual(len(calls), 1)
                A.accounts.GEN[0] += 1   # un salvataggio del profilo nella stessa richiesta: si rilegge
                A.accounts.peek = lambda n: calls.append(n) or {"lang": "it"}
                self.assertEqual(A.ui.current_lang(), "it")
                self.assertEqual(len(calls), 2)
        finally:
            A.accounts.peek = orig

    def test_fuori_da_una_richiesta(self):
        self.assertEqual(self.A.ui.current_lang(), "it")
        self.assertEqual(self.A.ui.current_theme(), "system")


class Icone(unittest.TestCase):
    def setUp(self):
        self.A = _app()

    def test_use_e_file_delle_icone(self):
        A = self.A
        h = str(A.ui.icon("trash", 15))
        self.assertIn(f'<use href="/icons.svg?v={A.APP_VERSION}#trash"/>', h)
        self.assertNotIn("<path", h)
        r = A.app.test_client().get("/icons.svg")   # anche senza accesso: la pagina di login ha icone
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/svg+xml")
        self.assertIn("immutable", r.headers["Cache-Control"])
        body = r.get_data(as_text=True)
        for n in A.ui._P:
            self.assertIn(f'<symbol id="{n}"', body)

    def test_icone_usate_esistono(self):
        """Ogni icon('nome') dei template e del codice ha il suo simbolo (un nome sbagliato darebbe un'icona vuota)."""
        names = set()
        for d, ext in (("templates", ".html"), ("", ".py")):
            for f in os.listdir(os.path.join(GUI, d)):
                if f.endswith(ext):
                    names |= set(re.findall(r"""\bicon\(\s*['"]([a-z]+)['"]""", open(os.path.join(GUI, d, f)).read()))
        self.assertEqual(sorted(names - set(self.A.ui._P)), [])

    def test_meteo_senza_emoji(self):
        ui = self.A.ui
        self.assertIn("#sun", str(ui.wx_icon("☀️")))
        self.assertIn("wx-rain", str(ui.wx_icon("🌧️")))
        self.assertEqual(str(ui.wx_icon("<x>")), "&lt;x&gt;")   # sconosciuta: resta il testo, sempre escapato


class Statici(unittest.TestCase):
    def setUp(self):
        self.A = _app()

    def test_cache_solo_con_versione(self):
        c = self.A.app.test_client()
        r = c.get(f"/static/style.css?v={self.A.APP_VERSION}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("immutable", r.headers.get("Cache-Control", ""))
        self.assertIn("--sys-blue", r.get_data(as_text=True))
        r.close(); r = c.get("/static/style.css")
        self.assertNotIn("immutable", r.headers.get("Cache-Control", "")); r.close()

    def test_pagina_senza_css_e_script_in_linea(self):
        html = self.A.app.test_client().get("/login").get_data(as_text=True)
        self.assertNotIn("<style>", html)
        self.assertIn('href="/static/style.css?v=', html)
        self.assertIn('src="/static/base.js?v=', html)
        for f in ("base.js", "cleanup.js", "style.css"):
            self.assertNotIn("{{", open(os.path.join(GUI, "static", f)).read(), f)


class Elenchi(unittest.TestCase):
    def setUp(self):
        self.A = _app(); self.A._ELENCHI.clear()

    def test_mount_piu_lungo(self):
        f = self.A.host_mapper({"/icloud/photos": "/mnt/user/media/p", "/icloud/photos/famiglia/": "/mnt/user/media/f/"})
        self.assertEqual(f("/icloud/photos/famiglia/a.jpg"), "/mnt/user/media/f/a.jpg")
        self.assertEqual(f("/icloud/photos/x/b.jpg"), "/mnt/user/media/p/x/b.jpg")
        self.assertEqual(f("/icloud/photos"), "/mnt/user/media/p")
        self.assertIsNone(f("/icloud/photosX/c.jpg"))

    def test_letto_una_volta_per_versione(self):
        A = self.A; t = tempfile.mkdtemp(); p = os.path.join(t, "elenco-icloud-drive.json.gz")
        def scrivi(files, mt):
            with gzip.open(p, "wt", encoding="utf-8") as f:
                json.dump({"version": 2, "complete": True, "files": files, "when": mt}, f)
            os.utime(p, (mt, mt))
        scrivi(["/icloud/drive/Doc/IMG_1__original__x.HEIC", "/icloud/drive/Doc/b.txt"], 1000)
        m = {"/icloud/drive": "/mnt/user/d"}
        e1 = A.elenco(p, m); self.assertIs(A.elenco(p, m), e1)   # stesso oggetto: niente seconda lettura
        files, dirs, when, alt = A._cloud_sets(e1)
        self.assertEqual(files, {"/mnt/user/d/Doc/IMG_1__original__x.HEIC", "/mnt/user/d/Doc/b.txt"})
        self.assertEqual(dirs, {"/mnt/user/d/Doc", "/mnt/user/d", "/mnt/user", "/mnt"})
        self.assertEqual(alt[("/mnt/user/d/Doc", "IMG_1")], "IMG_1__original__x.HEIC")
        scrivi(["/icloud/drive/c.txt"], 2000)
        self.assertEqual(A.elenco(p, m)["files"], {"/mnt/user/d/c.txt"})   # file cambiato: riletto
        self.assertIsNone(A.elenco(os.path.join(t, "manca.json.gz"), m))


class Pacchetti(Base):
    def test_file_in_profondita_nel_pacchetto(self):
        D = self.ctx.DRIVE
        for x in ("/Lavoro/Testo.pages/Data/img.png", "/Lavoro/Testo.pages/Index/Doc.iwa", "/Lavoro/solo.txt"):
            w(self.L(D + x), "z")
        elenco(self.ctx, [self.a, self.b, self.c, D + "/Lavoro/Testo.pages"])
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertEqual(d["solo_nas"], 1)   # solo.txt: i due file dentro il pacchetto contano come «su entrambi»
        self.assertEqual(d["entrambi"], 5)


class Contatti(unittest.TestCase):
    def test_pagina(self):
        A = _app()
        self.assertEqual(A.CONTACTS_PAGE, 200)
        s = open(os.path.join(GUI, "templates", "contacts.html")).read()
        self.assertIn("qs(tutti=1)", s); self.assertIn("n_people", s)


if __name__ == "__main__":
    unittest.main()
