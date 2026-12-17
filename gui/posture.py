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
    hdr_ok = bool(hd.get("frame")) and bool(hd.get("nosniff")) and hd.get("csp", True)
    out.append(_c(A, "header", "Header di sicurezza (anti-incorniciamento, nosniff, CSP)", OK if hdr_ok else WARN, 1,
                  ("Presenti in ogni risposta; le pagine eseguono solo gli script di iCloud Control (CSP con nonce)." if hd.get("csp") else "Presenti in ogni risposta.") if hdr_ok else
                  ("Le pagine non hanno una Content Security Policy che blocchi gli script iniettati." if hd.get("frame") and hd.get("nosniff") else
                   "Le pagine non dicono al browser di non incorniciarle né di non indovinare il tipo dei file."),
                  "" if hdr_ok else "Aggiorna iCloud Control (3.53.0: CSP con nonce)."))
    out.append(_c(A, "csrf", "Protezione dalle pagine esterne (CSRF)", OK if f.get("csrf") else WARN, 2,
                  "Ogni modifica deve arrivare da una pagina di iCloud Control (controllo dell'origine), oltre a SameSite=Lax." if f.get("csrf") else
                  "Una pagina esterna aperta da un browser già entrato potrebbe inviare un modulo; SameSite=Lax ne blocca la maggior parte.",
                  "" if f.get("csrf") else "Punto dell'audit ancora da fare (CSRF e header): si propone a parte."))
    out.append(_c(A, "server", "Server web di produzione", WARN if f.get("dev_server") else OK, 1,
                  "Gira con il server di sviluppo di Flask, adatto a pochi utenti ma senza limiti di risorse." if f.get("dev_server") else "Server di produzione (gunicorn, un processo con più thread).",
                  "Aggiorna iCloud Control (3.53.0: gunicorn)." if f.get("dev_server") else ""))
    root, sock = f.get("root"), f.get("docker_sock")
    # 3.52.0: punto 5 dell'audit (alta, aperto nella verifica del 7/12) → rischio, con i mount in scrittura e il limite di memoria.
    # 3.54.0 (passi 2 e 3 del piano «root, socket, mount»): ok solo con Docker attraverso il proxy che filtra (niente socket,
    # creazione di container rifiutata), appdata non montata intera, limite di memoria e no-new-privileges.
    sf = f.get("self") or {}
    rw = sf.get("rw_mounts") or []
    proxy, filtered = f.get("docker_proxy"), f.get("docker_filtered")
    gaps = []
    if sf.get("known"):
        if sf.get("wide_mounts"): gaps.append("cartelle troppo larghe montate (" + ", ".join(sf["wide_mounts"]) + ": vede i dati degli altri container)")
        if not sf.get("mem_limit"): gaps.append("nessun limite di memoria")
        if not sf.get("no_new_priv"): gaps.append("manca no-new-privileges")
        if not sf.get("cap_drop_all"): gaps.append("capability di root non ridotte")
    rw_txt = " Cartelle in scrittura: " + ", ".join(rw) + "." if rw else ""
    if sock:   # anche senza root: chi scrive sul socket crea un container con / dell'host
        st, det = RISK, "Gira come root con il socket Docker in scrittura: chi prendesse il controllo della GUI avrebbe il NAS." + rw_txt + \
            (" Inoltre: " + "; ".join(gaps) + "." if gaps else "")
        fix = "Passo 3 del piano: Docker attraverso icloud-control-socket-proxy (DOCKER_HOST) e niente socket nel template."
    elif proxy and not filtered:
        st, det = RISK, "Docker passa da DOCKER_HOST, ma quel Docker accetta anche chiamate fuori dall'elenco (prova: elenco delle immagini)."
        fix = "Controlla le regole -allow* di icloud-control-socket-proxy: devono lasciar passare solo exec, log, inspect e riavvio."
    elif gaps:
        st, det = WARN, ("Docker solo attraverso il proxy che filtra. " if proxy else "Senza socket Docker. ") + "Resta da sistemare: " + "; ".join(gaps) + "." + rw_txt
        fix = "Passo 2 del piano: nel template di iCloud Control solo le cartelle appdata/iclouddr-*, --memory, --security-opt no-new-privileges, --cap-drop ALL."
    else:
        st, fix = OK, ""
        det = ("Docker solo attraverso icloud-control-socket-proxy: exec, log e riavvio dei container iclouddr, nessuna creazione di container. "
               if proxy else "Senza socket Docker. ") + "Appdata limitata alle cartelle iclouddr, limite di memoria, no-new-privileges, capability ridotte." + rw_txt
    out.append(_c(A, "privilegi", "Privilegi del container", st, 2, det, fix))
    # 3.52.0: punto 4 dell'audit. I permessi di un profilo «Utente» seguono l'etichetta (nome) della sua persona: se potesse
    # cambiarla in quella di un altro ne vedrebbe posta, file e foto. Ora l'etichetta la cambia solo un amministratore e due
    # persone non possono averla uguale.
    dup = f.get("dup_labels") or []
    users = sorted(n for n, p in ps.items() if p.get("role") != "admin")
    lab_ok = f.get("label_admin_only") and not dup
    out.append(_c(A, "etichetta", "Ogni profilo vede solo la propria persona", OK if lab_ok else (RISK if users else WARN), 3,
                  ("Solo un amministratore cambia il nome di una persona e due persone non possono averlo uguale: un profilo «Utente» resta sulla propria." if lab_ok else
                   ("Persone con lo stesso nome (i loro dati si mescolano): " + ", ".join(dup)) if dup else
                   "Un profilo «Utente» può rinominare la propria persona come un'altra e vederne posta, file e foto."),
                  "" if lab_ok else ("Dai nomi diversi alle persone in «Profilo e amministrazione»." if dup else "Aggiorna iCloud Control (punto 4 dell'audit, 3.52.0).")))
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
                  "Rimuovi le porte dal template del container." if exposed else ""))
    # 3.54.2: conta solo chi è INDIETRO rispetto alla versione attesa; un container già su una versione più nuova va bene
    # (con iclouddr 0.4.5 e l'attesa ancora a 0.4.4 il livello scendeva a 97 per un aggiornamento).
    old = sorted(f"{c['name']} ({c.get('image') or '?'})" for c in cts if expected and _ver(c.get("image")) < _ver(expected))
    out.append(_c(A, "versione", "Immagine aggiornata", WARN if old else OK, 2,
                  ("Più vecchi di " + expected + ": " + ", ".join(old)) if old else f"Tutti su {expected or 'la stessa immagine'} o successiva.",
                  "Aggiorna il tag nei template e ricrea i container." if old else ""))
    # 3.52.0: punto 7 dell'audit, corretto in iclouddr 0.4.4 (nomi con «%2F» o «..%2F» che uscivano dalla cartella)
    vecchi = sorted(f"{c['name']} ({c.get('image') or '?'})" for c in cts if _ver(c.get("image")) < (0, 4, 4))
    out.append(_c(A, "nomi", "Nomi di file che restano nella cartella", RISK if vecchi else OK, 2,
                  ("Senza la correzione dei nomi («..%2F» può scrivere fuori dalla cartella della persona): " + ", ".join(vecchi)) if vecchi else
                  "Un nome di file o cartella con «/» o «..» (anche codificato, %2F) non esce dalla cartella della persona (iclouddr ≥ 0.4.4).",
                  "Aggiorna i container a iclouddr 0.4.4 o successiva." if vecchi else ""))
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
                  "Collega questi account con OAuth e rimuovi la password per app dal fornitore." if apw else ""))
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


def _ver(image):
    """Versione dal tag dell'immagine («ghcr.io/sidimam/iclouddr:0.4.4» → (0, 4, 4)); (0,) se non c'è."""
    try:
        return tuple(int(x) for x in (image or "").rsplit(":", 1)[1].split("."))
    except (IndexError, ValueError):
        return (0,)


def riassunto(cs):
    """Punteggio, livello e conteggi di un elenco di controlli (tutti, o quelli di un'area)."""
    w = sum(c["peso"] for c in cs)
    s = round(100 * sum(c["peso"] * VAL[c["stato"]] for c in cs) / w) if w else 100
    livello = "alto" if s >= 90 else ("medio" if s >= 65 else "basso")
    if any(c["stato"] == RISK and c["peso"] >= 3 for c in cs):
        livello = "basso"        # un rischio grave non si compensa con tanti controlli a posto
    elif livello == "alto" and any(c["stato"] == RISK for c in cs):
        livello = "medio"
    return {"punteggio": s, "livello": livello, "conteggi": {k: sum(1 for c in cs if c["stato"] == k) for k in (OK, WARN, RISK)}}


def valuta(f, expected_image="", now=None):
    """Torna {"punteggio": 0–100, "livello": "alto|medio|basso", "controlli": [...], "aree": {area: punteggio}}."""
    now = now or time.time()
    cs = _icloud_control(f) + _iclouddr(f, expected_image) + _app(f, now)
    r = riassunto(cs)
    return {"punteggio": r["punteggio"], "livello": r["livello"], "controlli": cs, "quando": now,
            "aree": {a: riassunto([c for c in cs if c["area"] == a])["punteggio"] for a in AREE},
            "conteggi": r["conteggi"]}
