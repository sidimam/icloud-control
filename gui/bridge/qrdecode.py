"""Lettura del QR di ritiro dalle immagini allegate alle email (Poste: qrcode.bmp con un codice univoco; InPost:
qrcode.png con «P|<cellulare>|<PIN>»), per mettere in Wallet lo STESSO QR che il punto di ritiro scansiona.

Usa `zbarimg` (pacchetto zbar) solo se è installato: senza, decode() ritorna "" e Wallet mostra il PIN nelle note, mentre
iCloud Control mostra l'immagine originale. Il file temporaneo sta in una cartella 700 cancellata subito.
"""
import os, shutil, subprocess, tempfile

EXT = {"image/png": ".png", "image/bmp": ".bmp", "image/x-ms-bmp": ".bmp", "image/jpeg": ".jpg", "image/gif": ".gif"}


def available():
    return bool(shutil.which("zbarimg"))


def decode(data, ctype="image/png"):
    if not data or not available() or len(data) > 2 * 1024 * 1024:
        return ""
    d = tempfile.mkdtemp(prefix="wsb-qr-")
    os.chmod(d, 0o700)
    try:
        p = os.path.join(d, "qr" + EXT.get(ctype, ".png"))
        with open(p, "wb") as f:
            f.write(data)
        r = subprocess.run(["zbarimg", "--raw", "-q", "-Sdisable", "-Sqrcode.enable", p], capture_output=True, timeout=20)
        out = r.stdout.decode("iso-8859-1", "replace").strip().splitlines()
        return out[0][:400] if r.returncode == 0 and out else ""
    except (OSError, subprocess.SubprocessError):
        return ""
    finally:
        shutil.rmtree(d, ignore_errors=True)
