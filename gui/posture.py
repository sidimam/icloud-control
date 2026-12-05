"""Livello di sicurezza dell'impianto iCloud Control + iclouddr + app iPhone (3.47.0, richiesta di Simone del 5/12/2026:
«nelle impostazioni introduci un indicatore di livello di posture security»).

Qui solo la logica: app.py raccoglie i fatti veri (profili, cookie, intestazioni delle risposte, file di stato, docker inspect
dei container iclouddr, dispositivi collegati) e valuta() li trasforma in controlli con un punteggio. Nessun controllo è
scritto «a mano»: se un fatto cambia (per esempio arrivano gli header di sicurezza o la protezione CSRF) cambia anche il
risultato. Riferimento: audit del 5/12/2026 (RepoCasa docs/sicurezza/sessioni/icloud-control-iclouddr.md).
"""
import time

OK, WARN, RISK = "ok", "attenzione", "rischio"
VAL = {OK: 1.0, WARN: 0.5, RISK: 0.0}
AREE = ("iCloud Control", "iclouddr", "App iPhone")
DEVICE_OLD_DAYS = 60


def _c(area, cid, titolo, stato, peso, dettaglio, rimedio=""):
    return {"area": area, "id": cid, "titolo": titolo, "stato": stato, "peso": peso, "dettaglio": dettaglio, "rimedio": rimedio}


def _icloud_control(f):
    A = "iCloud Control"
    out = []
    ps = f.get("profiles") or {}
    nopw = sorted(n for n, p in ps.items() if not p.get("pw") and not p.get("oidc"))
    out.append(_c(A, "password", "Accesso con password o passkey per ogni profilo",
                  RISK if (nopw or not ps) else OK, 3,
                  ("Profili senza password né Pocket ID: " + ", ".join(nopw)) if nopw else
                  ("Nessun profilo: la GUI è aperta" if not ps else f"{len(ps)} profili, tutti protetti"),
                  "Imposta una password (o collega Pocket ID) per ogni profilo da «Profili»." if nopw or not ps else ""))
    admins = {n: p for n, p in ps.items() if p.get("role") == "admin"}
    weak = sorted(n for n, p in admins.items() if not p.get("totp_on") and not p.get("oidc"))
    out.append(_c(A, "admin2fa", "Secondo fattore per gli amministratori", WARN if weak else OK, 3,
                  ("Amministratori con la sola password: " + ", ".join(weak)) if weak else
                  f"{len(admins)} amministratori, tutti con codice a 6 cifre o passkey",
                  "Attiva il codice a 6 cifre in «Il mio profilo» o collega Pocket ID." if weak else ""))
    out.append(_c(A, "fuori", "Da fuori casa solo con passkey (Pocket ID)", OK if f.get("pocket_id") else WARN, 2,
                  "Da Internet si entra solo con Pocket ID; la password vale solo in casa." if f.get("pocket_id") else
                  "Pocket ID non è configurato: da fuori basta la password.",
                  "" if f.get("pocket_id") else "Configura Pocket ID (variabili OIDC_* del template)."))
    out.append(_c(A, "shell", "Nessun comando passa da una shell (Apple ID, token)", OK if f.get("shell_free") else RISK, 3,
                  "I comandi verso i container sono liste di argomenti: un Apple ID o un nome non possono eseguire comandi."
                  if f.get("shell_free") else "Un comando passa ancora da una shell.",
                  "" if f.get("shell_free") else "Aggiorna iCloud Control (correzione C1 della 3.45.0)."))
    ck = f.get("cookie") or {}
    good = ck.get("httponly") and ck.get("samesite") in ("Lax", "Strict")
    out.append(_c(A, "cookie", "Cookie di sessione protetto", OK if good else WARN, 1,
                  "HttpOnly e SameSite=" + str(ck.get("samesite")) if good else "Manca HttpOnly o SameSite."))
    hd = f.get("headers") or {}
    hdr_ok = bool(hd.get("frame")) and bool(hd.get("nosniff"))
    out.append(_c(A, "header", "Header di sicurezza (anti-incorniciamento, nosniff)", OK if hdr_ok else WARN, 1,
                  "Presenti in ogni risposta." if hdr_ok else "Le pagine non dicono al browser di non incorniciarle né di non indovinare il tipo dei file.",
                  "" if hdr_ok else "Punto dell'audit ancora da fare (CSRF e header): si propone a parte."))
    out.append(_c(A, "csrf", "Protezione dalle pagine esterne (CSRF)", OK if f.get("csrf") else WARN, 2,
                  "Ogni modifica deve arrivare da una pagina di iCloud Control (controllo dell'origine), oltre a SameSite=Lax." if f.get("csrf") else
                  "Una pagina esterna aperta da un browser già entrato potrebbe inviare un modulo; SameSite=Lax ne blocca la maggior parte.",
                  "" if f.get("csrf") else "Punto dell'audit ancora da fare (CSRF e header): si propone a parte."))
    out.append(_c(A, "server", "Server web di produzione", WARN if f.get("dev_server") else OK, 1,
                  "Gira con il server di sviluppo di Flask, adatto a pochi utenti ma senza limiti di risorse." if f.get("dev_server") else "Server di produzione.",
                  "Punto A3 dell'audit (gunicorn): si propone a parte." if f.get("dev_server") else ""))
    root, sock = f.get("root"), f.get("docker_sock")
    out.append(_c(A, "privilegi", "Privilegi del container", WARN if (root and sock) else OK, 2,
                  "Gira come root con il socket Docker: chi prendesse il controllo della GUI avrebbe il NAS. Serve per gestire i container iclouddr."
                  if (root and sock) else "Senza root o senza socket Docker.",
                  "Punto dell'audit «montaggi e root» (proxy del socket con solo i comandi usati): si propone a parte." if (root and sock) else ""))
    oa = f.get("oauth") or {}
    if oa.get("configured"):
        mode_ok = oa.get("file_mode") in (None, 0o600)
        days = oa.get("ms_days")
        st = OK if mode_ok and (days is None or days > 30) else (RISK if (days is not None and days < 0) or not mode_ok else WARN)
        det = "ID e segreti in un file leggibile solo da root (600)." if mode_ok else f"Permessi del file dei segreti: {oct(oa.get('file_mode') or 0)}"
        if days is not None:
            det += f" Segreto Microsoft: {'scaduto' if days < 0 else f'scade fra {days} giorni'}."
        out.append(_c(A, "oauth", "Segreti delle app OAuth", st, 2, det,
                      "Rinnova il segreto in Microsoft Entra e scrivilo in «Account collegati con OAuth»." if days is not None and days <= 30 else ""))
    return out


def _iclouddr(f, expected):
    A = "iclouddr"
    out = []
    cts = f.get("iclouddr") or []
    if not cts:
        return [_c(A, "nessuno", "Container iclouddr", WARN, 1, "Nessun container iclouddr trovato.")]
    exposed = sorted(c["name"] for c in cts if c.get("ports"))
    out.append(_c(A, "porte", "Non esposti in rete", RISK if exposed else OK, 3,
                  ("Porte pubblicate: " + ", ".join(exposed)) if exposed else
                  f"{len(cts)} container senza porte pubblicate: i dati si raggiungono solo da Unraid; iCloud Control mostra lo stato, non i dati.",
                  "Togli le porte dal template del container." if exposed else ""))
    old = sorted(f"{c['name']} ({c.get('image') or '?'})" for c in cts if expected and c.get("image") != expected)
    out.append(_c(A, "versione", "Immagine aggiornata", WARN if old else OK, 2,
                  ("Non sono su " + expected + ": " + ", ".join(old)) if old else f"Tutti su {expected or 'la stessa immagine'}.",
                  "Aggiorna il tag nei template e ricrea i container." if old else ""))
    bad = sorted(c["name"] for c in cts if c.get("accounts_mode") not in (None, 0o600))
    out.append(_c(A, "segreti", "Password e token degli account protetti", RISK if bad else OK, 3,
                  ("pim-accounts.json leggibile da altri in: " + ", ".join(bad)) if bad else
                  "pim-accounts.json (password per app e token OAuth) leggibile solo dal container (600).",
                  "chmod 600 su pim-accounts.json." if bad else ""))
    down = sorted(c["name"] for c in cts if not c.get("running"))
    if down:
        out.append(_c(A, "spenti", "Container accesi", WARN, 1, "Spenti: " + ", ".join(down)))
    apw = f.get("app_passwords") or []
    out.append(_c(A, "oauth", "Gmail e Outlook senza password per app", WARN if apw else OK, 1,
                  ("Con password per app (accesso completo alla casella): " + ", ".join(apw)) if apw else
                  "Gli account Gmail e Outlook usano OAuth in sola lettura, o non ce ne sono.",
                  "Collega questi account con OAuth e togli la password per app dal fornitore." if apw else ""))
    return out


def _app(f, now):
    A = "App iPhone"
    out = []
    devs = f.get("devices") or []
    old = sorted(d.get("name") or d.get("id", "?") for d in devs
                 if now - (d.get("last_seen") or d.get("created") or 0) > DEVICE_OLD_DAYS * 86400)
    out.append(_c(A, "dispositivi", "Dispositivi collegati in uso", WARN if old else OK, 2,
                  (f"Non si collegano da più di {DEVICE_OLD_DAYS} giorni: " + ", ".join(old)) if old else
                  (f"{len(devs)} dispositivi, tutti visti di recente." if devs else "Nessun iPhone collegato."),
                  "Revoca i dispositivi che non usi più (Il mio profilo › App iPhone)." if old else ""))
    out.append(_c(A, "collega", "Collegamento di un iPhone confermato", OK if f.get("enroll_confirm") else WARN, 2,
                  "Il link o il QR di collegamento chiede conferma sull'iPhone e mostra il server (app dalla build 13)." if f.get("enroll_confirm") else
                  "Il codice dura 15 minuti e vale una volta, ma l'app si collega appena apre il link, senza chiedere conferma.",
                  "" if f.get("enroll_confirm") else "Punto dell'audit sull'app iOS: in revisione con l'app."))
    if f.get("apns_mode") is not None:
        ok = f["apns_mode"] == 0o600
        out.append(_c(A, "apns", "Chiave delle notifiche push protetta", OK if ok else RISK, 1,
                      "AuthKey.p8 leggibile solo da root (600)." if ok else f"Permessi di AuthKey.p8: {oct(f['apns_mode'])}",
                      "" if ok else "chmod 600 sulla chiave APNs."))
    return out


def valuta(f, expected_image="", now=None):
    """Torna {"punteggio": 0–100, "livello": "alto|medio|basso", "controlli": [...], "aree": {area: punteggio}}."""
    now = now or time.time()
    cs = _icloud_control(f) + _iclouddr(f, expected_image) + _app(f, now)
    def score(items):
        w = sum(c["peso"] for c in items)
        return round(100 * sum(c["peso"] * VAL[c["stato"]] for c in items) / w) if w else 100
    s = score(cs)
    livello = "alto" if s >= 90 else ("medio" if s >= 65 else "basso")
    if any(c["stato"] == RISK and c["peso"] >= 3 for c in cs):
        livello = "basso"        # un rischio grave non si compensa con tanti controlli a posto
    elif livello == "alto" and any(c["stato"] == RISK for c in cs):
        livello = "medio"
    return {"punteggio": s, "livello": livello, "controlli": cs, "quando": now,
            "aree": {a: score([c for c in cs if c["area"] == a]) for a in AREE},
            "conteggi": {k: sum(1 for c in cs if c["stato"] == k) for k in (OK, WARN, RISK)}}
