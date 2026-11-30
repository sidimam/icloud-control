"""Diagnostica del certificato Order Type ID senza mai mostrare la chiave privata.

Controlla: UID del soggetto = Order Type ID, OU = Team ID, scadenza, intermedio WWDR giusto (emittente del certificato),
catena fino a una radice Apple. Restituisce un dizionario leggibile anche dalla dashboard (nessun segreto dentro).
"""
import os, re, subprocess, tempfile, shutil, time
from datetime import datetime, timezone

OPENSSL = os.environ.get("OPENSSL", "openssl")


def _x509(path, *opts, inform="PEM"):
    r = subprocess.run([OPENSSL, "x509", "-in", path, "-inform", inform, "-noout", "-nameopt", "RFC2253", *opts],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("certificato illeggibile: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    return r.stdout


def _field(dn, key):
    m = re.search(r"(?:^|,)\s*" + re.escape(key) + r"=((?:\\,|[^,])+)", dn)
    return m.group(1).replace("\\,", ",") if m else None


def describe(cert_pem):
    out = _x509(cert_pem, "-subject", "-issuer", "-enddate", "-serial", "-fingerprint", "-sha256")
    subj = re.search(r"subject=\s*(.*)", out).group(1)
    iss = re.search(r"issuer=\s*(.*)", out).group(1)
    end = re.search(r"notAfter=(.*)", out).group(1).strip()
    exp = datetime.strptime(end.replace("  ", " "), "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    return {
        "subject_cn": _field(subj, "CN"), "uid": _field(subj, "UID") or _field(subj, "0.9.2342.19200300.100.1.1"),
        "team": _field(subj, "OU"), "issuer_cn": _field(iss, "CN"), "issuer_ou": _field(iss, "OU"),
        "not_after": exp.isoformat(), "days_left": int((exp.timestamp() - time.time()) // 86400),
        "sha256": re.search(r"Fingerprint=(.*)", out).group(1).strip() if "Fingerprint=" in out else None,
    }


def check(cert_pem, order_type_id, team_id, wwdr_pem=None, root_pem=None):
    """Elenco di problemi (vuoto = ok) + descrizione."""
    d = describe(cert_pem)
    probs = []
    if d["uid"] != order_type_id:
        probs.append(f"il certificato è per «{d['uid']}», non per l'Order Type ID «{order_type_id}»")
    if team_id and d["team"] != team_id:
        probs.append(f"Team ID del certificato {d['team']!r} diverso da {team_id!r}")
    if d["days_left"] < 0:
        probs.append("certificato scaduto")
    elif d["days_left"] < 30:
        probs.append(f"il certificato scade fra {d['days_left']} giorni: rinnovarlo")
    if wwdr_pem:
        w = describe(wwdr_pem)
        if w["subject_cn"] != d["issuer_cn"]:
            probs.append(f"intermedio sbagliato: il certificato è emesso da «{d['issuer_cn']}» ({d['issuer_ou']}), "
                         f"il file WWDR è «{w['subject_cn']}»")
        d["wwdr_days_left"] = w["days_left"]
        if root_pem:
            r = subprocess.run([OPENSSL, "verify", "-CAfile", root_pem, "-untrusted", wwdr_pem, cert_pem],
                               capture_output=True, text=True)
            if r.returncode != 0:
                probs.append("catena non verificata fino alla radice Apple")
    return probs, d


def apple_roots_pem(dest):
    """Radici Apple dal portachiavi di sistema di macOS (solo per la diagnostica sul Mac)."""
    r = subprocess.run(["security", "find-certificate", "-a", "-p", "-c", "Apple Root CA",
                        "/System/Library/Keychains/SystemRootCertificates.keychain"], capture_output=True, text=True)
    if r.returncode == 0 and "BEGIN CERTIFICATE" in r.stdout:
        open(dest, "w").write(r.stdout)
        return dest
    return None
