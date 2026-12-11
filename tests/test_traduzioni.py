"""Prove della 3.54.1: nessuna funzione copre «_» (la traduzione) con una variabile. In u_code `rc, out, _ = dexec(...)`
rendeva `_` locale in tutta la funzione: il codice 2FA accettato dava 500 invece di «sessione Apple rinnovata» (11/12/2026).
Solo dati SINTETICI. Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import ast, glob, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)


class NessunaOmbra(unittest.TestCase):
    def test_nessuna_funzione_assegna_e_chiama_underscore(self):
        trovate = []
        for f in sorted(glob.glob(os.path.join(GUI, "*.py"))):
            for fn in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
                scrive = any(isinstance(n, ast.Name) and n.id == "_" and isinstance(n.ctx, ast.Store) for n in ast.walk(fn))
                chiama = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_" for n in ast.walk(fn))
                if scrive and chiama: trovate.append(f"{os.path.basename(f)}:{fn.name}")
        self.assertEqual(trovate, [])


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


class CodiceDrive(unittest.TestCase):
    def _chiama(self, log):
        A = _app()
        u = {"container": "iclouddr-prova", "type": "iclouddrive"}
        fatti = []
        with mock.patch.object(A, "cfg", return_value={"users": {"prova": u}}), \
             mock.patch.object(A, "d_auth_running", return_value=True), \
             mock.patch.object(A, "d_send_code", lambda c, code: fatti.append(("codice", code))), \
             mock.patch.object(A, "dexec", return_value=(0, log, "")), \
             mock.patch.object(A, "d_finish", lambda c: fatti.append(("fine", c))), \
             mock.patch.object(A, "sh", lambda args, *a, **k: fatti.append(tuple(args)) or (0, "", "")), \
             mock.patch.object(A.time, "sleep", lambda s: None):
            with A.app.test_request_context("/u/prova/code", method="POST", data={"code": "123456"}):
                r = A.u_code("prova")
                from flask import get_flashed_messages
                return r, get_flashed_messages(), fatti

    def test_codice_accettato(self):
        r, msg, fatti = self._chiama("Please enter validation code\n(string) --> \nEXIT=0\n")
        self.assertEqual(r.status_code, 302)
        self.assertIn(("fine", "iclouddr-prova"), fatti)
        self.assertIn(("docker", "restart", "iclouddr-prova"), fatti)
        self.assertTrue(any("rinnovata" in m for m in msg), msg)

    def test_esito_non_confermato(self):
        r, msg, fatti = self._chiama("Please enter validation code\n(string) --> \n")
        self.assertEqual(r.status_code, 302)
        self.assertNotIn(("fine", "iclouddr-prova"), fatti)
        self.assertTrue(any("non ancora confermato" in m for m in msg), msg)


if __name__ == "__main__":
    unittest.main()
