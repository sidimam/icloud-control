"""Prove della 3.62.0: «se c'è un problema segnalalo subito sul nome account». Avvisi dell'accesso Apple (503, sessione non più
accettata) e pallino sul nome della persona nella colonna a sinistra. Dati SINTETICI.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, time, unittest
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


class NomePersona(unittest.TestCase):
    def setUp(self):
        A = self.A = _app()
        self.t = tempfile.mkdtemp()
        self.saved = {k: getattr(A, k) for k in ("cfg", "inspect", "host_to_local", "drive_days", "acc_load", "session_expired", "ALERTS_ACK")}
        self.confs = {}
        for p in ("anna", "luca", "eva"):
            d = os.path.join(self.t, p); os.makedirs(d); self.confs["iclouddr-" + p] = d
            json.dump({"ok": True, "accounts": {}}, open(os.path.join(d, "pim-status.json"), "w"))
        now = time.time()
        json.dump({"dal": now - 3600, "ultimo": now - 60, "prossimo": now + 1800, "tentativi": 4, "codice": 503},
                  open(os.path.join(self.confs["iclouddr-anna"], "accesso-apple.json"), "w"))
        A.cfg = lambda: {"users": {"anna": {"label": "Anna", "type": "iclouddrive", "container": "iclouddr-anna"},
                                   "luca": {"label": "Luca", "type": "iclouddrive", "container": "iclouddr-luca"},
                                   "eva": {"label": "Eva", "type": "iclouddrive", "container": "iclouddr-eva"}}}
        A.inspect = lambda c, fresh=False: {"State": {"Running": True}, "Mounts": [{"Destination": "/config", "Source": self.confs[c]}]}
        A.host_to_local = lambda p: p
        A.drive_days = lambda local: "10" if local.endswith("eva") else ""
        A.acc_load = lambda u: []
        # Luca: Apple non accetta più la sessione. Anna ha anche la sessione scaduta, ma vale solo l'avviso del 503.
        A.session_expired = lambda local, ps: local.endswith("luca") or local.endswith("anna")
        A.ALERTS_ACK = os.path.join(self.t, "ack.json")
        A._ALERTS.update(t=0, v=[])

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.A, k, v)
        self.A._ALERTS.update(t=0, v=[])
        shutil.rmtree(self.t, ignore_errors=True)

    def test_avvisi_accesso_apple(self):
        al = {a["id"]: a for a in self.A.collect_alerts(fresh=True)}
        self.assertIn("anna/apple-rifiuta", al); self.assertNotIn("anna/sessione-rifiutata", al)
        self.assertIn("luca/sessione-rifiutata", al); self.assertNotIn("eva/apple-rifiuta", al)
        with self.A.app.test_request_context("/"):
            self.assertEqual(self.A.tr(al["anna/apple-rifiuta"]["title"]), "Apple rifiuta l'accesso di Anna")
            self.assertIn("503", self.A.tr(al["anna/apple-rifiuta"]["text"]))
            self.assertEqual(self.A.tr(al["luca/sessione-rifiutata"]["title"]), "Apple non accetta più la sessione di Luca")

    def _state(self):
        with self.A.app.test_request_context("/"), mock.patch.object(self.A, "me", return_value="admin"), \
                mock.patch.object(self.A.accounts, "is_admin", return_value=True):
            return self.A.side_state()

    def test_stato_per_persona(self):
        st = self._state()
        self.assertEqual(st["Anna"]["level"], "bad"); self.assertEqual(st["Anna"]["text"], "Apple rifiuta l'accesso di Anna")
        self.assertEqual(st["Luca"]["level"], "bad")
        self.assertNotIn("Eva", st)   # sessione valida ancora 10 giorni: l'avviso parte da 3

    def test_presa_visione(self):
        self.A.drive_days = lambda local: "2" if local.endswith("eva") else ""   # Eva: sessione in scadenza (arancione)
        al = self.A.collect_alerts(fresh=True)
        self.assertEqual(self._state()["Eva"]["level"], "warn")
        self.A.AV.ack(self.A.ALERTS_ACK, al, ["eva/sessione", "anna/apple-rifiuta"], "admin")
        st = self._state()
        self.assertNotIn("Eva", st)                     # avviso arancione visto: il nome torna normale
        self.assertEqual(st["Anna"]["level"], "bad")    # errore visto: resta, il problema c'è ancora

    def test_colonna_a_sinistra(self):
        A = self.A
        with A.app.test_request_context("/"), mock.patch.object(A, "me", return_value="admin"), mock.patch.object(A.accounts, "is_admin", return_value=True):
            html = __import__("flask").render_template_string('{% include "_sidebar.html" %}', side_persons=["Anna", "Luca", "Eva"], side_state=A.side_state, qs=lambda **kw: "?")
        self.assertEqual(html.count('class="sdot bad"'), 2)
        self.assertIn("Apple rifiuta l&#39;accesso di Anna", html)
        self.assertIn('class="side-s bad"', html)
        self.assertEqual(html.count("sdot"), 2)   # Eva a posto: niente pallino


if __name__ == "__main__":
    unittest.main()
