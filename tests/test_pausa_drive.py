"""Prove della 3.63.0: pausa dei drive (iCloud Drive, Google Drive, OneDrive) con /config/pausa.json di iclouddr ≥ 0.4.8.
Dati SINTETICI. Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)

IMG = "ghcr.io/sidimam/iclouddr:0.4.8"
ACCS = [{"id": "g1", "type": "gmail", "label": "Gmail", "drive": True, "oauth": {"provider": "google"}},
        {"id": "m1", "type": "gmail", "label": "Altra", "mail": True}]


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class Pausa(unittest.TestCase):
    def setUp(self):
        self.A = _app(); self.d = tempfile.mkdtemp()
        open(os.path.join(self.d, "config.yaml"), "w").write("drive:\n  sync_interval: 1800\n")
        self.info = {"Config": {"Image": IMG}, "Mounts": [{"Destination": "/config", "Source": self.d}], "State": {"Running": True}}
        self.u = {"label": "Anna", "type": "iclouddrive", "container": "iclouddr-anna"}

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_versione_immagine(self):
        A = self.A
        self.assertEqual(A.image_version("ghcr.io/sidimam/iclouddr:0.4.8"), (0, 4, 8))
        self.assertTrue(A.can_pause("ghcr.io/sidimam/iclouddr:0.4.8")); self.assertTrue(A.can_pause("ghcr.io/sidimam/iclouddr:0.5.0"))
        self.assertTrue(A.can_pause("ghcr.io/sidimam/iclouddr:latest"))
        self.assertFalse(A.can_pause("ghcr.io/sidimam/iclouddr:0.4.7")); self.assertFalse(A.can_pause("mandarons/icloud-drive:2.4.0"))

    def test_file_della_pausa(self):
        A = self.A
        self.assertEqual(A.pausa_load(self.d), {"icloud": 0, "accounts": {}})
        d = A.pausa_set(self.d, "icloud", True); t = d["icloud"]; self.assertGreater(t, 0)
        self.assertEqual(A.pausa_set(self.d, "icloud", True)["icloud"], t)   # resta la data della prima pausa
        A.pausa_set(self.d, "g1", True)
        raw = json.load(open(os.path.join(self.d, "pausa.json")))
        self.assertEqual(sorted(raw), ["accounts", "icloud"]); self.assertIn("g1", raw["accounts"])
        self.assertEqual(oct(os.stat(os.path.join(self.d, "pausa.json")).st_mode & 0o777), "0o644")   # lo legge l'utente di iclouddr
        A.pausa_set(self.d, "icloud", False); A.pausa_set(self.d, "g1", False)
        self.assertEqual(A.pausa_load(self.d), {"icloud": 0, "accounts": {}})
        open(os.path.join(self.d, "pausa.json"), "w").write("{rotto")
        self.assertEqual(A.pausa_load(self.d), {"icloud": 0, "accounts": {}})

    def _apply(self, key, on, image=IMG):
        A = self.A; self.info["Config"]["Image"] = image
        with A.app.test_request_context("/"), mock.patch.object(A, "acc_load", return_value=ACCS), \
                mock.patch.object(A, "host_to_local", side_effect=lambda p: p), mock.patch.object(A, "_pim_kick") as kick:
            r = A.drive_pause_apply("anna", self.u, self.info, key, on)
        return r, kick

    def test_applica(self):
        (ok, msg), _k = self._apply("icloud", True)
        self.assertTrue(ok); self.assertIn("iCloud Drive di Anna in pausa", msg)
        (ok, msg), kick = self._apply("g1", False)
        self.assertTrue(ok); self.assertIn("nei prossimi minuti", msg); kick.assert_called_once()
        self.assertIn("Google Drive di Anna ripreso", msg)   # 3.63.1: il nome del drive, non dell'account
        (ok, msg), _k = self._apply("icloud", False)
        self.assertIn("entro 30 minuti", msg)
        (ok, _m), _k = self._apply("m1", True)    # account senza drive
        self.assertFalse(ok)
        (ok, _m), _k = self._apply("zz", True)
        self.assertFalse(ok)
        (ok, msg), _k = self._apply("icloud", True, image="ghcr.io/sidimam/iclouddr:0.4.7")
        self.assertFalse(ok); self.assertIn("0.4.8", msg)

    def test_livello_in_pausa(self):
        A = self.A
        self.assertEqual(A.lv_service({"on": True, "paused": 1_800_000_000, "err": True}), "pause")
        self.assertEqual(A.lv_service({"on": False, "paused": 1}), "off")
        self.assertEqual(A.lv_worst(["pause", "ok"]), "ok"); self.assertEqual(A.lv_worst(["pause", "off"]), "pause")

    def test_campanella_e_app(self):
        A = self.A; import devices as Dv
        v = {"acct_groups": [{"title": "Apple · iCloud", "lv": "ok", "lv_txt": "", "rows": [
            {"name": "iCloud Drive", "lv": "pause", "lv_txt": "In pausa", "pause_key": "icloud", "paused": 1_800_000_000},
            {"name": "Foto", "lv": "ok", "lv_txt": ""}]}]}
        out = Dv.status_levels(v)
        s = out["groups"][0]["services"]
        self.assertEqual(s[0]["pause"], {"key": "icloud", "paused": True, "since": 1_800_000_000})
        self.assertNotIn("pause", s[1])
        with A.app.test_request_context("/"):
            html = str(A.ui.stato("pause", "x")) if hasattr(A, "ui") else ""
        if html:
            self.assertIn("lv-pause", html)


if __name__ == "__main__":
    unittest.main()
