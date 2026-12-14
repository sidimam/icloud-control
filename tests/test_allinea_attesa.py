"""Prove della 3.54.4: dopo «Sposta nel cestino» o «Ripristina» la risposta non aspetta un confronto lento (14/12/2026: ~48 s,
l'app ha mostrato «Server non raggiungibile» con lo spostamento già fatto). Solo dati SINTETICI.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import os, sys, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sicurezza import _app  # noqa: E402


class AttesaDopoAzione(unittest.TestCase):
    def setUp(self):
        self.A = _app()

    def test_confronto_lento_non_blocca_la_risposta(self):
        A = self.A
        def lento():
            time.sleep(1.5); return {"persone": [], "totale": {}, "quando": 123.0}
        with mock.patch.object(A.AL_ENGINE, "compare", lento), mock.patch.object(A.SI, "agg_clear", lambda: None):
            t = time.time(); A.al_compare_after(wait=0.2); dt = time.time() - t
            self.assertLess(dt, 1.0)
            time.sleep(1.8)   # il confronto finisce in background e aggiorna la cache
            self.assertEqual(A._ALC["v"]["quando"], 123.0)

    def test_confronto_veloce_aggiornato_subito(self):
        A = self.A
        with mock.patch.object(A.AL_ENGINE, "compare", lambda: {"persone": [], "totale": {}, "quando": 456.0}), \
             mock.patch.object(A.SI, "agg_clear", lambda: None):
            A.al_compare_after(wait=5)
            self.assertEqual(A._ALC["v"]["quando"], 456.0)


if __name__ == "__main__":
    unittest.main()
