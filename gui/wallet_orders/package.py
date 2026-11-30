"""Pacchetto .order: file sorgente → manifest.json (SHA-256) → firma PKCS #7 staccata (openssl) → zip con estensione .order.

Il firmatario è il certificato «Order Type ID Certificate» del team con la sua chiave privata e l'intermedio Apple WWDR
che l'ha emesso. Chiavi e certificati stanno fuori dal repository e fuori dall'immagine (mount in sola lettura, 600):
qui si leggono solo i percorsi. Un .p12 viene aperto in una cartella temporanea 700 cancellata subito dopo.
"""
import hashlib, io, json, os, shutil, subprocess, tempfile, zipfile

from . import validate as V

OPENSSL = os.environ.get("OPENSSL", "openssl")
MAX_SIZE = 5 * 1024 * 1024   # Apple: pacchetto sotto i 5 MB


class SignError(RuntimeError):
    pass


def _run(args, **kw):
    r = subprocess.run(args, capture_output=True, **kw)
    if r.returncode != 0:
        # mai stampare percorsi di password o contenuti: solo l'ultima riga dell'errore di openssl
        msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise SignError(f"{os.path.basename(args[0])} {args[1]}: {msg[-1] if msg else 'errore'}")
    return r.stdout


class Signer:
    """cert/key/wwdr in PEM, oppure p12 (+ file della password) e wwdr."""

    def __init__(self, wwdr, cert=None, key=None, p12=None, p12_password_file=None):
        self.wwdr, self.cert, self.key, self.p12, self.pwfile = wwdr, cert, key, p12, p12_password_file
        if not wwdr or not os.path.exists(wwdr):
            raise SignError("manca l'intermedio Apple WWDR (PEM)")
        if not ((cert and key) or p12):
            raise SignError("serve cert+key oppure p12")

    @classmethod
    def from_config(cls, c):
        return cls(c.get("wwdr"), c.get("cert"), c.get("key"), c.get("p12"), c.get("p12_password_file"))

    def _pem_pair(self, tmp):
        if self.cert and self.key:
            return self.cert, self.key
        out = os.path.join(tmp, "id.pem")
        args = [OPENSSL, "pkcs12", "-in", self.p12, "-nodes", "-out", out]
        args += ["-passin", f"file:{self.pwfile}"] if self.pwfile else ["-passin", "pass:"]
        try:
            _run(args)
        except SignError:
            _run(args + ["-legacy"])   # p12 esportati con RC2/3DES su OpenSSL 3
        os.chmod(out, 0o600)
        return out, out

    def sign(self, data):
        tmp = tempfile.mkdtemp(prefix="wsb-sign-")
        os.chmod(tmp, 0o700)
        try:
            cert, key = self._pem_pair(tmp)
            src = os.path.join(tmp, "manifest.json")
            with open(src, "wb") as f:
                f.write(data)
            sig = os.path.join(tmp, "signature")
            _run([OPENSSL, "smime", "-sign", "-binary", "-in", src, "-signer", cert, "-inkey", key,
                  "-certfile", self.wwdr, "-outform", "DER", "-out", sig])
            with open(sig, "rb") as f:
                return f.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _images(files):
    names = set()
    for p in files:
        base = os.path.basename(p)
        if base.endswith(".png"):
            names.add(base[:-4].split("@")[0])
    return names


def build(order, files, signer):
    """order: dict di order.json; files: {percorso relativo: bytes} (immagini, *.lproj/order.strings).

    Ritorna i byte del .order. Solleva ValueError se order.json non passa il controllo o il pacchetto è troppo grande."""
    errs = V.validate(order, _images(files))
    if errs:
        raise ValueError("order.json non valido: " + "; ".join(errs))
    content = dict(files)
    content["order.json"] = json.dumps(order, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    for k in list(content):
        if os.path.basename(k).startswith(".") or k in ("manifest.json", "signature"):
            content.pop(k)   # niente .DS_Store e simili nel manifest
    manifest = {k: hashlib.sha256(v).hexdigest() for k, v in sorted(content.items())}
    content["manifest.json"] = json.dumps(manifest, indent=1, sort_keys=True).encode()
    content["signature"] = signer.sign(content["manifest.json"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k in sorted(content):
            zi = zipfile.ZipInfo(k, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, content[k])
    data = buf.getvalue()
    if len(data) >= MAX_SIZE:
        raise ValueError(f"pacchetto di {len(data)} byte: Apple chiede meno di 5 MB")
    return data


def verify(pkg, ca_pem):
    """Controllo locale (prove automatiche): hash del manifest e firma PKCS #7 verificata con la CA indicata."""
    z = zipfile.ZipFile(io.BytesIO(pkg))
    names = set(z.namelist())
    manifest = json.loads(z.read("manifest.json"))
    for k, h in manifest.items():
        if hashlib.sha256(z.read(k)).hexdigest() != h:
            raise SignError(f"hash errato per {k}")
    extra = names - set(manifest) - {"manifest.json", "signature"}
    if extra:
        raise SignError(f"file fuori dal manifest: {sorted(extra)}")
    tmp = tempfile.mkdtemp(prefix="wsb-verify-")
    try:
        m, s = os.path.join(tmp, "m"), os.path.join(tmp, "s")
        for path, name in ((m, "manifest.json"), (s, "signature")):
            with open(path, "wb") as f:
                f.write(z.read(name))
        _run([OPENSSL, "smime", "-verify", "-binary", "-inform", "DER", "-in", s, "-content", m, "-CAfile", ca_pem,
              "-purpose", "any", "-out", os.devnull])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return json.loads(z.read("order.json"))
