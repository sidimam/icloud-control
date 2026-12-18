"""Avvisi e stato di salute (3.50.0): la campanella accanto a «Esci».

Un avviso è un dict {"id", "level" ("warn" giallo | "error" rosso), "person" (etichetta o None = di sistema), "title", "text",
"items" (righe di dettaglio facoltative, per esempio i file troppo grandi), "href"}. Lo raccoglie app.collect_alerts() da quello
che iCloud Control già legge (pim-status.json di iclouddr, docker inspect, sessione Apple, segreto Microsoft); qui stanno solo
la presa visione e il colore, senza Flask, così si provano da sole.

Presa visione: /app/state/alerts-ack.json {id: {"fp", "by", "at", "lvl", "keys"}}. Vale finché l'avviso resta uguale (stessa
impronta «fp»): se cambia (un errore diverso, da giallo a rosso) torna aperto. Gli avvisi con righe (i file troppo grandi) dalla
3.65.3 tornano aperti solo se compare una riga nuova o se diventano più gravi: i dettagli di un file che cambiano da un giro
all'altro, un file che sparisce o lo stesso avviso arrivato per un attimo senza righe non lo riaprono più. Gli avvisi che
spariscono da soli perdono la loro presa visione, così se il problema ritorna si rivede."""
import hashlib, json, os, threading, time

_LOCK = threading.Lock()
LEVELS = {"error": 2, "warn": 1}


def fingerprint(a):
    """Impronta di ciò che conta in un avviso: livello, titolo, testo e chiavi delle righe (non le date di controllo)."""
    rows = [json.dumps({k: v for k, v in r.items() if k != "link"}, sort_keys=True, ensure_ascii=False) for r in a.get("items") or []]
    raw = json.dumps([a.get("level"), a.get("title"), a.get("text"), sorted(rows)], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def load(path):
    try:
        d = json.load(open(path))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)


def item_key(r):
    """Chi è una riga, senza i dettagli che cambiano (date, dimensione, parametri del link): link senza parametri, nome e file."""
    link = (r.get("link") or "").split("?", 1)[0]
    return f'{link}|{r.get("nome") or ""}|{r.get("file") or ""}|{"" if link else r.get("percorso") or ""}'


def _keys(a):
    return sorted({item_key(r) for r in a.get("items") or []})


def _covered(a, k):
    """3.65.3: un avviso con righe resta preso visione se non ha righe nuove e non è diventato più grave."""
    if "keys" not in k or not (a.get("items") or k["keys"]):
        return False
    if LEVELS.get(a.get("level"), 0) > LEVELS.get(k.get("lvl"), 0):
        return False
    return set(_keys(a)) <= set(k["keys"])


def split(alerts, acks):
    """(aperti, presi visione): un avviso è preso visione se l'impronta salvata è quella di adesso o, per gli avvisi con
    righe, se non ci sono righe nuove (vedi _covered)."""
    open_, seen = [], []
    for a in alerts:
        a = {**a, "fp": fingerprint(a)}
        k = acks.get(a["id"])
        if k and (k.get("fp") == a["fp"] or _covered(a, k)):
            seen.append({**a, "ack_by": k.get("by", ""), "ack_at": k.get("at", 0)})
        else:
            open_.append(a)
    key = lambda a: (-LEVELS.get(a["level"], 0), a.get("person") or "", json.dumps(a["title"], sort_keys=True, ensure_ascii=False))
    return sorted(open_, key=key), sorted(seen, key=key)


def level(open_alerts):
    """Colore della campanella: «error» (rosso) se c'è un avviso rosso aperto, «warn» (giallo) se solo gialli, «ok» (verde)."""
    best = max((LEVELS.get(a["level"], 0) for a in open_alerts), default=0)
    return {2: "error", 1: "warn"}.get(best, "ok")


def ack(path, alerts, ids, by, now=None):
    """Presa visione degli avvisi ids (fra quelli di adesso, con la loro impronta). Torna quanti."""
    now = now or time.time()
    cur = {a["id"]: a for a in alerts}
    with _LOCK:
        d = load(path); n = 0
        for i in ids:
            if i in cur:
                a = cur[i]; keys = _keys(a)
                if keys and (d.get(i) or {}).get("keys"):   # ancora preso visione: si tengono anche le righe di prima
                    keys = sorted(set(keys) | set(d[i]["keys"]))
                d[i] = {"fp": fingerprint(a), "by": by, "at": now, "lvl": a.get("level"), "keys": keys}; n += 1
        _save(path, d)
    return n


def unack(path, ids):
    with _LOCK:
        d = load(path); n = sum(1 for i in ids if d.pop(i, None) is not None)
        _save(path, d)
    return n


GONE_AFTER = 86400


def prune(path, alerts, now=None):
    """Toglie le prese visione di avvisi assenti da più di un giorno (il problema si è risolto). Un giorno di margine perché
    un avviso può mancare per poco senza essersi risolto (container che riparte, file di stato riscritto)."""
    now = now or time.time()
    ids = {a["id"] for a in alerts}
    with _LOCK:
        d = load(path); keep = {}
        for k, v in d.items():
            if k in ids:
                v = {x: y for x, y in v.items() if x != "gone"}
            else:
                v = {**v, "gone": v.get("gone") or now}
                if now - v["gone"] > GONE_AFTER:
                    continue
            keep[k] = v
        if keep != d:
            _save(path, keep)
    return keep
