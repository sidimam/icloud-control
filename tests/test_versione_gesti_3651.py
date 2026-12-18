"""Prove della 3.65.1: versioni di iCloud Control e iclouddr accanto al titolo, percorso a briciole (base del gesto «Indietro»)
e gesti di iPhone e iPad in static/base.js. Solo dati SINTETICI. python3 -m unittest discover -s tests"""
import json, os, re, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_csp import _app, GUI  # noqa: E402


class Versione(unittest.TestCase):
    def setUp(self):
        self.A = _app(); A = self.A
        self.orig = (A.cfg, A.inspect)
        self.immagini = {"iclouddr-a": "ghcr.io/sidimam/iclouddr:0.4.10", "iclouddr-b": "ghcr.io/sidimam/iclouddr:0.4.9"}
        A.cfg = lambda: {"users": {n: {"type": "iclouddrive", "container": n, "label": n} for n in self.immagini}}
        A.inspect = lambda c, fresh=False: {"Config": {"Image": self.immagini[c], "Labels": {}}}
        A._BUILD.update(t=0.0, v="")

    def tearDown(self):
        self.A.cfg, self.A.inspect = self.orig; self.A._BUILD.update(t=0.0, v="")

    def test_versioni_diverse_tutte_in_ordine(self):
        self.assertEqual(self.A.build_label(), self.A.APP_VERSION + " · iclouddr 0.4.9/0.4.10")

    def test_uguali_una_volta_e_in_cache(self):
        self.immagini["iclouddr-b"] = "ghcr.io/sidimam/iclouddr:0.4.10"
        self.assertEqual(self.A.build_label(), self.A.APP_VERSION + " · iclouddr 0.4.10")
        self.immagini["iclouddr-b"] = "ghcr.io/sidimam/iclouddr:0.5.0"   # entro 10 minuti nessun docker inspect in più
        self.assertEqual(self.A.build_label(), self.A.APP_VERSION + " · iclouddr 0.4.10")

    def test_latest_usa_l_etichetta_oci(self):
        self.immagini = {"iclouddr-a": "ghcr.io/sidimam/iclouddr:latest"}
        self.A.inspect = lambda c, fresh=False: {"Config": {"Image": "ghcr.io/sidimam/iclouddr:latest", "Labels": {"org.opencontainers.image.version": "0.4.10"}}}
        self.assertEqual(self.A.build_label(), self.A.APP_VERSION + " · iclouddr 0.4.10")

    def test_senza_docker_solo_iCloud_Control(self):
        self.A.inspect = lambda c, fresh=False: None
        self.assertEqual(self.A.build_label(), self.A.APP_VERSION)

    def test_nella_barra_solo_con_accesso(self):
        s = open(os.path.join(GUI, "templates", "base.html")).read()
        self.assertIn('{% if me %}<small class="bver">{{ build() }}</small>{% endif %}', s)
        css = open(os.path.join(GUI, "static", "style.css")).read()
        self.assertRegex(css, r"\.brand \.bver\{[^}]*white-space:nowrap")


class Percorso(unittest.TestCase):
    def setUp(self):
        self.A = _app(); self.orig = self.A.allowed_persons
        self.A.allowed_persons = lambda: ["Anna", "Luca"]

    def tearDown(self):
        self.A.allowed_persons = self.orig

    def test_scheda_persona_elemento(self):
        with self.A.app.test_request_context("/mail?person=Anna"):
            self.assertEqual(self.A.auto_trail(), [("Posta", "/mail"), ("Anna", "/mail?person=Anna")])
            self.assertEqual(self.A.make_trail("mail", "Anna", "Ciao"), [("Posta", "/mail"), ("Anna", "/mail?person=Anna"), ("Ciao", None)])
            self.assertEqual(self.A.make_trail("mail", "Estraneo"), [])     # persona non visibile: un solo livello, niente percorso
            self.assertEqual(self.A.make_trail(None, "Anna", "x"), [])
        with self.A.app.test_request_context("/files?person=Anna"):
            self.assertEqual(self.A.auto_trail(), [])                        # Files ha il suo percorso con data-up

    def test_data_up_sul_livello_di_sopra(self):
        s = open(os.path.join(GUI, "templates", "base.html")).read()
        self.assertIn('{% if loop.revindex == 2 %} data-up{% endif %}', s)
        self.assertIn("page_trail=make_trail(TRAIL_KIND.get(d[\"kind\"])", open(os.path.join(GUI, "app.py")).read())
        self.assertEqual(len(re.findall(r"^TRAIL_KIND = ", open(os.path.join(GUI, "app.py")).read(), re.M)), 1)
        f = open(os.path.join(GUI, "templates", "files.html")).read()
        self.assertEqual(f.count("data-up"), 3)


class Gesti(unittest.TestCase):
    def test_base_js(self):
        js = open(os.path.join(GUI, "static", "base.js")).read()
        self.assertIn('matchMedia("(display-mode: standalone)")', js)        # bordo e «aggiorna» solo nell'app dalla schermata Home
        self.assertIn("[data-up]", js); self.assertIn("prefers-reduced-motion", js)
        self.assertEqual(len(re.findall(r'addEventListener\("touch(start|move|end|cancel)"', js)), 4)
        self.assertEqual(js.count("{ passive: true }") >= 4, True)
        self.assertNotIn("preventDefault", js.split("3.65.1")[1])           # mai bloccare lo scorrimento della pagina
        self.assertNotIn('style="', js.split("3.65.1")[1])

    def test_app_dalla_schermata_home(self):
        m = json.load(open(os.path.join(GUI, "static", "manifest.json")))
        self.assertEqual(m["display"], "standalone"); self.assertEqual(m["start_url"], "/")
        s = open(os.path.join(GUI, "templates", "base.html")).read()
        self.assertIn('rel="manifest" href="/static/manifest.json"', s); self.assertIn("apple-mobile-web-app-capable", s)

    def test_icone_dei_gesti(self):
        A = _app()
        for n in ("chev-l", "refresh"):
            self.assertIn(n, A.ui._P)


if __name__ == "__main__":
    unittest.main()
