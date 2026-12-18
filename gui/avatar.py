"""Immagine del profilo (3.66.0). Simone, 18/12/2026: «Fai in modo che su ciascun profilo posso caricare la mia immagine profilo».

Ognuno la carica dal proprio profilo, l'amministratore anche per gli altri. Si accettano le foto del telefono (HEIC, JPEG, PNG,
WebP, fino a 25 MB): libvips (vipsthumbnail, già nell'immagine per le miniature) la ritaglia quadrata sul soggetto, 256×256,
e la riscrive in JPEG senza metadati (niente posizione GPS né dati della fotocamera). Si salva solo il JPEG riscritto, mai il
file caricato: /app/state/avatars/<profilo>.jpg. Senza Flask, così si prova da solo."""
import os, re, subprocess, tempfile

APP_DIR = os.environ.get("APP_DIR", "/app")
DIR = os.path.join(APP_DIR, "state", "avatars")
MAX_BYTES = 25 * 1024 * 1024
SIZE = 256
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
# primi byte dei formati accettati: JPEG, PNG, WebP (RIFF…WEBP), HEIC/HEIF/AVIF (…ftyp)
_MAGIC = (lambda b: b[:3] == b"\xff\xd8\xff", lambda b: b[:8] == b"\x89PNG\r\n\x1a\n",
          lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP", lambda b: b[4:8] == b"ftyp")


class Error(ValueError):
    pass


def _ok_name(name):
    return bool(name and NAME.fullmatch(name))


def path(name):
    return os.path.join(DIR, f"{name}.jpg") if _ok_name(name) else ""


def version(name):
    """Data dell'ultima modifica (per l'indirizzo dell'immagine, così il browser la ricarica quando cambia), 0 se non c'è."""
    p = path(name)
    try:
        return int(os.path.getmtime(p)) if p else 0
    except OSError:
        return 0


def save(name, data):
    """Salva l'immagine del profilo da `data` (byte del file caricato). Errore con un messaggio da mostrare se non va."""
    if not _ok_name(name):
        raise Error("Profilo non valido")
    if not data:
        raise Error("Scegli un'immagine")
    if len(data) > MAX_BYTES:
        raise Error("L'immagine è troppo grande (al massimo 25 MB)")
    if not any(m(data[:16]) for m in _MAGIC):
        raise Error("Formato non riconosciuto: usa una foto JPEG, HEIC, PNG o WebP")
    os.makedirs(DIR, exist_ok=True)
    out = path(name)
    with tempfile.TemporaryDirectory(dir=DIR) as td:
        src = os.path.join(td, "in"); tmp = os.path.join(td, "out.jpg")
        with open(src, "wb") as f:
            f.write(data)
        try:
            r = subprocess.run(["vipsthumbnail", src, "--size", f"{SIZE}x{SIZE}", "--smartcrop", "attention", "--rotate",
                                "-o", tmp + "[Q=85,strip]"], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            raise Error("Non riesco a leggere l'immagine")
        if r.returncode != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
            raise Error("Non riesco a leggere l'immagine")
        os.replace(tmp, out)
    return out


def remove(name):
    p = path(name)
    try:
        if p:
            os.remove(p)
            return True
    except FileNotFoundError:
        pass
    return False


def listing():
    """Profili che hanno un'immagine."""
    try:
        return sorted(f[:-4] for f in os.listdir(DIR) if f.endswith(".jpg"))
    except OSError:
        return []
