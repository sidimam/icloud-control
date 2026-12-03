"""Accesso con Pocket ID (OpenID Connect, 3.38.0): la passkey al posto di password e codice a 6 cifre.

Si attiva con tre variabili d'ambiente (a casa da `--env-file=/boot/config/secrets/icloud-control-oidc.env`, mai nel modello):
OIDC_ISSUER (es. https://id.manieridimambro.it), OIDC_CLIENT_ID, OIDC_CLIENT_SECRET; OIDC_LABEL cambia il nome del pulsante.
Senza, la pagina d'accesso resta quella di sempre.

- Flusso «authorization code» con PKCE (S256), `state` e `nonce` casuali nel cookie firmato della sessione.
- Il codice si scambia server-to-server con il segreto del client (client_secret_basic); l'ID token si controlla davvero:
  firma RS256 con le chiavi pubblicate dal provider (JWKS), emittente, destinatario, scadenza e nonce. La firma si verifica in
  Python puro (RSA PKCS#1 v1.5, la stessa di Pocket ID): l'immagine non ha bisogno di librerie in più.
- Un utente del provider entra solo nel profilo a cui è **collegato** (`oidc_sub` in profiles.json, per `sub`): mai per nome
  utente o email, che nel provider si possono cambiare. Lo collega il profilo stesso da «Il mio profilo» o l'amministratore.
Stesso schema del Raccoglitore di famiglia (crm/oidc.py), che lo usa dalla 0.2.30."""
import base64, hashlib, hmac, json, os, time, urllib.error, urllib.parse, urllib.request

TIMEOUT = 8
UA = "icloud-control"        # Cloudflare rifiuta lo user agent predefinito di Python (403)
SKEW = 120
_CACHE = {}                  # issuer → (istante, discovery) e jwks_uri → (istante, chiavi)
OPENER = None                # le prove mettono qui un finto provider
# DigestInfo DER di SHA-256 (RFC 8017, 9.2): quello che una firma RS256 contiene dopo il riempimento
_SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


class OIDCError(Exception):
    """Il motivo è per il log; alla persona si mostra un messaggio semplice."""


def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def conf(env=None):
    env = os.environ if env is None else env
    issuer = (env.get("OIDC_ISSUER") or "").strip().rstrip("/")
    client = (env.get("OIDC_CLIENT_ID") or "").strip()
    secret = (env.get("OIDC_CLIENT_SECRET") or "").strip()
    if issuer.startswith(("https://", "http://")) and client and secret:
        return {"issuer": issuer, "client_id": client, "secret": secret, "label": (env.get("OIDC_LABEL") or "").strip() or "Pocket ID"}
    return None


def _get_json(url, opener=None, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    try:
        with (opener or OPENER or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise OIDCError(f"{url}: HTTP {e.code}") from None
    except (OSError, ValueError) as e:
        raise OIDCError(f"{url}: {type(e).__name__}") from None


def discovery(issuer, opener=None):
    hit = _CACHE.get(issuer)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    d = _get_json(issuer + "/.well-known/openid-configuration", opener)
    if (d.get("issuer") or "").rstrip("/") != issuer:
        raise OIDCError("issuer diverso nella discovery")
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not d.get(k):
            raise OIDCError(f"discovery senza {k}")
    _CACHE[issuer] = (time.time(), d)
    return d


def _keys(jwks_uri, opener=None, fresh=False):
    hit = _CACHE.get(jwks_uri)
    if hit and not fresh and time.time() - hit[0] < 3600:
        return hit[1]
    keys = _get_json(jwks_uri, opener).get("keys") or []
    _CACHE[jwks_uri] = (time.time(), keys)
    return keys


def rs256_valid(n, e, signed, sig):
    """Verifica RSASSA-PKCS1-v1_5 con SHA-256: sig^e mod n deve essere 00 01 FF…FF 00 DigestInfo hash."""
    k = (n.bit_length() + 7) // 8
    if k < 128 or len(sig) != k:                      # chiavi sotto i 1024 bit: no
        return False
    s = int.from_bytes(sig, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_INFO + hashlib.sha256(signed).digest()
    want = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, want)


def verify_jwt(token, keys):
    """Controlla la firma RS256 e restituisce le claim. Emittente e scadenza li controlla `validate`."""
    try:
        h64, p64, s64 = token.split(".")
        header, claims, sig = json.loads(b64d(h64)), json.loads(b64d(p64)), b64d(s64)
    except ValueError:
        raise OIDCError("token malformato") from None
    if header.get("alg") != "RS256":
        raise OIDCError(f"algoritmo {header.get('alg')} non accettato")
    kid = header.get("kid")
    cands = [k for k in keys if k.get("kty") == "RSA" and (not kid or k.get("kid") == kid) and k.get("use", "sig") == "sig"]
    if not cands:
        raise OIDCError("chiave sconosciuta")
    signed = f"{h64}.{p64}".encode()
    for jwk in cands:
        try:
            n, e = int.from_bytes(b64d(jwk["n"]), "big"), int.from_bytes(b64d(jwk["e"]), "big")
        except (KeyError, ValueError):
            continue
        if rs256_valid(n, e, signed, sig):
            return claims
    raise OIDCError("firma non valida")


def validate(claims, issuer, client_id, nonce, now=None):
    now = now or time.time()
    if (claims.get("iss") or "").rstrip("/") != issuer:
        raise OIDCError("emittente diverso")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds or (len(auds) > 1 and claims.get("azp") != client_id):
        raise OIDCError("destinatario diverso")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - SKEW:
        raise OIDCError("token scaduto")
    if isinstance(claims.get("iat"), (int, float)) and claims["iat"] > now + SKEW:
        raise OIDCError("token dal futuro")
    if not nonce or claims.get("nonce") != nonce:
        raise OIDCError("nonce diverso")
    if not claims.get("sub"):
        raise OIDCError("sub mancante")
    return claims


def start(c, redirect_uri, opener=None):
    """L'indirizzo a cui mandare il browser e lo stato da ricordare (nel cookie firmato) fino al ritorno."""
    d = discovery(c["issuer"], opener)
    st = {"state": b64u(os.urandom(18)), "nonce": b64u(os.urandom(18)), "verifier": b64u(os.urandom(48)),
          "redirect_uri": redirect_uri, "t": int(time.time())}
    q = {"response_type": "code", "client_id": c["client_id"], "redirect_uri": redirect_uri, "scope": "openid profile email",
         "state": st["state"], "nonce": st["nonce"], "code_challenge_method": "S256",
         "code_challenge": b64u(hashlib.sha256(st["verifier"].encode()).digest())}
    sep = "&" if "?" in d["authorization_endpoint"] else "?"
    return d["authorization_endpoint"] + sep + urllib.parse.urlencode(q), st


def finish(c, st, args, opener=None, now=None):
    """Dal ritorno del provider alle claim verificate dell'ID token."""
    if not st or not args.get("state") or args.get("state") != st.get("state"):
        raise OIDCError("state diverso o mancante")
    if time.time() - int(st.get("t") or 0) > 600:
        raise OIDCError("accesso iniziato da più di 10 minuti")
    if args.get("error"):
        raise OIDCError("il provider ha risposto: " + str(args.get("error"))[:60])
    if args.get("iss") and args["iss"].rstrip("/") != c["issuer"]:
        raise OIDCError("iss diverso nella risposta")
    code = args.get("code")
    if not code:
        raise OIDCError("codice mancante")
    d = discovery(c["issuer"], opener)
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code, "redirect_uri": st["redirect_uri"],
                                   "code_verifier": st["verifier"]}).encode()
    basic = base64.b64encode(f"{urllib.parse.quote(c['client_id'], safe='')}:{urllib.parse.quote(c['secret'], safe='')}".encode()).decode()
    tok = _get_json(d["token_endpoint"], opener, data=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded", "Authorization": "Basic " + basic})
    idt = tok.get("id_token")
    if not idt:
        raise OIDCError("nessun id_token")
    try:
        claims = verify_jwt(idt, _keys(d["jwks_uri"], opener))
    except OIDCError:
        claims = verify_jwt(idt, _keys(d["jwks_uri"], opener, fresh=True))      # il provider può aver ruotato la chiave
    return validate(claims, c["issuer"], c["client_id"], st["nonce"], now)
