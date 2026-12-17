"""Prove della 3.58.0: campanelle di stato per servizio, account collegato e sessione Apple (verde, arancio, rosso, blu, grigio).
Dati SINTETICI: nessun container, nessuna sessione vera (il trust token è una stringa inventata).
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import hashlib, json, os, shutil, sys, tempfile, unittest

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


class Livelli(unittest.TestCase):
    def test_peggiore(self):
        A = _app()
        self.assertEqual(A.lv_worst(["ok", "off", "warn"]), "warn")
        self.assertEqual(A.lv_worst(["ok", "bad", "run"]), "bad")
        self.assertEqual(A.lv_worst(["off", "off"]), "off")
        self.assertEqual(A.lv_worst([]), "off")
        self.assertEqual(A.lv_worst(["wait", "ok"]), "ok")

    def test_servizio(self):
        s = _app().lv_service
        self.assertEqual(s({"on": False, "err": True}), "off")   # spento vince: non c'è niente da segnalare
        self.assertEqual(s({"on": True, "err": True, "warn": True}), "bad")
        self.assertEqual(s({"on": True, "warn": True}), "warn")
        self.assertEqual(s({"on": True, "running": True}), "run")
        self.assertEqual(s({"on": True, "waiting": True}), "wait")
        self.assertEqual(s({"on": True}), "ok")

    def test_account(self):
        a = _app().lv_account
        self.assertEqual(a({"running": "3 min fa", "error": "x", "mail": True})[0], "run")
        self.assertEqual(a({"relinked": True, "error": "x", "mail": True})[0], "wait")
        self.assertEqual(a({"error": "IMAP: login failed", "mail": True}), ("bad", "IMAP: login failed"))
        self.assertEqual(a({"warn": 2, "drive": True, "st": {"x": 1}})[0], "warn")
        self.assertEqual(a({"st": {"x": 1}})[0], "off")             # nessun servizio acceso
        self.assertEqual(a({"mail": True, "st": {"mail": {}}})[0], "ok")
        self.assertEqual(a({"mail": True, "st": {}})[0], "wait")

    def test_sessione(self):
        s = _app().lv_session
        self.assertEqual(s({"label": "Sofia", "auth": True, "apple_ko": {"dal": "x"}})[0], "run")
        lv, txt = s({"label": "Sofia", "apple_ko": {"dal": "17/12 09:44", "codice": 503, "prossimo": "17/12 10:14"}, "days": "53"})
        self.assertEqual(lv, "bad"); self.assertIn("17/12 09:44", txt); self.assertIn("503", txt)
        self.assertEqual(s({"label": "Sofia", "session_expired": True, "days": "53"})[0], "bad")   # giorni alti ma sessione rifiutata
        self.assertEqual(s({"label": "S", "days": "-2"})[0], "bad")
        self.assertEqual(s({"label": "S", "days": "14"})[0], "warn")
        self.assertEqual(s({"label": "S", "days": "15"})[0], "ok")
        self.assertEqual(s({"label": "S", "days": ""})[0], "wait")


class SessioneScaduta(unittest.TestCase):
    """«sessione_scaduta» del modulo PIM vale solo finché il trust token è lo stesso (impronta come session_mark di iclouddr)."""

    def _dir(self, token):
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "session_data"))
        json.dump({"trust_token": token}, open(os.path.join(d, "session_data", "finto.session"), "w"))
        return d

    def test_impronta_come_iclouddr(self):
        d = self._dir("token-inventato")
        self.assertEqual(_app().session_mark(d), hashlib.sha256(b"token-inventato").hexdigest()[:8])
        self.assertIsNone(_app().session_mark(tempfile.mkdtemp()))

    def test_scaduta_finche_non_si_rinnova(self):
        A = _app(); d = self._dir("vecchio")
        ps = {"sessione_scaduta": True, "sessione": A.session_mark(d)}
        self.assertTrue(A.session_expired(d, ps))
        json.dump({"trust_token": "nuovo"}, open(os.path.join(d, "session_data", "finto.session"), "w"))   # rinnovata col codice
        self.assertFalse(A.session_expired(d, ps))
        self.assertFalse(A.session_expired(d, {"sessione_scaduta": False, "sessione": A.session_mark(d)}))
        self.assertFalse(A.session_expired(d, None))


class TestoMaiVuoto(unittest.TestCase):
    def test_foto_senza_info(self):
        """3.59.2: il servizio Foto di Simone arrivava all'app con text vuoto."""
        src = open(os.path.join(GUI, "app.py")).read()
        self.assertIn('or (_("Attivo") if r["on"] else _("Non attivo"))', src)


class Pulsante(unittest.TestCase):
    def test_html(self):
        A = _app()
        with A.app.test_request_context("/"):
            import ui
            h = str(ui.stato("bad", "Apple rifiuta <l'accesso>", "Gmail"))
            self.assertIn('class="ibtn bbtn lv-bad"', h)
            self.assertIn('aria-label="Gmail: Errore"', h)
            self.assertIn("Errore\nApple rifiuta &lt;l&#39;accesso&gt;", h)   # testo escapato, stato in testa al popup
            self.assertIn("lv-wait", str(ui.stato("sconosciuto")))
            self.assertIn('data-info="Tutto in ordine"', str(ui.stato("ok", "Tutto in ordine")))   # niente doppione

    def test_schede(self):
        A = _app()
        rows = [{"name": "iCloud Drive", "icon": "folder", "badge": "b-blue", "on": True, "paths": [], "lv": "bad", "lv_txt": "sessione"},
                {"name": "Foto", "icon": "photo", "badge": "b-orange", "on": False, "paths": [], "lv": "off", "lv_txt": "non attivo"}]
        u = {"name": "sofia", "label": "Sofia", "exists": True, "running": True, "type": "iclouddrive", "days": "53", "session_expired": True,
             "sess_lv": "bad", "sess_txt": "Apple non accetta più la sessione di Sofia",
             "acct_groups": [{"title": "Apple · iCloud", "email": "s@example.com", "badge": "b-gray", "icon": "cloud", "rows": rows,
                              "lv": "bad", "lv_txt": "iCloud Drive: sessione"}]}
        with A.app.test_request_context("/"):
            from flask import render_template
            html = render_template("_user_card.html", u=u, ctx={})
        self.assertIn('aria-label="Sessione Apple: Errore"', html)
        self.assertIn('aria-label="Apple · iCloud: Errore"', html)
        self.assertIn('aria-label="Foto: Spento"', html)
        self.assertIn("sessione Apple non valida", html)
        self.assertNotIn("sessione: 53 giorni", html)   # i giorni del cookie ingannano quando Apple rifiuta la sessione


if __name__ == "__main__":
    unittest.main()
