"""Prove della 3.54.0 (passi 2 e 3 del piano «root, socket, mount»): modelli Unraid solo per i container iclouddr, persona
nuova senza «docker run» quando Docker passa dal proxy, verifica che il proxy filtri, appdata dedotta dalle /config.
Solo dati SINTETICI. Si lanciano nell'immagine: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, unittest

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


class TestProxy(unittest.TestCase):
    NAMES = ("cfg", "save", "sh", "inspect", "reachable", "host_to_local", "mkdirs_owned", "destinations", "DOCKER_VIA_PROXY")

    def setUp(self):
        self.A = _app(); self.saved = {k: getattr(self.A, k) for k in self.NAMES}
        self.t = tempfile.mkdtemp(); self.tpl = os.path.join(self.t, "templates"); os.makedirs(self.tpl)
        self.c = {"users": {}, "aliases": {}, "paths": {"templates": self.tpl}}
        self.A.cfg = lambda: self.c; self.A.save = lambda c: None

    def tearDown(self):
        for k, v in self.saved.items(): setattr(self.A, k, v)
        self.A._PROXY_CHECK.update(t=0, v=None)
        shutil.rmtree(self.t, ignore_errors=True)

    def test_solo_modelli_iclouddr(self):
        A = self.A
        for bad in ("icloud-control", "Vaultwarden", "iclouddr-../x", "iclouddr-a/b", ""):
            self.assertRaises(ValueError, A.tpl_path, bad)
            self.assertFalse(A.tpl_set(bad, "X", "1"))
        p = A.tpl_path("iclouddr-anna"); open(p, "w").write('<Container version="2">\n</Container>')
        self.assertTrue(A.tpl_set("iclouddr-anna", "PIM_INTERVAL", "<3600>"))
        self.assertIn("&lt;3600&gt;", open(p).read())
        self.assertFalse(A.tpl_set("iclouddr-anna", 'X" Mode="rw" Target="/', "v"))   # nessun attributo iniettato dal nome

    def test_persona_nuova_con_il_proxy(self):
        A = self.A; chiamate = []
        A.DOCKER_VIA_PROXY = True
        A.sh = lambda args, *a, **k: chiamate.append(list(args)) or (0, "", "")
        A.inspect = lambda c, fresh=False: None
        docs = os.path.join(self.t, "documents"); os.makedirs(docs)
        A.destinations = lambda: {"documents": docs, "photos": os.path.join(self.t, "photos"), "appdata": "/mnt/user/appdata"}
        A.reachable = lambda h: h.startswith(self.t)          # appdata non si vede da qui (passo 2)
        A.host_to_local = lambda h: h; A.mkdirs_owned = lambda p, u, g: os.makedirs(p, exist_ok=True)
        ok, msg = A.create_drive(self.c, {"apple_id": "luca@example.com", "label": "Luca", "ignore": "Archivio, Vecchio"}, "luca", "luca")
        self.assertTrue(ok, msg)
        self.assertFalse([x for x in chiamate if x[:2] == ["docker", "run"]])   # nessun container creato da qui
        self.assertIn("Aggiungi container", msg); self.assertIn("/mnt/user/appdata/iclouddr-luca", msg)
        t = open(os.path.join(self.tpl, "my-iclouddr-luca.xml")).read()
        for atteso in ('Target="APPLE_ID"', ">luca@example.com<", 'Target="PERSONA"', ">Luca<", ">Archivio,Vecchio<", "/mnt/user/appdata/iclouddr-luca"):
            self.assertIn(atteso, t)
        self.assertEqual(self.c["users"]["luca"]["container"], "iclouddr-luca")

    def test_persona_nuova_senza_proxy_usa_docker_run(self):
        A = self.A; chiamate = []
        A.DOCKER_VIA_PROXY = False
        A.sh = lambda args, *a, **k: chiamate.append(list(args)) or (0, "", "")
        A.inspect = lambda c, fresh=False: None
        appd = os.path.join(self.t, "appdata"); docs = os.path.join(self.t, "documents")
        A.destinations = lambda: {"documents": docs, "photos": os.path.join(self.t, "photos"), "appdata": appd}
        A.reachable = lambda h: h.startswith(self.t); A.host_to_local = lambda h: h
        A.mkdirs_owned = lambda p, u, g: os.makedirs(p, exist_ok=True)
        ok, msg = A.create_drive(self.c, {"apple_id": "luca@example.com", "label": "Luca"}, "luca", "luca")
        self.assertTrue(ok, msg)
        run = [x for x in chiamate if x[:2] == ["docker", "run"]][0]
        self.assertIn("APPLE_ID=luca@example.com", run)
        self.assertTrue(os.path.exists(os.path.join(appd, "iclouddr-luca", "config.yaml")))

    def test_verifica_del_filtro(self):
        A = self.A
        A.sh = lambda args, *a, **k: (1, "", "Error response from daemon: 403 Forbidden")
        self.assertTrue(A.docker_filtered())
        A._PROXY_CHECK.update(t=0, v=None); A.sh = lambda args, *a, **k: (0, "sha256:abc", "")
        self.assertFalse(A.docker_filtered())   # il Docker risponde a tutto: non filtra

    def test_appdata_dalle_config_dei_container(self):
        A = self.A
        A.destinations = self.saved["destinations"]
        self.c["users"] = {"anna": {"container": "iclouddr-anna"}}
        A.inspect = lambda c, fresh=False: {"Mounts": [{"Destination": "/config", "Source": "/mnt/user/appdata/iclouddr-anna"}]}
        old = A.self_mounts; A.self_mounts = lambda: [("/mnt/user/appdata/iclouddr-anna", "/appdata/iclouddr-anna"), ("/mnt/user/documents", "/documents")]
        try:
            d = A.destinations()
        finally:
            A.self_mounts = old
        self.assertEqual(d["appdata"], "/mnt/user/appdata"); self.assertEqual(d["documents"], "/mnt/user/documents")


if __name__ == "__main__":
    unittest.main()
