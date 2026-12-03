"""Prove del collegamento con il Raccoglitore (python3 -m unittest discover -s tests): gettone monouso e firma delle richieste."""
import os, sys, tempfile, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui"))
import raccoglitore as RF  # noqa: E402

K = b"k" * 40


class TestToken(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "n.db")

    def test_valido_una_sola_volta(self):
        t = RF.make_token(K, "sdimambro", "/shipments")
        self.assertEqual(RF.check_token(t, K, nonce_db=self.db), ("sdimambro", "/shipments"))
        with self.assertRaises(ValueError):
            RF.check_token(t, K, nonce_db=self.db)

    def test_firma_scadenza_chiave(self):
        t = RF.make_token(K, "sdimambro")
        with self.assertRaises(ValueError):
            RF.check_token(t, b"x" * 40, nonce_db=self.db)
        with self.assertRaises(ValueError):
            RF.check_token(t, K, now=time.time() + 300, nonce_db=self.db)
        with self.assertRaises(ValueError):
            RF.check_token(t[:-2] + "AA", K, nonce_db=self.db)
        with self.assertRaises(ValueError):
            RF.check_token(t, b"", nonce_db=self.db)

    def test_firma_delle_richieste(self):
        h = RF.sign_request(K, "GET", "/api/ext/v1/weather", "lat=41.9&lon=12.5")
        self.assertTrue(RF.check_request(h, "GET", "/api/ext/v1/weather", "lat=41.9&lon=12.5", k=K))
        self.assertFalse(RF.check_request(h, "GET", "/api/ext/v1/weather", "lat=0&lon=0", k=K))
        self.assertFalse(RF.check_request(h, "GET", "/api/ext/v1/weather", "lat=41.9&lon=12.5", k=K, now=time.time() + 600))
        self.assertFalse(RF.check_request("", "GET", "/", k=K))


if __name__ == "__main__":
    unittest.main()
