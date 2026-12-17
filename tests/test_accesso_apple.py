"""Prove della 3.57.0: esiti dell'accesso Apple senza codice. Log SINTETICI di /tmp/2fa.log come li scrivono `icloud --username`
di iclouddr 0.4.7 (Apple rifiuta il servizio: messaggio ICLOUDDR ed EXIT=75) e delle immagini precedenti (503, poi «Bad username
or password» e il prompt della password), più il blocco di un secondo accesso e lo stato accesso-apple.json nella scheda.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import json, os, shutil, subprocess, sys, tempfile, unittest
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


NUOVA_503 = ("ICLOUDDR: Apple al momento rifiuta l'accesso (HTTP 503): non è un problema di password, la password salvata resta "
             "com'è. Nessun codice in arrivo: riprova più tardi.\nEXIT=75\n")
VECCHIA_503 = ("Failed to initiate srp authentication. (Service Temporarily Unavailable (503))\n"
               "Bad username or password for sofia@example.com\nEnter iCloud password for sofia@example.com: ")
SENZA_PASSWORD = "Enter iCloud password for sofia@example.com: "
CODICE = "\nTwo-factor authentication required.\nPlease enter validation code\n(string) --> "
VALIDA = "EXIT=0\n"
SBAGLIATA = ("Bad username or password for sofia@example.com\nBad username or password for sofia@example.com\n"
             "RuntimeError: Bad username or password for sofia@example.com\nEXIT=1\n")


class Stati(unittest.TestCase):
    def test_stati_dal_log(self):
        s = _app().d_auth_state
        self.assertEqual(s(NUOVA_503), "unavailable")
        self.assertEqual(s(VECCHIA_503), "unavailable")   # prima che la vecchia CLI cancellasse la password
        self.assertEqual(s(SENZA_PASSWORD), "password")
        self.assertEqual(s(CODICE), "code")
        self.assertEqual(s(VALIDA), "valid")
        self.assertEqual(s(SBAGLIATA), "error")
        self.assertIsNone(s(""))

    def _esito(self, log):
        A = _app(); cmds = []

        def dexec(c, cmd, timeout=60, args=()):
            cmds.append(cmd)
            return 0, (log if cmd.startswith("tail") else ""), ""
        with mock.patch.object(A, "dexec", side_effect=dexec), mock.patch.object(A.time, "sleep"):
            st, _out = A.d_auth_outcome("iclouddr-prova", wait=3)
        return st, cmds

    def test_password_e_503_chiudono_il_comando(self):
        for log, atteso in ((SENZA_PASSWORD, "password"), (VECCHIA_503, "unavailable"), (NUOVA_503, "unavailable")):
            st, cmds = self._esito(log)
            self.assertEqual(st, atteso)
            self.assertTrue(any("pkill" in c and "/tmp/2fa.lock" in c for c in cmds), cmds)

    def test_codice_non_chiude_niente(self):
        st, cmds = self._esito(CODICE)
        self.assertEqual(st, "code")
        self.assertFalse(any("pkill" in c for c in cmds))


class UnoAllaVolta(unittest.TestCase):
    def test_secondo_accesso_non_parte(self):
        A = _app(); cmds = []

        def dexec(c, cmd, timeout=60, args=()):
            cmds.append(cmd)
            return 0, "GIA_IN_CORSO\n", ""
        with mock.patch.object(A, "dexec", side_effect=dexec):
            self.assertFalse(A.d_start_auth("iclouddr-prova", "sofia@example.com"))
        # solo la guardia: niente rm del log o della sessione nuova, niente lancio
        self.assertEqual(len(cmds), 1); self.assertIn("pgrep", cmds[0]); self.assertIn("/tmp/2fa.lock", cmds[0])
        cmds.clear()

        def dexec2(c, cmd, timeout=60, args=()):
            cmds.append(cmd)
            return 0, "PARTENZA\n", ""
        with mock.patch.object(A, "dexec", side_effect=dexec2):
            self.assertTrue(A.d_start_auth("iclouddr-prova", "sofia@example.com"))
        self.assertEqual(len(cmds), 2)
        # 3.57.1: la guardia non contiene il testo del comando che cerca (pgrep troverebbe sé stessa)
        self.assertNotIn("icloud --username", cmds[0])
        self.assertIn("icloud", cmds[1]); self.assertIn("rm -rf /tmp/2fa.fifo /tmp/2fa.lock", cmds[1])

    def test_blocco_nella_shell(self):
        """La guardia vera in sh: il primo avvio passa, il secondo entro 1 minuto no; con il blocco vecchio si riparte."""
        A = _app(); d = tempfile.mkdtemp(); lock = os.path.join(d, "lock")
        guard = A.D_AUTH_GUARD.replace("/tmp/2fa.lock", lock)
        r1 = subprocess.run(["sh", "-c", guard], capture_output=True, text=True)
        r2 = subprocess.run(["sh", "-c", guard], capture_output=True, text=True)
        self.assertIn("PARTENZA", r1.stdout)
        self.assertIn("GIA_IN_CORSO", r2.stdout); self.assertNotIn("PARTENZA", r2.stdout)
        os.utime(lock, (0, 0))   # blocco di un accesso finito male, più vecchio di 1 minuto
        r3 = subprocess.run(["sh", "-c", guard], capture_output=True, text=True)
        self.assertIn("PARTENZA", r3.stdout)


class AppIPhone(unittest.TestCase):
    def test_stato_per_l_app(self):
        A = _app(); import devices as D
        u = {"type": "iclouddrive", "container": "iclouddr-prova", "apple_id": "sofia@example.com"}
        tg = mock.Mock()

        def prova(start, esito):
            # devices legge le funzioni di app da devices._G (copiato all'avvio): si sostituiscono lì
            finto = {"utype": lambda x: "iclouddrive", "valid_apple": lambda x: True, "d_force": lambda x: False,
                     "d_start_auth": lambda *a, **k: start, "d_auth_outcome": lambda c: esito, "telegram": tg,
                     "D_MSG": A.D_MSG, "cfg": lambda: {}}
            with A.app.test_request_context("/"), mock.patch.dict(D._G, finto):
                return D.act_auth("sofia", u)
        ok, msg, st = prova(True, ("password", SENZA_PASSWORD))
        self.assertEqual((ok, st), (False, "password")); self.assertIn("password", msg)
        ok, msg, st = prova(True, ("unavailable", NUOVA_503))
        self.assertEqual((ok, st), (False, "unavailable")); self.assertIn("Apple al momento rifiuta", msg)
        ok, msg, st = prova(False, None)
        self.assertEqual((ok, st), (False, "running"))
        tg.assert_not_called()   # nessun «Apple invia il codice» su Telegram


class SchedaPersona(unittest.TestCase):
    def test_apple_ko(self):
        A = _app(); d = tempfile.mkdtemp()
        self.assertIsNone(A.apple_ko(d))
        import time
        t = time.mktime((2026, 12, 16, 7, 45, 0, 0, 0, -1))
        json.dump({"dal": t, "ultimo": t + 7200, "tentativi": 3, "prossimo": t + 7200 + 7200, "codice": 503, "errore": "x"},
                  open(os.path.join(d, "accesso-apple.json"), "w"))
        k = A.apple_ko(d)
        self.assertEqual((k["dal"], k["ultimo"], k["prossimo"], k["tentativi"], k["codice"]), ("16/12 07:45", "16/12 09:45", "16/12 11:45", 3, 503))
        with A.app.test_request_context("/"):
            from flask import render_template
            html = render_template("_user_card.html", u={"name": "sofia", "label": "Sofia", "exists": True, "running": True,
                                                            "type": "x", "apple_ko": k}, ctx={})
        self.assertIn("Apple rifiuta l&#39;accesso dal 16/12 07:45", html)


class Bot(unittest.TestCase):
    """d_outcome di bot.sh con un `docker` finto che restituisce il log sintetico."""

    def _bot(self, log):
        d = tempfile.mkdtemp()
        open(os.path.join(d, "log"), "w").write(log)
        open(os.path.join(d, "docker"), "w").write(
            '#!/bin/sh\ncase "$*" in *tail*) cat "%s/log";; *pkill*) echo KILL >> "%s/chiamate";; esac\n' % (d, d))
        os.chmod(os.path.join(d, "docker"), 0o755)
        src = open(os.path.join(ROOT, "bot.sh")).read()
        fn = src[src.index("d_kill(){"):src.index("  done; echo running; }") + len("  done; echo running; }")]
        r = subprocess.run(["bash", "-c", "sleep(){ :; }\n" + fn + "\nd_outcome prova"], capture_output=True, text=True,
                           env=dict(os.environ, PATH=d + ":" + os.environ.get("PATH", "")))
        return r.stdout.strip(), os.path.exists(os.path.join(d, "chiamate"))

    def test_bot(self):
        self.assertEqual(self._bot(NUOVA_503), ("unavailable", True))
        self.assertEqual(self._bot(VECCHIA_503), ("unavailable", True))
        self.assertEqual(self._bot(SENZA_PASSWORD), ("password", True))
        self.assertEqual(self._bot(CODICE), ("code", False))
        self.assertEqual(self._bot(VALIDA), ("valid", False))


if __name__ == "__main__":
    unittest.main()
