"""Prove della 3.46.0: collegamento OAuth di Outlook e Gmail (oauth_link.py e rotte di app.py). Solo dati SINTETICI, nessuna
rete (Microsoft e Google sono finti). Si lanciano nell'immagine come le altre prove (servono Flask, pyotp, qrcode)."""
import json, os, shutil, stat, sys, tempfile, time, unittest, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "gui"))
from test_sicurezza import _app  # noqa: E402

PUB = "https://icloud.example.com"
MS_ID = "11111111-2222-3333-4444-555555555555"   # 3.47.3: gli ID finti hanno la forma vera di ciascun fornitore
G_ID = "123-finto.apps.googleusercontent.com"


class Base(unittest.TestCase):
    def setUp(self):
        A = self.A = _app(); OL = self.OL = A.OL
        self.d = tempfile.mkdtemp()
        # profili: admin e un utente che possiede solo la persona «luca»
        self.acc_old = A.accounts.FILE; A.accounts.FILE = os.path.join(self.d, "profiles.json"); A.accounts._CACHE.update(k=None, d={}, broken=False)
        json.dump({"seeded": True, "profiles": {"admin": {"role": "admin", "pw": "x"}, "luca": {"role": "user", "pw": "x"}}}, open(A.accounts.FILE, "w"))
        self.wiz = A.setup_wizard.active; A.setup_wizard.active = lambda: False
        # configurazione con due persone e un file degli account per ognuna
        self.cfg_old = open(A.CFG).read()
        c = json.loads(self.cfg_old); c["users"] = {"luca-drive": {"type": "iclouddrive", "container": "iclouddr-luca", "label": "Luca"},
                                                     "anna-drive": {"type": "iclouddrive", "container": "iclouddr-anna", "label": "Anna"}}
        json.dump(c, open(A.CFG, "w"))
        self.files = {}
        for n in ("luca-drive", "anna-drive"):
            os.makedirs(os.path.join(self.d, n)); self.files[n] = os.path.join(self.d, n, "pim-accounts.json")
        self.acc(n="luca-drive", accs=[{"id": "gmail", "type": "gmail", "label": "Gmail", "email": "luca@example.com", "password": "app-pw", "mail": True},
                                      {"id": "outlook", "type": "outlook", "label": "Outlook", "email": "luca@outlook.example", "mail": True}])
        self.acc(n="anna-drive", accs=[{"id": "gmail", "type": "gmail", "label": "Gmail", "email": "anna@example.com"}])
        self.orig = {k: getattr(A, k) for k in ("_acc_path", "_icloud_of", "notify", "utype")}
        A._acc_path = lambda u: self.files[next(k for k, v in A.cfg()["users"].items() if v["container"] == u["container"])]
        A._icloud_of = lambda prof: "luca-drive" if prof == "luca" else ""
        self.notifiche = []; A.notify = lambda c, t: self.notifiche.append(t)
        self.ol_file = OL.FILE; OL.FILE = os.path.join(self.d, "oauth-clients.json"); OL.PENDING.clear()
        self.ol_net = (OL._post, OL._get); self.posts = []
        A.OAUTH_ALERTS_OLD = A.OAUTH_ALERTS; A.OAUTH_ALERTS = os.path.join(self.d, "oauth-alerts.json")

    def tearDown(self):
        A, OL = self.A, self.OL
        for k, v in self.orig.items(): setattr(A, k, v)
        A.accounts.FILE = self.acc_old; A.accounts._CACHE.update(k=None, d={}, broken=False); A.setup_wizard.active = self.wiz
        open(A.CFG, "w").write(self.cfg_old); OL.FILE = self.ol_file; OL._post, OL._get = self.ol_net; OL.PENDING.clear()
        A.OAUTH_ALERTS = A.OAUTH_ALERTS_OLD; shutil.rmtree(self.d, ignore_errors=True)

    def acc(self, n="luca-drive", accs=None):
        if accs is not None:
            json.dump({"accounts": accs}, open(self.files[n], "w"))
        return {a["id"]: a for a in json.load(open(self.files[n]))["accounts"]}

    def client(self, user="admin", base=PUB):
        c = self.A.app.test_client(); self.base_url = base
        with c.session_transaction(base_url=base) as s:
            s["user"] = user; s["login_ts"] = s["seen_ts"] = time.time()
        return c

    def clienti(self):
        self.OL.save({"public_url": PUB, "microsoft": {"client_id": MS_ID, "client_secret": "MS-SEGRETO"},
                      "google": {"client_id": G_ID, "client_secret": "G-SEGRETO"}})

    def finto(self, email="luca@example.com", scope=None):
        def post(url, data):
            self.posts.append((url, dict(data)))
            if url.endswith("/revoke"):
                return 200, {}
            return 200, {"access_token": "AT", "refresh_token": "RT-NUOVO", "expires_in": 3600,
                         "scope": scope or self.OL.PROVIDERS["google"]["scope"]}
        self.OL._post = post; self.OL._get = lambda url, tok: {"email": email} if "google" in url else {"mail": email}


class TestFlusso(Base):
    def avvia(self, c, aid="gmail", n="luca-drive"):
        r = c.post(f"/u/{n}/accounts/{aid}/oauth/start", base_url=PUB)
        self.assertEqual(r.status_code, 302)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers["Location"]).query)
        return r.headers["Location"], {k: v[0] for k, v in q.items()}

    def test_collega_gmail(self):
        self.clienti(); self.finto()
        c = self.client("luca")
        loc, q = self.avvia(c)
        self.assertTrue(loc.startswith("https://accounts.google.com/"))
        self.assertEqual(q["redirect_uri"], PUB + "/oauth/google/callback")
        self.assertEqual(q["code_challenge_method"], "S256"); self.assertEqual(q["access_type"], "offline")
        self.assertNotIn("G-SEGRETO", loc)
        r = c.get(f"/oauth/google/callback?state={q['state']}&code=CODICE", base_url=PUB)
        self.assertEqual(r.status_code, 302)
        a = self.acc()["gmail"]
        self.assertEqual((a["auth"], a["oauth"]["refresh_token"], a["oauth"]["account"]), ("oauth", "RT-NUOVO", "luca@example.com"))
        self.assertNotIn("password", a); self.assertTrue(a["drive"])
        tok = [d for u, d in self.posts if u.endswith("/token")][0]
        self.assertEqual(tok["code_verifier"] and len(tok["code_verifier"]) > 40, True)
        self.assertTrue(os.path.exists(os.path.join(self.d, "luca-drive", "pim-run-now")))
        # lo stesso ritorno una seconda volta non vale più
        r = c.get(f"/oauth/google/callback?state={q['state']}&code=CODICE", base_url=PUB)
        self.assertEqual(len([1 for u, _d in self.posts if u.endswith("/token")]), 1)

    def test_state_di_un_altro_profilo_o_inventato(self):
        self.clienti(); self.finto()
        _loc, q = self.avvia(self.client("admin"))
        r = self.client("luca").get(f"/oauth/google/callback?state={q['state']}&code=X", base_url=PUB)
        self.assertEqual(r.status_code, 302); self.assertNotIn("auth", self.acc()["gmail"])
        r = self.client("luca").get("/oauth/google/callback?state=inventato&code=X", base_url=PUB)
        self.assertNotIn("auth", self.acc()["gmail"]); self.assertEqual(self.posts, [])

    def test_utente_non_collega_la_persona_di_un_altro(self):
        self.clienti(); self.finto()
        self.assertEqual(self.client("luca").post("/u/anna-drive/accounts/gmail/oauth/start", base_url=PUB).status_code, 403)

    def test_account_sbagliato_revocato(self):
        self.clienti(); self.finto(email="altro@example.com")
        c = self.client("luca"); _loc, q = self.avvia(c)
        c.get(f"/oauth/google/callback?state={q['state']}&code=X", base_url=PUB)
        self.assertNotIn("auth", self.acc()["gmail"])
        self.assertTrue(any(u.endswith("/revoke") and d["token"] == "RT-NUOVO" for u, d in self.posts))

    def test_solo_dall_indirizzo_pubblico(self):
        self.clienti(); self.finto()
        r = self.client("luca", base="http://192.168.0.50:8787").post("/u/luca-drive/accounts/gmail/oauth/start", base_url="http://192.168.0.50:8787")
        self.assertEqual(r.status_code, 302); self.assertNotIn("google.com", r.headers["Location"]); self.assertEqual(self.OL.PENDING, {})

    def test_senza_app_registrata(self):
        r = self.client("luca").post("/u/luca-drive/accounts/outlook/oauth/start", base_url=PUB)
        self.assertNotIn("microsoftonline", r.headers["Location"])

    def test_permesso_tolto_al_consenso(self):
        self.clienti(); self.finto(scope="openid email https://www.googleapis.com/auth/gmail.readonly")
        c = self.client("luca"); _loc, q = self.avvia(c)
        c.get(f"/oauth/google/callback?state={q['state']}&code=X", base_url=PUB)
        with c.session_transaction(base_url=PUB) as s:
            msgs = " ".join(m for _c, m in s.get("_flashes", []))
        self.assertIn("drive", msgs); self.assertIn("contacts", msgs)

    def test_scollega(self):
        self.clienti(); self.finto()
        c = self.client("luca"); _loc, q = self.avvia(c); c.get(f"/oauth/google/callback?state={q['state']}&code=X", base_url=PUB)
        st = os.path.join(self.d, "luca-drive", "pim-state", "gmail"); os.makedirs(st)
        json.dump({"refresh_token": "RT-RUOTATO"}, open(os.path.join(st, "oauth.json"), "w"))
        c.post("/u/luca-drive/accounts/gmail/oauth/disconnect", base_url=PUB)
        a = self.acc()["gmail"]; self.assertNotIn("oauth", a); self.assertNotIn("auth", a)
        self.assertTrue(any(u.endswith("/revoke") and d["token"] == "RT-RUOTATO" for u, d in self.posts))
        self.assertFalse(os.path.exists(os.path.join(st, "oauth.json")))


class TestAmministrazione(Base):
    def test_clienti_salvati_600_e_mai_mostrati(self):
        c = self.client("admin")
        r = c.post("/admin/oauth", data={"public_url": PUB + "/", "microsoft_client_id": MS_ID, "microsoft_client_secret": "MS-SEGRETO",
                                         "microsoft_secret_expires": "2028-12-01", "google_client_id": "", "google_client_secret": "X"}, base_url=PUB)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(stat.S_IMODE(os.stat(self.OL.FILE).st_mode), 0o600)
        d = self.OL.conf(); self.assertEqual(d["public_url"], PUB); self.assertEqual(d["microsoft"]["client_secret"], "MS-SEGRETO")
        self.assertNotIn("client_secret", d["google"])
        page = c.get("/account", base_url=PUB).get_data(as_text=True)
        self.assertNotIn("MS-SEGRETO", page); self.assertIn(PUB + "/oauth/microsoft/callback", page)
        self.assertEqual(self.client("luca").post("/admin/oauth", data={"public_url": "https://evil.example"}, base_url=PUB).status_code, 403)
        c.post("/admin/oauth", data={"public_url": "http://non-https.example"}, base_url=PUB)
        self.assertEqual(self.OL.conf()["public_url"], PUB)

    def test_segreto_nuovo_negli_account_collegati(self):
        self.clienti()
        a = self.acc(); a["outlook"].update(auth="oauth", oauth={"provider": "microsoft", "client_id": MS_ID, "client_secret": "VECCHIO", "refresh_token": "r"})
        self.acc(accs=list(a.values()))
        self.client("admin").post("/admin/oauth", data={"public_url": PUB, "microsoft_client_id": MS_ID, "microsoft_client_secret": "NUOVO",
                                                         "google_client_id": G_ID}, base_url=PUB)
        self.assertEqual(self.acc()["outlook"]["oauth"]["client_secret"], "NUOVO")


    def test_id_e_segreti_del_fornitore_giusto(self):
        """3.47.3: il 5/12/2026 ID e segreto di Google erano finiti nei campi Microsoft."""
        self.clienti(); c = self.client("admin"); prima = self.OL.conf()
        for dati in ({"microsoft_client_id": G_ID}, {"microsoft_client_id": "non-un-guid-1"}, {"google_client_id": MS_ID},
                     {"google_client_id": "123-finto"}, {"microsoft_client_id": MS_ID, "microsoft_client_secret": "GOCSPX-abc"},
                     {"microsoft_client_id": MS_ID, "microsoft_client_secret": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}):
            dati = {"public_url": PUB, "microsoft_client_id": MS_ID, "google_client_id": G_ID, **dati}
            c.post("/admin/oauth", data=dati, base_url=PUB)
            self.assertEqual(self.OL.conf(), prima, dati)   # rifiutato: niente salvato
        page = c.get("/account", base_url=PUB).get_data(as_text=True)
        self.assertIn("Secret ID", page)   # l'ultimo messaggio spiega cosa incollare
        c.post("/admin/oauth", data={"public_url": PUB, "microsoft_client_id": MS_ID.upper(), "microsoft_client_secret": "Abc~def.ghi_JKL-0123456789abcdefghijklmn",
                                     "google_client_id": G_ID, "google_client_secret": "GOCSPX-nuovo"}, base_url=PUB)
        d = self.OL.conf(); self.assertEqual(d["microsoft"]["client_id"], MS_ID.upper()); self.assertEqual(d["google"]["client_secret"], "GOCSPX-nuovo")


class TestModulo(Base):
    def test_errori_prima_del_collegamento_non_contano(self):
        """3.47.3: dopo un nuovo consenso la scheda dice «in attesa», non l'errore del giro precedente."""
        OL = self.OL; t = time.time()
        a = {"oauth": {"connected_at": t}}
        vecchio = {"mail": {"when": t - 50}, "errors": {"calendar": "HTTP 403"}, "error": "HTTP 403", "error_when": t - 60}
        s, nuovo = OL.fresh_status(a, vecchio)
        self.assertTrue(nuovo); self.assertEqual(s["errors"], {}); self.assertNotIn("error", s); self.assertEqual(s["mail"], vecchio["mail"])
        self.assertEqual(OL.fresh_status(a, {**vecchio, "error_when": t + 5}), ({**vecchio, "error_when": t + 5}, False))   # errore dopo il collegamento
        self.assertFalse(OL.fresh_status({}, vecchio)[1])   # senza OAuth: conta
        self.assertFalse(OL.fresh_status(a, {"errors": {"mail": "x"}})[1])   # iclouddr vecchio senza error_when: conta


    def test_caldav_standard_non_salvati(self):
        A = self.A
        with A.app.test_request_context():
            a = A._acc_from_form({"type": "gmail", "label": "Gmail", "email": "x@example.com", "caldav": "https://apidata.googleusercontent.com/caldav/v2/",
                                  "carddav": "https://dav.example.com/card/"})
            self.assertNotIn("caldav", a); self.assertEqual(a["carddav"], "https://dav.example.com/card/")
            a = A._acc_from_form({"type": "other", "caldav": "http://insicuro.example/"}); self.assertNotIn("caldav", a)
            a = A._acc_from_form({"type": "outlook", "password": "non-serve"}); self.assertNotIn("password", a)
            o = {"type": "gmail", "auth": "oauth", "oauth": {"provider": "google", "refresh_token": "r"}}
            a = A._acc_from_form({"type": "outlook"}, o); self.assertNotIn("oauth", a)   # tipo cambiato: collegamento tolto


class TestAvvisi(Base):
    def stato(self, rec, n="luca-drive"):
        json.dump({"accounts": {"gmail": rec}}, open(os.path.join(self.d, n, "pim-status.json"), "w"))

    def test_ricollega_una_volta(self):
        a = self.acc(); a["gmail"].update(auth="oauth", oauth={"provider": "google", "refresh_token": "r", "connected_at": time.time()})
        self.acc(accs=list(a.values()))
        self.stato({"oauth": {"ricollega": True}})
        self.A.oauth_check(); self.A.oauth_check()
        self.assertEqual(len(self.notifiche), 1); self.assertIn("ricollegato", self.notifiche[0])

    def test_google_oltre_8_giorni_ed_errori(self):
        t0 = time.time() - 9 * 86400
        a = self.acc(); a["gmail"].update(auth="oauth", oauth={"provider": "google", "refresh_token": "r", "connected_at": t0})
        self.acc(accs=list(a.values()))
        self.stato({"oauth": {"ok": True, "refreshed": t0 + 8 * 86400}, "errors": {"mail": "HTTP 500"}})
        self.A.oauth_check(); self.A.oauth_check(now=time.time() + 7 * 3600); self.A.oauth_check(now=time.time() + 8 * 3600)
        self.assertEqual(sum("8 giorni" in x for x in self.notifiche), 0)   # 3.54.3: niente avvisi di sola conferma
        self.assertEqual(sum("6 ore" in x for x in self.notifiche), 1)

    def test_niente_avviso_per_errori_di_prima_del_collegamento(self):
        t0 = time.time()
        a = self.acc(); a["gmail"].update(auth="oauth", oauth={"provider": "google", "refresh_token": "r", "connected_at": t0})
        self.acc(accs=list(a.values()))
        self.stato({"errors": {"contacts": "HTTP 403"}, "error": "HTTP 403", "error_when": t0 - 600})
        self.A.oauth_check(); self.A.oauth_check(now=t0 + 7 * 3600)
        self.assertFalse(any("6 ore" in x for x in self.notifiche))

    def test_segreto_microsoft_in_scadenza(self):
        self.clienti(); d = self.OL.conf(); d["microsoft"]["secret_expires"] = time.strftime("%Y-%m-%d", time.localtime(time.time() + 20 * 86400)); self.OL.save(d)
        a = self.acc(); a["outlook"].update(auth="oauth", oauth={"provider": "microsoft", "refresh_token": "r", "connected_at": time.time()})
        self.acc(accs=list(a.values()))
        self.A.oauth_check(); self.A.oauth_check()
        self.assertEqual(sum("scade fra" in x for x in self.notifiche), 1)


if __name__ == "__main__":
    unittest.main()
