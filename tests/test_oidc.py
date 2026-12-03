"""Prove dell'accesso con Pocket ID (3.38.0): firma RS256 in Python puro e flusso completo con un finto provider.
Solo dati SINTETICI: la chiave RSA si genera qui a ogni prova. Si lanciano nell'immagine (servono Flask, pyotp, qrcode):
docker run --rm -v "$PWD":/src -w /src --entrypoint python3 ghcr.io/sidimam/icloud-control:latest -m unittest discover -s tests"""
import base64, hashlib, io, json, os, random, sys, tempfile, time, unittest, urllib.parse

GUI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")
sys.path.insert(0, GUI)
import oidc as OIDC  # noqa: E402

ISS = "https://id.example.invalid"
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _prime(bits, rnd):
    while True:
        n = rnd.getrandbits(bits) | (1 << (bits - 1)) | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and all(pow(a, n - 1, n) == 1 for a in (2, 3, 5, 7, 11)):
            d, s = n - 1, 0
            while d % 2 == 0:
                d //= 2; s += 1
            if all(_mr(a, d, s, n) for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)):
                return n


def _mr(a, d, s, n):
    x = pow(a, d, n)
    if x in (1, n - 1):
        return True
    for _ in range(s - 1):
        x = pow(x, 2, n)
        if x == n - 1:
            return True
    return False


class Key:
    def __init__(self, seed):
        rnd = random.Random(seed)
        while True:
            p, q = _prime(512, rnd), _prime(512, rnd)
            phi = (p - 1) * (q - 1)
            if p != q and phi % 65537:
                break
        self.n, self.e, self.d = p * q, 65537, pow(65537, -1, phi)
        self.k = (self.n.bit_length() + 7) // 8

    def sign(self, data):
        t = SHA256_INFO + hashlib.sha256(data).digest()
        em = b"\x00\x01" + b"\xff" * (self.k - len(t) - 3) + b"\x00" + t
        return pow(int.from_bytes(em, "big"), self.d, self.n).to_bytes(self.k, "big")

    def jwk(self, kid="k1"):
        return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", "n": OIDC.b64u(self.n.to_bytes(self.k, "big")),
                "e": OIDC.b64u(self.e.to_bytes(3, "big"))}

    def jwt(self, claims, alg="RS256", kid="k1"):
        h = OIDC.b64u(json.dumps({"alg": alg, "kid": kid, "typ": "JWT"}).encode())
        p = OIDC.b64u(json.dumps(claims).encode())
        return f"{h}.{p}.{OIDC.b64u(self.sign(f'{h}.{p}'.encode()))}"


KEY, OTHER = Key(1), Key(2)


class TestFirma(unittest.TestCase):
    def test_rs256(self):
        c = {"iss": ISS, "sub": "x"}
        t = KEY.jwt(c)
        self.assertEqual(OIDC.verify_jwt(t, [KEY.jwk()]), c)
        h, p, s = t.split(".")
        forged = OIDC.b64u(json.dumps({"iss": ISS, "sub": "admin"}).encode())
        for bad in (f"{h}.{forged}.{s}", f"{h}.{p}.", t[:-4] + "AAAA"):
            with self.assertRaises(OIDC.OIDCError):
                OIDC.verify_jwt(bad, [KEY.jwk()])
        with self.assertRaises(OIDC.OIDCError):
            OIDC.verify_jwt(t, [OTHER.jwk()])                      # chiave di un altro
        none = OIDC.b64u(json.dumps({"alg": "none"}).encode())
        with self.assertRaises(OIDC.OIDCError):
            OIDC.verify_jwt(f"{none}.{p}.", [KEY.jwk()])
        hs = OIDC.b64u(json.dumps({"alg": "HS256", "kid": "k1"}).encode())
        with self.assertRaises(OIDC.OIDCError):
            OIDC.verify_jwt(f"{hs}.{p}.{s}", [KEY.jwk()])

    def test_validate(self):
        good = {"iss": ISS, "aud": "ic", "sub": "s", "exp": time.time() + 60, "nonce": "n"}
        self.assertEqual(OIDC.validate(good, ISS, "ic", "n"), good)
        for bad in (dict(good, iss="https://altro.invalid"), dict(good, aud="altro"), dict(good, exp=time.time() - 999),
                    dict(good, nonce="m"), dict(good, sub="")):
            with self.assertRaises(OIDC.OIDCError):
                OIDC.validate(bad, ISS, "ic", "n")

    def test_conf(self):
        self.assertIsNone(OIDC.conf({"OIDC_ISSUER": ISS, "OIDC_CLIENT_ID": "ic"}))
        c = OIDC.conf({"OIDC_ISSUER": ISS + "/", "OIDC_CLIENT_ID": "ic", "OIDC_CLIENT_SECRET": "s"})
        self.assertEqual((c["issuer"], c["label"]), (ISS, "Pocket ID"))


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Provider:
    def __init__(self, sub):
        self.sub, self.auth = sub, {}

    def __call__(self, req, timeout=0):
        url = req.full_url
        if url.endswith("/.well-known/openid-configuration"):
            body = {"issuer": ISS, "authorization_endpoint": ISS + "/authorize", "token_endpoint": ISS + "/api/oidc/token",
                    "jwks_uri": ISS + "/.well-known/jwks.json"}
        elif url.endswith("/jwks.json"):
            body = {"keys": [KEY.jwk()]}
        elif url.endswith("/token"):
            form = dict(urllib.parse.parse_qsl(req.data.decode()))
            assert req.get_header("Authorization", "").startswith("Basic ")
            assert OIDC.b64u(hashlib.sha256(form["code_verifier"].encode()).digest()) == self.auth["code_challenge"]
            assert form["redirect_uri"] == self.auth["redirect_uri"]
            body = {"id_token": KEY.jwt({"iss": ISS, "aud": "icloud-control", "sub": self.sub, "exp": time.time() + 300,
                                         "iat": time.time(), "nonce": self.auth["nonce"], "preferred_username": "utente-prova"})}
        else:
            raise AssertionError(url)
        return _Resp(json.dumps(body).encode())


CF = {"Cf-Ray": "8f0000000000-MXP", "Cf-Connecting-Ip": "198.51.100.7", "Host": "icloud.example.invalid"}


class TestFlusso(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.update(APP_DIR=tempfile.mkdtemp(), OIDC_ISSUER=ISS, OIDC_CLIENT_ID="icloud-control",
                          OIDC_CLIENT_SECRET="segreto-di-prova")
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        import shutil
        shutil.copy(os.path.join(GUI, "config.example.json"), os.path.join(os.environ["APP_DIR"], "config.json"))
        import app as A
        cls.A = A
        A.accounts.add("prova", "user", "password-di-prova-1")
        A.accounts.add("altro", "user", "password-di-prova-2")

    def setUp(self):
        OIDC._CACHE.clear()
        self.A.FAILS.clear()

    def _go(self, c, sub, start, headers=None):
        prov = OIDC.OPENER = Provider(sub)
        r = c.get(start, headers=headers or {})
        self.assertEqual(r.status_code, 302, r.data[:200])
        self.assertTrue(r.headers["Location"].startswith(ISS + "/authorize?"))
        prov.auth = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["Location"]).query))
        self.assertEqual(prov.auth["code_challenge_method"], "S256")
        return prov, c.get("/login/pocket-id/callback?" + urllib.parse.urlencode({"code": "c1", "state": prov.auth["state"], "iss": ISS}),
                           headers=headers or {})

    def _user(self, c, host="localhost"):
        with c.session_transaction(base_url=f"http://{host}") as s:      # il cookie vale per il nome da cui è arrivato
            return s.get("user")

    def test_collega_ed_entra(self):
        c = self.A.app.test_client()
        self.assertEqual(c.post("/login", data={"user": "prova", "password": "password-di-prova-1"}).status_code, 302)
        self.assertIn(b"/login/pocket-id?link=1", c.get("/account").data)
        _, r = self._go(c, "sub-prova", "/login/pocket-id?link=1")
        self.assertTrue(r.headers["Location"].endswith("/account"))
        self.assertEqual(self.A.accounts.get("prova")["oidc_sub"], "sub-prova")
        # lo stesso utente di Pocket ID non si collega a un secondo profilo
        c2 = self.A.app.test_client()
        c2.post("/login", data={"user": "altro", "password": "password-di-prova-2"})
        self._go(c2, "sub-prova", "/login/pocket-id?link=1")
        self.assertFalse(self.A.accounts.get("altro").get("oidc_sub"))
        # un browser nuovo entra con la passkey, nel profilo collegato e alla pagina chiesta
        nb = self.A.app.test_client()
        self.assertIn(b"/login/pocket-id", nb.get("/login").data)
        prov, r = self._go(nb, "sub-prova", "/login/pocket-id?next=/files&remember=on")
        self.assertEqual(prov.auth["redirect_uri"], "http://localhost/login/pocket-id/callback")
        self.assertTrue(r.headers["Location"].endswith("/files"))
        self.assertEqual(self._user(nb), "prova")
        # un utente non collegato no; lo state rifatto nemmeno
        _, r = self._go(self.A.app.test_client(), "sub-sconosciuto", "/login/pocket-id")
        self.assertEqual(r.status_code, 403)
        x = self.A.app.test_client()
        x.get("/login/pocket-id")
        self.assertEqual(x.get("/login/pocket-id/callback?code=c&state=inventato").status_code, 400)
        self.assertIsNone(self._user(x))
        # scollegato da «Il mio profilo»: non entra più
        c.post("/account", data={"action": "oidc_unlink"})
        _, r = self._go(self.A.app.test_client(), "sub-prova", "/login/pocket-id")
        self.assertEqual(r.status_code, 403)

    def test_da_fuori_solo_pocket_id(self):
        c = self.A.app.test_client()
        home = c.get("/login").data
        self.assertIn(b'name="password"', home)
        out = c.get("/login", headers=CF).data
        self.assertNotIn(b'name="password"', out)
        self.assertIn(b"/login/pocket-id", out)
        # la password da fuori è rifiutata dal server, non solo nascosta; codice e recupero rimandano all'accesso
        r = c.post("/login", data={"user": "prova", "password": "password-di-prova-1"}, headers=CF)
        self.assertEqual(r.status_code, 403)
        self.assertIsNone(self._user(c))
        self.assertEqual(c.get("/recover", headers=CF).status_code, 302)
        self.assertEqual(c.get("/login/2fa", headers=CF).status_code, 302)
        # da fuori il ritorno è in https sul nome pubblico
        self.A.accounts.link_oidc("altro", "sub-altro")
        prov, r = self._go(c, "sub-altro", "/login/pocket-id", headers=CF)
        self.assertEqual(prov.auth["redirect_uri"], "https://icloud.example.invalid/login/pocket-id/callback")
        self.assertEqual(self._user(c, "icloud.example.invalid"), "altro")
        # anche un nome pubblico senza le intestazioni di Cloudflare conta come fuori
        self.assertNotIn(b'name="password"', self.A.app.test_client().get("/login", headers={"Host": "icloud.example.invalid"}).data)


if __name__ == "__main__":
    unittest.main()
