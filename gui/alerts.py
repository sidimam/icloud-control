"""Avvisi e stato di salute (3.50.0): la campanella accanto a «Esci».

Un avviso è un dict {"id", "level" ("warn" giallo | "error" rosso), "person" (etichetta o None = di sistema), "title", "text",
"items" (righe di dettaglio facoltative, per esempio i file troppo grandi), "href"}. Lo raccoglie app.collect_alerts() da quello
che iCloud Control già legge (pim-status.json di iclouddr, docker inspect, sessione Apple, segreto Microsoft); qui stanno solo
la presa visione e il colore, senza Flask, così si provano da sole.

Presa visione: /app/state/alerts-ack.json {id: {"fp", "by", "at"}}. Vale finché l'avviso resta uguale (stessa impronta «fp»):
se cambia (un file in più, un errore diverso, da giallo a rosso) torna aperto. Gli avvisi che spariscono da soli perdono la
loro presa visione, così se il problema ritorna si rivede."""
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


def split(alerts, acks):
    """(aperti, presi visione): un avviso è preso visione solo se l'impronta salvata è quella di adesso."""
    open_, seen = [], []
    for a in alerts:
        a = {**a, "fp": fingerprint(a)}
        k = acks.get(a["id"])
        if k and k.get("fp") == a["fp"]:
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
                d[i] = {"fp": fingerprint(cur[i]), "by": by, "at": now}; n += 1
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
