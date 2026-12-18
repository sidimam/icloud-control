"""Confronto cloud ↔ Unraid, «Allinea a iCloud», cestino con retention e ripristino (3.42.0).

Richiesta di Simone (5/12/2026): per ogni persona e ambito (file, foto, posta, note, promemoria, calendari, contatti)
vedere cosa c'è solo nel cloud, solo su Unraid, in entrambi o diverso, fino al singolo elemento; «Allinea a iCloud» sposta
nel cestino ciò che il cloud ha cancellato (per elemento, ambito, persona o tutto), il cestino tiene i dati da 1 giorno a
6 mesi e poi li cancella; il ripristino rimette tutto al suo posto SU UNRAID (mai nel cloud). Allineamento solo a richiesta.

Da dove vengono i dati
- Cloud: gli elenchi che iclouddr ≥ 0.3.0 scrive a fine giro (elenco-icloud-{drive,foto}.json.gz con «complete», i conteggi
  per cartella della posta in /config/inventario/posta-<account>.json) e le cartelle .cancellati-da-icloud dove iclouddr
  mette da parte note, promemoria, eventi e contatti cancellati dal cloud.
- Unraid: l'indice di ricerca (search_index), che conosce già ogni file, foto, messaggio, nota, evento e contatto.

Sicurezza (dati di famiglia)
- Un elenco incompleto, assente, di una versione vecchia o con un calo brusco (< 70 % del precedente) non conta mai: ciò che
  manca resta «da verificare», mai «cancellato».
- File e foto diventano «pronti» per il cestino solo se mancano in 2 elenchi completi di fila (tabella miss).
- Ogni allineamento passa da una prova a secco (piano salvato, valido 30 minuti); l'esecuzione ricontrolla ogni elemento.
- Soglia anti-strage per ambito: oltre max(soglia_n, soglia_pct % dell'ambito) l'esecuzione si ferma e avvisa, salvo
  conferma esplicita («forza»).
- Solo spostamenti nella stessa share (cestino .cestino-icloud accanto ai dati); nessun chown ricorsivo (solo le cartelle
  nuove prendono il proprietario della cartella sopra), nessuna cancellazione
  prima della scadenza della retention.
"""
import gzip, json, math, os, re, shutil, sqlite3, threading, time, uuid
from pathlib import PurePosixPath

# ambito → (etichetta, colore di sistema Apple come nel Raccoglitore (crm/colori.py), icona di icons.svg)
SCOPES = {
    "drive": ("iCloud Drive", "blue", "folder"),
    "foto": ("Foto", "orange", "photo"),
    "posta": ("Posta", "blue", "mail"),
    "note": ("Note", "yellow", "note"),
    "promemoria": ("Promemoria", "blue", "list"),
    "calendario": ("Calendario", "red", "calendar"),
    "contatti": ("Contatti", "gray", "contacts"),
}
PIM_SCOPES = ("note", "promemoria", "calendario", "contatti")
QDIR = ".cancellati-da-icloud"
TRASH_DIR = ".cestino-icloud"
RESTORED_DIR = "Ripristinati"
DEFAULTS = {"retention_days": 30, "soglia_n": 20, "soglia_pct": 2, "avvisi": "giorno"}
# 3.47.0: avvisi delle novità pronte per «Allinea» come riepilogo, non a ogni giro (Simone: «troppi messaggi su telegram per il
# confronto»). Prima partiva un messaggio ogni volta che il numero di pronti saliva rispetto a 10 minuti prima: un elenco
# incompleto lo faceva scendere e risalire, e gli stessi elementi venivano annunciati di nuovo.
AVVISI = {"giorno": 86400, "settimana": 7 * 86400, "mai": None}
AVVISI_ORA = 9           # il riepilogo parte dalle 9 in poi (le ore silenziose di notify valgono comunque)
ANNUNCI_GIORNI = 60      # un elemento già annunciato non si riannuncia per 60 giorni, anche se sparisce e ricompare
PLAN_TTL = 1800
DROP_RATIO = 0.7

_lock = threading.RLock()


def clamp_days(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        v = DEFAULTS["retention_days"]
    return max(1, min(180, v))


def _mkdirs(d):
    """Crea le cartelle mancanti con lo stesso proprietario della prima cartella che esiste già (sulle share: nobody:users).
    Solo le cartelle nuove, una per una: mai chown ricorsivi."""
    d = os.path.abspath(d)
    missing = []
    while d and not os.path.isdir(d):
        missing.append(d); d = os.path.dirname(d)
    if not missing:
        return
    st = os.stat(d)
    for m in reversed(missing):
        try:
            os.mkdir(m)
        except FileExistsError:
            continue
        try:
            os.chown(m, st.st_uid, st.st_gid)
        except OSError:
            pass


class Store:
    """Stato in SQLite (state/allinea.db): elenchi visti, mancanti da più giri, cestino, ripristinati da tenere, registro."""

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with self.c() as c:
            c.executescript("""
            pragma journal_mode=wal;
            create table if not exists inv(person text, scope text, "when" real, complete int, n int, primary key(person, scope, "when"));
            create table if not exists miss(person text, scope text, path text, first real, last real, rounds int,
                primary key(person, scope, path));
            create table if not exists trash(id integer primary key, job text, person text, scope text, sub text, title text,
                orig text, tpath text, size int, moved real, state text default 'in', warned int default 0, extra text);
            create index if not exists trash_state on trash(state, person, scope);
            create table if not exists keep(person text, scope text, path text, "when" real, primary key(person, scope, path));
            create table if not exists jobs(id text primary key, "when" real, who text, kind text, person text, scope text, n int, detail text);
            create table if not exists annunci(person text, scope text, path text, "when" real, primary key(person, scope, path));
            create table if not exists meta(k text primary key, v text);
            """)

    def c(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        return c


# ---- elenchi del cloud ------------------------------------------------------------------------------------------
def load_elenco(path, to_host):
    """elenco-icloud-*.json.gz → dict con percorsi dell'host. «complete» vale solo per la versione 2 (iclouddr ≥ 0.3.0)."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    files = set()
    for x in d.get("files") or []:
        h = to_host(x)
        if h:
            files.add(h)
    meta = {}
    for k, v in (d.get("meta") or {}).items():
        h = to_host(k)
        if h:
            meta[h] = v
    return {"files": files, "meta": meta, "when": d.get("when"), "ignore": d.get("ignore") or [],
            "complete": bool(d.get("complete")) and d.get("version", 1) >= 2, "n_errors": d.get("n_errors"),
            "errors": d.get("errors") or [],
            # iclouddr ≥ 0.3.1: cartelle e file che il giro non ha potuto leggere; ciò che sta sotto resta da verificare
            "unknown": sorted(h for h in (to_host(x) for x in d.get("incomplete_paths") or []) if h)}


def _under(p, root):
    return p == root or p.startswith(root.rstrip("/") + "/")


def _ignored(rel, patterns, cache):
    """Come mandarons (PurePath.match sul percorso relativo): un file è escluso se lui o una sua cartella corrispondono."""
    if not patterns or not rel:
        return False
    parts = rel.split("/")
    for i in range(1, len(parts) + 1):
        sub = "/".join(parts[:i])
        if sub not in cache:
            cache[sub] = any(PurePosixPath(sub).match(p) for p in patterns)
        if cache[sub]:
            return True
    return False


def _flags(path):
    b = os.path.basename(path).rsplit(":2,", 1)
    return b[1] if len(b) == 2 else ""


# ---- confronto ---------------------------------------------------------------------------------------------------
def _new_counts():
    return {"solo_cloud": 0, "solo_nas": 0, "entrambi": 0, "diversi": 0, "pronti": 0}


def _add(a, b):
    for k in ("solo_cloud", "solo_nas", "entrambi", "diversi", "pronti"):
        a[k] += b.get(k, 0)


class Engine:
    """ctx fornisce i dati (vedi app.py, AllineaCtx); qui solo la logica, così le prove girano senza Flask né NAS."""

    def __init__(self, store, ctx):
        self.s, self.ctx = store, ctx

    # -- impostazioni
    def settings(self):
        v = {**DEFAULTS, **(self.ctx.settings() or {})}
        v["retention_days"] = clamp_days(v["retention_days"])
        v["soglia_n"] = max(1, int(v.get("soglia_n") or DEFAULTS["soglia_n"]))
        v["soglia_pct"] = max(0.1, float(v.get("soglia_pct") or DEFAULTS["soglia_pct"]))
        if v.get("avvisi") not in AVVISI:
            v["avvisi"] = DEFAULTS["avvisi"]
        return v

    def _keep(self, person, scope):
        with self.s.c() as c:
            return {r["path"] for r in c.execute("select path from keep where person=? and scope=?", (person, scope))}

    def _miss_rounds(self, person, scope):
        with self.s.c() as c:
            return {r["path"]: r["rounds"] for r in c.execute("select path, rounds from miss where person=? and scope=?", (person, scope))}

    def trustworthy(self, person, scope, el):
        """(affidabile, motivo). Un elenco è affidabile se è completo e non cala di colpo rispetto all'ultimo completo."""
        if not el:
            return False, "manca l'elenco di iCloud (arriva a fine giro di iclouddr)"
        if not el.get("complete"):
            n = el.get("n_errors")
            return False, (f"l'ultimo giro ha avuto {n} errori: l'elenco è incompleto" if n else
                           "elenco senza il segno «completo» (iclouddr precedente alla 0.3.0)")
        n = len(el["files"])
        with self.s.c() as c:
            prev = c.execute('select n from inv where person=? and scope=? and complete=1 and "when"<? order by "when" desc limit 1',
                             (person, scope, el.get("when") or 0)).fetchone()
        if prev and prev["n"] and n < prev["n"] * DROP_RATIO:
            return False, f"l'elenco è sceso di colpo da {prev['n']} a {n} elementi: da verificare"
        return True, ""

    # -- file e foto
    def _files_scope(self, person, scope):
        """Confronto di iCloud Drive (scope drive) o delle foto (scope foto). Torna (riepilogo, sotto, elementi)."""
        src = self.ctx.drive(person) if scope == "drive" else self.ctx.photos(person)
        if not src:
            return None
        el, roots = src.get("elenco"), src["roots"]   # roots: [(radice host, etichetta)]
        ok, why = self.trustworthy(person, scope, el)
        keep = self._keep(person, scope)
        rounds = self._miss_rounds(person, scope)
        cloud = el["files"] if el else set()
        meta = (el.get("meta") or {}) if el else {}
        cloud_files = set(meta) if meta else cloud
        ign = (el.get("ignore") or []) if el else []
        unknown = (el.get("unknown") or []) if el else []
        icache = {}
        # 3.65.0: radici controllate con un prefisso già pronto (prima _under e rstrip per ogni percorso e ogni radice,
        # ~670.000 volte su tutta la famiglia) e radice/sottocartella calcolate una volta per file
        pref = [(r.rstrip("/"), r.rstrip("/") + "/", lab) for r, lab in roots]
        all_pref = tuple(x[1] for x in pref)
        root_set = {x[0] for x in pref}

        def sub_of(p):
            for r, rp, lab in pref:
                if p == r or p.startswith(rp):
                    rel = p[len(r):].lstrip("/")
                    return r, (lab if scope == "foto" else (rel.split("/")[0] if "/" in rel else "(cartella principale)")), rel
            return None, "?", p

        local = {}
        for path, size, _extra in self.ctx.index_rows("file" if scope == "drive" else "photo", person):
            if path.startswith(all_pref) or path in root_set:
                local[path] = size
        items = {"solo_nas": [], "solo_cloud": [], "diversi": []}
        subs = {}
        pkg = {}   # cartella → True se lei o una cartella sopra (fino alla radice) è un FILE dell'elenco (pacchetto)

        def in_package(d, r):
            todo = []
            while d and d.startswith(r + "/"):
                if d in pkg:
                    break
                todo.append(d)
                d = os.path.dirname(d)
            hit = pkg.get(d, False)
            for x in reversed(todo):
                hit = hit or x in cloud_files
                pkg[x] = hit
            return hit

        both = 0
        for p, size in local.items():
            r, sub, rel = sub_of(p)
            sc = subs.setdefault(sub, _new_counts())
            if p in cloud:
                both += 1; sc["entrambi"] += 1
                m = meta.get(p)
                if m and m[0] is not None and size is not None and int(m[0]) != int(size):
                    sc["diversi"] += 1; items["diversi"].append({"path": p, "size": size, "cloud_size": m[0]})
                continue
            # dentro un pacchetto (.pages, .numbers…): sul NAS è una cartella, su iCloud un file solo. Solo i FILE
            # dell'elenco (meta): l'elenco ha anche le cartelle, e una cartella non è un pacchetto.
            if el and r is not None and in_package(os.path.dirname(p), r):
                both += 1; sc["entrambi"] += 1
                continue
            if scope == "drive" and _ignored(rel, ign, icache):
                continue   # cartella esclusa da iclouddr: non è nel confronto
            if p in keep:
                continue   # ripristinato da Simone: si tiene
            unk = bool(unknown) and any(_under(p, u) for u in unknown)
            ready = ok and not unk and rounds.get(p, 0) >= 2
            sc["solo_nas"] += 1
            if ready:
                sc["pronti"] += 1
            it = {"path": p, "size": size, "pronto": ready, "giri": rounds.get(p, 0)}
            if unk:
                it["motivo"] = "cartella che iCloud non ha lasciato leggere: da verificare"
                it["illeggibile"] = True   # track() non conta i giri di questi (fino alla 3.63 lo capiva da «motivo»)
            elif not ready:   # 3.64.0: ogni elemento arancione dice perché non è ancora pronto (Simone, 18/12/2026)
                it["motivo"] = _why_waiting(ok, why, rounds.get(p, 0))
            items["solo_nas"].append(it)
        if el:
            for p in cloud_files:
                if p not in local and (p.startswith(all_pref) or p in root_set) and not _is_dir_like(p, cloud, meta):
                    _r, sub, _rel = sub_of(p)
                    # l'indice non legge i file e le cartelle col punto (.localized, .git…): fuori dal confronto anche qui.
                    # L'elenco 1 (iclouddr ≤ 0.2.17) mette anche le cartelle, che nell'indice non ci sono.
                    if any(s.startswith(".") for s in _rel.split("/")) or os.path.isdir(self.ctx.to_local(p)):
                        continue
                    subs.setdefault(sub, _new_counts())["solo_cloud"] += 1
                    items["solo_cloud"].append({"path": p, "size": (meta.get(p) or [None])[0]})
        tot = _new_counts()
        for v in subs.values():
            _add(tot, v)
        altri, condivise = split_errors((el.get("errors") or []) if el else [])
        info = {"completo": ok, "motivo": why, "quando": el.get("when") if el else None,
                "errori": altri[:10], "condivise": condivise}
        return {**tot, **info}, subs, items

    # -- posta
    def _mail_scope(self, person):
        accs = self.ctx.mail_accounts(person)
        if not accs:
            return None
        tot, subs, items = _new_counts(), {}, {"solo_nas": [], "solo_cloud": [], "diversi": []}
        complete, when, why = True, None, ""
        rows = {}
        acc_pref = [(a["root"].rstrip("/"), a["root"].rstrip("/") + "/", a["account"]) for a in accs]

        def acc_of(path):   # come _account_of, con i prefissi pronti (3.65.0)
            for r, rp, n in acc_pref:
                if path == r or path.startswith(rp):
                    return n
            return None
        for path, size, extra in self.ctx.index_rows("mail", person):
            rows.setdefault(acc_of(path), []).append((path, size, extra))
        for a in accs:
            sv = a.get("server")
            ok = bool(sv and sv.get("completo"))
            if not ok:
                complete = False
                why = why or (f"{a['account']}: manca il conteggio del server (arriva con iclouddr 0.3.0)" if not sv
                              else f"{a['account']}: il server non ha risposto per tutte le cartelle")
            when = max(when or 0, (sv or {}).get("when") or 0) or None
            server = (sv or {}).get("cartelle") or {}
            excl = set((sv or {}).get("esclusi") or [])
            per, titles = {}, {}
            for path, size, extra in rows.get(a["account"], []):
                f = (extra or {}).get("folder") or "INBOX"
                per.setdefault(f, []).append((path, size))
                if (extra or {}).get("title"):
                    titles[path] = (extra["title"], extra.get("from") or "")
            keep = self._keep(person, "posta")
            rounds = self._miss_rounds(person, "posta")
            for f in sorted(set(per) | set(server)):
                key = f"{a['account']} · {f}"
                sc = subs.setdefault(key, _new_counts())
                msgs = [x for x in per.get(f, []) if x[0] not in keep]
                gone = [x for x in msgs if "T" in _flags(x[0])]
                live = len(msgs) - len(gone)
                if f in server:
                    n = server[f]["messaggi"]
                    sc["entrambi"] += min(live, n)
                    if f not in excl:
                        sc["solo_cloud"] += max(0, n - live)
                    lost = gone
                elif ok:
                    lost = msgs   # cartella che il server non ha più (spostata o cancellata): tutto solo sul NAS
                else:
                    sc["entrambi"] += live; lost = gone
                for path, size in lost:
                    # cancellato dal server (flag T di mbsync): pronto subito; cartella sparita dal server: dopo 2 conteggi
                    # completi di fila (una cartella spostata su iCloud riappare con l'altro nome e va riscaricata prima)
                    ready = "T" in _flags(path) or (ok and rounds.get(key, 0) >= 2)
                    sc["solo_nas"] += 1
                    sc["pronti"] += 1 if ready else 0
                    t, fr = titles.get(path, (None, ""))
                    items["solo_nas"].append({"path": path, "size": size, "pronto": ready, "titolo": t, "da": fr,
                                              "cartella": key, "motivo": "cancellato dal server" if "T" in _flags(path) else "cartella non più sul server"})
                if not msgs and f not in server:
                    subs.pop(key, None)
        for v in subs.values():
            _add(tot, v)
        return {**tot, "completo": complete, "motivo": why, "quando": when, "errori": []}, subs, items

    # -- note, promemoria, calendari, contatti: ciò che iclouddr ha messo da parte
    def quarantine(self, person, scope=None):
        """Elementi in .cancellati-da-icloud: [{scope, base (host), lot, file (host), orig (host), titolo, …}]."""
        out = []
        for base, label in self.ctx.pim_bases(person):
            root = os.path.join(self.ctx.to_local(base), QDIR)
            if not os.path.isdir(root):
                continue
            for amb in sorted(os.listdir(root)):
                if amb.startswith(".") or (scope and amb != scope) or amb not in PIM_SCOPES:
                    continue
                for lot in sorted(os.listdir(os.path.join(root, amb))):
                    mf = os.path.join(root, amb, lot, "manifest.json")
                    try:
                        with open(mf, encoding="utf-8") as fh:
                            m = json.load(fh)
                    except (OSError, ValueError):
                        continue
                    for it in m.get("elementi") or []:
                        fl = os.path.join(root, amb, lot, it.get("file", ""))
                        if not os.path.exists(fl):
                            continue
                        out.append({"scope": amb, "base": base, "account": label, "lot": os.path.join(root, amb, lot),
                                    "local": fl, "path": self.ctx.to_host(fl), "orig": base.rstrip("/") + "/" + it.get("orig", ""),
                                    "titolo": it.get("titolo") or os.path.basename(it.get("orig", "")), "quando": m.get("quando"),
                                    "allegati": [os.path.join(root, amb, lot, x) for x in it.get("allegati") or []],
                                    "sub": it.get("lista") or it.get("raccolta") or it.get("cartella") or label, "id": it.get("id")})
        return out

    def _pim_scope(self, person, scope):
        q = [x for x in self.quarantine(person, scope)]
        n_live = self.ctx.index_count({"note": "note", "promemoria": "reminder", "calendario": "event", "contatti": "contact"}[scope], person)
        cloud_only = self.ctx.cloud_only_pim(person, scope)
        if not q and not n_live and not cloud_only:
            return None
        subs = {}
        for x in q:
            sc = subs.setdefault(x["sub"] or "—", _new_counts())
            sc["solo_nas"] += 1; sc["pronti"] += 1
        tot = _new_counts()
        for v in subs.values():
            _add(tot, v)
        tot["entrambi"] = n_live; tot["solo_cloud"] = cloud_only
        st = self.ctx.pim_ok(person, scope)
        items = {"solo_nas": [{"path": x["path"], "titolo": x["titolo"], "pronto": True, "cartella": x["sub"],
                               "motivo": "cancellato da iCloud", "quando": x["quando"]} for x in q], "solo_cloud": [], "diversi": []}
        return {**tot, "completo": st[0], "motivo": st[1], "quando": st[2], "errori": []}, subs, items

    def scope_data(self, person, scope):
        if scope in ("drive", "foto"):
            return self._files_scope(person, scope)
        if scope == "posta":
            return self._mail_scope(person)
        return self._pim_scope(person, scope)

    def compare(self, persons=None):
        """Riepilogo per persona e ambito, con i totali. Senza elenchi degli elementi (vedi items())."""
        out, grand, ready, elems = [], _new_counts(), {}, {}
        for p in persons or self.ctx.persons():
            scopes, tot = [], _new_counts()
            for key, (label, color, icon) in SCOPES.items():
                try:
                    r = self.scope_data(p, key)
                except Exception as e:   # un ambito rotto non nasconde gli altri
                    scopes.append({"key": key, "label": label, "color": color, "icon": icon, **_new_counts(), "completo": False,
                                   "motivo": f"errore: {type(e).__name__}: {str(e)[:120]}", "sotto": [], "condivise": []})
                    continue
                if not r:
                    continue
                summ, subs, _items = r
                _add(tot, summ)
                ready[(p, key)] = {x["path"] for x in _items.get("solo_nas", []) if x.get("pronto")}
                elems[(p, key)] = _items
                scopes.append({"key": key, "label": label, "color": color, "icon": icon, "condivise": [], **summ,
                               "sotto": [{"key": k, **v} for k, v in sorted(subs.items(), key=lambda kv: (-kv[1]["solo_nas"], kv[0].lower()))]})
            _add(grand, tot)
            out.append({"persona": p, "ambiti": scopes, "totale": tot})
        # "_pronti": quali elementi sono pronti, per il riepilogo degli avvisi (digest); non esce mai dalle API
        # "_elementi": gli elenchi per persona e ambito, per items_all() (3.64.0); non esce mai dalle API così com'è
        return {"persone": out, "totale": grand, "quando": time.time(), "_pronti": ready, "_elementi": elems}

    # -- riepilogo delle novità (3.47.0)
    def _meta(self, k, v=None):
        with self.s.c() as c:
            if v is not None:
                c.execute("insert or replace into meta values(?,?)", (k, str(v)))
                return v
            r = c.execute("select v from meta where k=?", (k,)).fetchone()
            return r["v"] if r else None

    def digest(self, v, now=None):
        """Testo del riepilogo delle novità pronte per «Allinea a iCloud», o None se non è il momento o non c'è niente di nuovo.
        Al più uno al giorno (o alla settimana, o mai: impostazione «avvisi»), dalle AVVISI_ORA in poi, e solo con elementi
        mai annunciati negli ultimi ANNUNCI_GIORNI giorni. Alla prima chiamata segna come già annunciati i pronti di adesso
        senza mandare niente (gli avvisi di prima li avevano già detti)."""
        now = now or time.time()
        ready = v.get("_pronti") or {}
        every = AVVISI.get(self.settings()["avvisi"])
        last = self._meta("avvisi_ultimo")
        with self.s.c() as c:
            c.execute('delete from annunci where "when" < ?', (now - ANNUNCI_GIORNI * 86400,))
            seen = {(r["person"], r["scope"], r["path"]) for r in c.execute("select person, scope, path from annunci")}
        new = {k: sorted(x for x in paths if (k[0], k[1], x) not in seen) for k, paths in ready.items()}
        new = {k: xs for k, xs in new.items() if xs}
        def mark():
            with self.s.c() as c:
                c.executemany("insert or replace into annunci values(?,?,?,?)",
                              [(p, sc, x, now) for (p, sc), xs in new.items() for x in xs])
        if last is None:
            mark(); self._meta("avvisi_ultimo", now)
            return None
        # un'ora di tolleranza: il riepilogo quotidiano non slitta in avanti di 10 minuti ogni giorno
        if not every or not new or now - float(last) < every - 3600 or time.localtime(now).tm_hour < AVVISI_ORA:
            return None
        mark(); self._meta("avvisi_ultimo", now)
        tot = sum(len(xs) for xs in ready.values())
        lines = [f"• {p} · {SCOPES.get(sc, (sc,))[0]}: {len(xs)} nuovi" for (p, sc), xs in sorted(new.items())]
        quando = "domani" if every == 86400 else "fra una settimana"
        return ("☁️ Confronto con iCloud: novità pronte per «Allinea a iCloud»\n" + "\n".join(lines)
                + f"\nIn tutto, pronti da decidere: {tot}. Niente viene spostato da solo: decidi tu da iCloud Control › Confronto."
                + f"\nProssimo riepilogo al più presto {quando} (Confronto › Impostazioni › Avvisi).")

    def items(self, person, scope, which="solo_nas", sub=None, offset=0, limit=200):
        r = self.scope_data(person, scope)
        if not r:
            return {"elementi": [], "totale": 0}
        lst = _which(r[2], which)
        if sub:
            lst = [x for x in lst if x.get("cartella") == sub or _sub_match(x["path"], sub)]
        lst = sorted(lst, key=lambda x: x["path"].lower())
        return {"elementi": lst[offset:offset + limit], "totale": len(lst)}

    # -- elenchi nuovi: conteggio dei giri in cui un file manca
    def track(self):
        """Chiamata dal ciclo in background: per ogni elenco completo NUOVO (when mai visto) registra l'elenco e aggiorna
        quante volte di fila ogni file solo sul NAS è mancato. Gli elenchi non affidabili si registrano ma non contano."""
        news = []
        for p in self.ctx.persons():
            for scope in ("drive", "foto"):
                src = self.ctx.drive(p) if scope == "drive" else self.ctx.photos(p)
                el = (src or {}).get("elenco")
                if not el or not el.get("when"):
                    continue
                with self.s.c() as c:
                    seen = c.execute('select 1 from inv where person=? and scope=? and "when"=?', (p, scope, el["when"])).fetchone()
                if seen:
                    continue
                ok, why = self.trustworthy(p, scope, el)
                with self.s.c() as c:
                    c.execute('insert or ignore into inv values(?,?,?,?,?)', (p, scope, el["when"], 1 if ok else 0, len(el["files"])))
                if not ok:
                    news.append((p, scope, False, why))
                    continue
                r = self._files_scope(p, scope)
                missing = {x["path"] for x in r[2]["solo_nas"] if not x.get("illeggibile")} if r else set()
                with self.s.c() as c:
                    old = {row["path"]: row["rounds"] for row in c.execute("select path, rounds from miss where person=? and scope=?", (p, scope))}
                    c.executemany("delete from miss where person=? and scope=? and path=?", [(p, scope, x) for x in old if x not in missing])
                    for x in missing:
                        if x in old:
                            c.execute("update miss set rounds=rounds+1, last=? where person=? and scope=? and path=?", (el["when"], p, scope, x))
                        else:
                            c.execute("insert into miss values(?,?,?,?,?,1)", (p, scope, x, el["when"], el["when"]))
                news.append((p, scope, True, len(missing)))
            # posta: cartelle che il server non ha più, contate a ogni conteggio completo nuovo
            for a in self.ctx.mail_accounts(p) or []:
                sv = a.get("server") or {}
                if not sv.get("completo") or not sv.get("when"):
                    continue
                scope = "posta:" + a["account"]
                with self.s.c() as c:
                    if c.execute('select 1 from inv where person=? and scope=? and "when"=?', (p, scope, sv["when"])).fetchone():
                        continue
                    c.execute('insert or ignore into inv values(?,?,?,?,?)', (p, scope, sv["when"], 1, len(sv.get("cartelle") or {})))
                local = {(x[2] or {}).get("folder") or "INBOX" for x in self.ctx.index_rows("mail", p) if _account_of(x[0], [a]) == a["account"]}
                missing = {f"{a['account']} · {f}" for f in local if f not in (sv.get("cartelle") or {})}
                with self.s.c() as c:
                    old = {row["path"]: row["rounds"] for row in c.execute(
                        "select path, rounds from miss where person=? and scope='posta' and path like ?", (p, a["account"] + " · %"))}
                    c.executemany("delete from miss where person=? and scope='posta' and path=?", [(p, x) for x in old if x not in missing])
                    for x in missing:
                        if x in old:
                            c.execute("update miss set rounds=rounds+1, last=? where person=? and scope='posta' and path=?", (sv["when"], p, x))
                        else:
                            c.execute("insert into miss values(?,?,?,?,?,1)", (p, "posta", x, sv["when"], sv["when"]))
        return news

    @staticmethod
    def items_all(v, persons, which="solo_nas", scope=None, offset=0, limit=200):
        """3.64.0: elementi di una categoria su più persone e ambiti, dal confronto già fatto (v = compare()). Ogni elemento
        porta persona, ambito ed etichetta (Simone, 18/12/2026: «a chi appartengono questi file»)."""
        elems = (v or {}).get("_elementi") or {}
        out, per = [], {}
        for p in persons:
            for sc in ([scope] if scope else list(SCOPES)):
                its = elems.get((p, sc))
                if not its:
                    continue
                for x in _which(its, which):
                    out.append({**x, "persona": p, "ambito": sc, "label": SCOPES[sc][0]})
                    per[p] = per.get(p, 0) + 1
        order = {p: i for i, p in enumerate(persons)}
        keys = list(SCOPES)
        out.sort(key=lambda x: (order.get(x["persona"], 99), keys.index(x["ambito"]), x["path"].lower()))
        return {"elementi": out[offset:offset + limit], "totale": len(out), "per_persona": per}

    # -- prova a secco e allineamento
    def candidates(self, person, scope, paths=None, sub=None, waiting=False):
        """Elementi che «Allinea» sposterebbe nel cestino (solo quelli pronti). paths = scelta per elemento. waiting=True
        (3.64.0, solo con paths): anche gli elementi solo su Unraid non ancora pronti, scelti uno per uno («Rimuovi comunque»)."""
        r = self.scope_data(person, scope)
        if not r:
            return [], 0
        summ = r[0]
        lst = [x for x in r[2]["solo_nas"] if x.get("pronto") or (waiting and paths is not None)]
        if sub:
            lst = [x for x in lst if x.get("cartella") == sub or _sub_match(x["path"], sub)]
        if paths is not None:
            want = set(paths)
            lst = [x for x in lst if x["path"] in want]
        total = summ["entrambi"] + summ["solo_nas"]
        return lst, total

    def dry_run(self, who, person=None, scope=None, paths=None, sub=None, anche_non_pronti=False):
        """Prova a secco: cosa si sposterebbe, per persona e ambito, e se supera la soglia. Salva il piano (30 minuti)."""
        st = self.settings()
        persons = [person] if person else self.ctx.persons()
        scopes = [scope] if scope else list(SCOPES)
        groups, n = [], 0
        for p in persons:
            for sc in scopes:
                lst, total = self.candidates(p, sc, paths, sub, waiting=anche_non_pronti)
                waiting = 0
                if sc in ("drive", "foto") and paths is None:   # 3.64.0: con una scelta per elemento non si contano gli altri
                    r = self.scope_data(p, sc)
                    waiting = (r[0]["solo_nas"] - r[0]["pronti"]) if r else 0
                if not lst and not waiting:
                    continue
                limit = max(st["soglia_n"], math.ceil(total * st["soglia_pct"] / 100))
                groups.append({"persona": p, "ambito": sc, "label": SCOPES[sc][0], "n": len(lst), "totale": total,
                               "soglia": limit, "oltre": len(lst) > limit, "in_attesa": waiting,
                               "non_pronti": sum(1 for x in lst if not x.get("pronto")),
                               "size": sum(x.get("size") or 0 for x in lst),
                               "esempi": [x.get("titolo") or os.path.basename(x["path"]) for x in lst[:8]],
                               "paths": [x["path"] for x in lst]})
                n += len(lst)
        plan = {"id": uuid.uuid4().hex[:12], "who": who, "created": time.time(), "groups": groups, "n": n,
                "oltre": any(g["oltre"] for g in groups), "retention_days": st["retention_days"],
                "non_pronti": bool(anche_non_pronti and paths is not None)}
        os.makedirs(self.ctx.plan_dir(), exist_ok=True)
        with open(os.path.join(self.ctx.plan_dir(), plan["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False)
        return {**plan, "groups": [{k: v for k, v in g.items() if k != "paths"} for g in groups]}

    def _load_plan(self, pid, who):
        if not re.fullmatch(r"[0-9a-f]{12}", pid or ""):
            raise ValueError("piano non valido")
        p = os.path.join(self.ctx.plan_dir(), pid + ".json")
        with open(p, encoding="utf-8") as f:
            plan = json.load(f)
        if plan.get("who") != who:
            raise ValueError("il piano è di un'altra persona: rifai la prova a secco")
        if time.time() - plan["created"] > PLAN_TTL:
            raise ValueError("la prova a secco è scaduta (30 minuti): rifalla")
        return plan, p

    def execute(self, pid, who, forza=False):
        """Esegue un piano della prova a secco. Ogni elemento si ricontrolla (deve essere ancora pronto); oltre la soglia
        si ferma e avvisa, salvo forza=True. Torna il riepilogo."""
        with _lock:
            plan, ppath = self._load_plan(pid, who)
            if plan["oltre"] and not forza:
                over = [g for g in plan["groups"] if g["oltre"]]
                st = self.settings()
                txt = "⛔ Allinea a iCloud fermato dalla soglia di sicurezza: troppe cancellazioni in una volta\n" + "\n".join(
                    f"• {g['persona']} · {g['label']}: {g['n']} elementi (limite {g['soglia']} su {g['totale']})" for g in over)
                self.ctx.notify(txt + f"\nLa soglia di sicurezza ferma un Allinea che rimuoverebbe da Unraid più di {st['soglia_n']} elementi"
                                f" o più del {st['soglia_pct']:g} % di un servizio. Niente è stato spostato: controlla il Confronto e,"
                                " se è giusto, conferma con «Sposta comunque» (iCloud Control › Confronto › Registro).")
                self._job("bloccato", who, None, None, sum(g["n"] for g in over), {"piano": pid, "gruppi": [(g["persona"], g["ambito"], g["n"]) for g in over]})
                return {"ok": False, "bloccato": True, "gruppi": [{k: v for k, v in g.items() if k != "paths"} for g in over]}
            job = uuid.uuid4().hex[:10]
            stamp = time.strftime("%Y-%m-%d_%H%M%S")
            moved, skipped, errors, summary, gone = 0, 0, [], [], []
            for g in plan["groups"]:
                lst, _t = self.candidates(g["persona"], g["ambito"], g["paths"], waiting=plan.get("non_pronti", False))
                ok_paths = {x["path"]: x for x in lst}
                q = {x["path"]: x for x in self.quarantine(g["persona"], g["ambito"])} if g["ambito"] in PIM_SCOPES else {}
                n = 0
                for pth in g["paths"]:
                    x = ok_paths.get(pth)
                    if not x:
                        skipped += 1; continue
                    try:
                        self._to_trash(job, stamp, g["persona"], g["ambito"], x, q.get(pth))
                        n += 1; gone.append(pth)
                    except Exception as e:
                        errors.append(f"{os.path.basename(pth)}: {type(e).__name__}: {str(e)[:100]}")
                moved += n
                if n:
                    summary.append(f"• {g['persona']} · {g['label']}: {n}")
            for g in plan["groups"]:
                if g["ambito"] in PIM_SCOPES:
                    self._clean_lots(g["persona"])
            # 3.55.0: l'indice ricordava i file spostati fino alla scansione dopo, e il Confronto li rimostrava come
            # «solo su Unraid, manca da 0 giri su 2» (Simone, 14/12/2026: 707 foto già nel cestino)
            if gone and hasattr(self.ctx, "forget"):
                try:
                    self.ctx.forget(gone)
                except Exception as e:
                    print(f"allinea: indice non aggiornato: {e}", flush=True)
            try:
                os.remove(ppath)
            except OSError:
                pass
            days = self.settings()["retention_days"]
            self._job("allinea", who, None, None, moved, {"saltati": skipped, "errori": errors[:20], "riepilogo": summary})
            if moved or errors:
                self.ctx.notify(f"🧹 Allinea a iCloud ({who}): {moved} elementi nel cestino per {days} giorni\n" + "\n".join(summary)
                                + (f"\n⚠️ {len(errors)} non spostati" if errors else ""))
            return {"ok": True, "spostati": moved, "saltati": skipped, "errori": errors, "giorni": days}

    def _to_trash(self, job, stamp, person, scope, x, q=None):
        src_host = x["path"]
        src = self.ctx.to_local(src_host)
        if not os.path.lexists(src):
            raise FileNotFoundError("non c'è più")
        troot = self.ctx.trash_root(src_host)   # cartella .cestino-icloud della share (percorso locale)
        rel = self.ctx.share_rel(src_host)
        dest = os.path.join(troot, _safe(person), scope, f"{stamp}-{job}", rel)
        _mkdirs(os.path.dirname(dest))
        shutil.move(src, dest)
        extra = {}
        orig = src_host
        sub = x.get("cartella")
        if q:   # elemento messo da parte da iclouddr: torna a Ripristinati, con i suoi allegati
            orig = q["orig"]
            extra = {"base": q["base"], "id": q.get("id"), "lot": q["lot"]}
            al = []
            for a in q.get("allegati") or []:
                if os.path.exists(a):
                    ad = os.path.join(os.path.dirname(dest), "_allegati_" + os.path.basename(dest), os.path.basename(a))
                    _mkdirs(os.path.dirname(ad)); shutil.move(a, ad); al.append(ad)
            extra["allegati"] = al
        size = x.get("size")
        if size is None:
            try:
                size = os.path.getsize(dest)
            except OSError:
                size = None
        with self.s.c() as c:
            c.execute("insert into trash(job, person, scope, sub, title, orig, tpath, size, moved, extra) values(?,?,?,?,?,?,?,?,?,?)",
                      (job, person, scope, sub, x.get("titolo") or os.path.basename(orig), orig, dest, size, time.time(),
                       json.dumps(extra, ensure_ascii=False)))
            c.execute("delete from miss where person=? and scope=? and path=?", (person, scope, src_host))

    def _clean_lots(self, person):
        """Toglie le cartelle dei lotti di iclouddr rimaste senza elementi."""
        for base, _l in self.ctx.pim_bases(person):
            root = os.path.join(self.ctx.to_local(base), QDIR)
            if not os.path.isdir(root):
                continue
            for amb in os.listdir(root):
                ad = os.path.join(root, amb)
                if amb.startswith(".") or not os.path.isdir(ad):
                    continue
                for lot in os.listdir(ad):
                    ld = os.path.join(ad, lot)
                    files = [os.path.join(dp, f) for dp, _d, fs in os.walk(ld) for f in fs if f != "manifest.json"]
                    if not files:
                        shutil.rmtree(ld, ignore_errors=True)

    # -- cestino
    # -- anteprima (3.55.0): Simone, 14/12/2026: «manca un visualizzatore anteprima veloce per capire ad esempio di che
    # foto si tratta». Si legge solo un file che il Confronto mostra (solo su Unraid o diverso) o che sta nel cestino.
    def preview_path(self, person, scope, path):
        """Percorso locale del file di un elemento del Confronto, o None se non è fra quelli mostrati."""
        r = self.scope_data(person, scope)
        if not r:
            return None
        if not any(x.get("path") == path for w in ("solo_nas", "diversi") for x in r[2].get(w, [])):
            return None
        return self._readable(self.ctx.to_local(path))

    def preview_trash(self, tid):
        """(riga, percorso locale) di un elemento ancora nel cestino, o (None, None)."""
        with self.s.c() as c:
            row = c.execute("select * from trash where id=? and state='in'", (tid,)).fetchone()
        if not row:
            return None, None
        return dict(row), self._readable(row["tpath"])

    @staticmethod
    def _readable(local):
        # un collegamento simbolico potrebbe portare fuori dalle cartelle della persona: non si segue
        if not local or os.path.islink(local) or not os.path.isfile(local):
            return None
        return local

    def trash_list(self, person=None, scope=None, state="in"):
        st = self.settings(); days = st["retention_days"]
        q, a = "select * from trash where state=?", [state]
        if person:
            q += " and person=?"; a.append(person)
        if scope:
            q += " and scope=?"; a.append(scope)
        with self.s.c() as c:
            rows = [dict(r) for r in c.execute(q + " order by moved desc", a)]
        for r in rows:
            r["expires"] = r["moved"] + days * 86400
            r["extra"] = json.loads(r["extra"] or "{}")
        return rows

    def restore(self, who, ids=None, person=None, scope=None):
        """Rimette su Unraid: file, foto e posta al posto d'origine (e da lì non si ripropongono più); note, promemoria,
        eventi e contatti in <base>/Ripristinati/… (nella copia esatta di iCloud verrebbero ricancellati al giro dopo)."""
        with _lock:
            rows = self.trash_list(person, scope)
            if ids is not None:
                want = {int(i) for i in ids}
                rows = [r for r in rows if r["id"] in want]
            done, errors, summ = 0, [], {}
            for r in rows:
                try:
                    if r["scope"] in PIM_SCOPES:
                        base = r["extra"].get("base") or os.path.dirname(r["orig"])
                        rel = r["orig"][len(base.rstrip("/")) + 1:] if r["orig"].startswith(base.rstrip("/") + "/") else os.path.basename(r["orig"])
                        target_host = base.rstrip("/") + "/" + RESTORED_DIR + "/" + rel
                    else:
                        target_host = r["orig"]
                    target = _free(self.ctx.to_local(target_host))
                    _mkdirs(os.path.dirname(target))
                    shutil.move(r["tpath"], target)
                    for a in r["extra"].get("allegati") or []:
                        if os.path.exists(a):
                            ad = os.path.join(os.path.dirname(target), "_allegati", os.path.basename(a))
                            _mkdirs(os.path.dirname(ad)); shutil.move(a, _free(ad))
                    with self.s.c() as c:
                        c.execute("update trash set state='restored' where id=?", (r["id"],))
                        if r["scope"] not in PIM_SCOPES:
                            c.execute('insert or replace into keep values(?,?,?,?)', (r["person"], r["scope"], self.ctx.to_host(target), time.time()))
                    _prune_empty(os.path.dirname(r["tpath"]), self.ctx.trash_root(r["orig"]))
                    done += 1
                    k = f"{r['person']} · {SCOPES.get(r['scope'], (r['scope'],))[0]}"
                    summ[k] = summ.get(k, 0) + 1
                except Exception as e:
                    errors.append(f"{r['title']}: {type(e).__name__}: {str(e)[:100]}")
            self._job("ripristina", who, person, scope, done, {"errori": errors[:20]})
            if done or errors:
                self.ctx.notify(f"↩️ Ripristino dal cestino ({who}): {done} elementi rimessi su Unraid\n"
                                + "\n".join(f"• {k}: {v}" for k, v in summ.items()) + (f"\n⚠️ {len(errors)} non ripristinati" if errors else ""))
            return {"ok": True, "ripristinati": done, "errori": errors}

    def purge(self, who, ids):
        """Elimina per sempre dal cestino, subito (scelta esplicita di chi è entrato)."""
        with _lock:
            rows = [r for r in self.trash_list() if r["id"] in {int(i) for i in ids}]
            n = self._delete(rows)
            self._job("elimina", who, None, None, n, {})
            if n:
                self.ctx.notify(f"🗑 Cestino: {n} elementi eliminati per sempre da {who}")
            return {"ok": True, "eliminati": n}

    def _delete(self, rows):
        n = 0
        for r in rows:
            try:
                p = r["tpath"]
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                elif os.path.lexists(p):
                    os.remove(p)
                for a in (r.get("extra") or {}).get("allegati") or []:
                    if os.path.exists(a):
                        os.remove(a)
                with self.s.c() as c:
                    c.execute("update trash set state='purged' where id=?", (r["id"],))
                _prune_empty(os.path.dirname(p), self.ctx.trash_root(r["orig"]))
                n += 1
            except OSError:
                continue
        return n

    def expire(self, now=None):
        """Ciclo in background: cancella ciò che ha superato la retention e avvisa a 7 giorni e a 1 giorno dalla scadenza
        (l'avviso a 7 giorni solo con retention ≥ 14, quello a 1 giorno con retention ≥ 2)."""
        now = now or time.time()
        with _lock:
            days = self.settings()["retention_days"]
            rows = self.trash_list()
            gone = [r for r in rows if r["expires"] <= now]
            n = self._delete(gone)
            if n:
                summ = _summary(gone)
                self.ctx.notify(f"🗑 Cestino: passati {days} giorni, eliminati per sempre {n} elementi che non erano più in iCloud\n" + summ)
                self._job("scadenza", "sistema", None, None, n, {})
            for bit, window, min_days, label in ((1, 7, 14, "fra 7 giorni"), (2, 1, 2, "domani")):
                if days < min_days:
                    continue
                soon = [r for r in rows if r["expires"] > now and r["expires"] - now <= window * 86400 and not (r["warned"] & bit)]
                if soon:
                    # 3.64.0: dice che sono file non più in iCloud, quindi l'unica copia (Simone, 18/12/2026)
                    self.ctx.notify(f"⏳ Cestino: {len(soon)} elementi si cancellano per sempre {label}\n"
                                    "Non sono più in iCloud: quella nel cestino di Unraid è l'unica copia.\n" + _summary(soon)
                                    + "\nPer tenerli: iCloud Control › Confronto › Cestino › Ripristina.")
                    with self.s.c() as c:
                        c.executemany("update trash set warned=warned|? where id=?", [(bit, r["id"]) for r in soon])
            return n

    def _job(self, kind, who, person, scope, n, detail):
        with self.s.c() as c:
            c.execute("insert into jobs values(?,?,?,?,?,?,?,?)", (uuid.uuid4().hex[:10], time.time(), who, kind, person, scope, n,
                                                                    json.dumps(detail, ensure_ascii=False)))

    def jobs(self, limit=50):
        with self.s.c() as c:
            rows = [dict(r) for r in c.execute('select * from jobs order by "when" desc limit ?', (limit,))]
        for r in rows:
            r["detail"] = json.loads(r["detail"] or "{}")
        return rows


def mail_preview(local, limit=200_000):
    """Messaggio di posta (file di mbsync) come testo semplice per l'anteprima: intestazioni, testo, nomi degli allegati.
    Niente HTML: aprirlo caricherebbe le immagini remote (pixel di tracciamento)."""
    from email import policy
    from email.parser import BytesParser
    with open(local, "rb") as f:
        m = BytesParser(policy=policy.default).parse(f)
    head = [f"{k}: {m[k]}" for k in ("From", "To", "Cc", "Date", "Subject") if m[k]]
    body, html, att = None, None, []
    for part in m.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if name or part.get_content_disposition() == "attachment":
            att.append(name or part.get_content_type())
            continue
        try:
            if part.get_content_type() == "text/plain" and body is None:
                body = part.get_content()
            elif part.get_content_type() == "text/html" and html is None:
                html = part.get_content()
        except (LookupError, ValueError):
            continue
    if body is None and html:
        t = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", html)
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", t)
        t = re.sub(r"(?i)</?(b|i|u|em|strong|span|a|font|small|big|sup|sub)\b[^>]*>", "", t)   # in linea: senza spazi
        t = re.sub(r"<[^>]+>", " ", t)
        import html as _h
        body = re.sub(r"[ \t]+", " ", _h.unescape(t))
        body = re.sub(r"[ \t]*\n[ \t]*", "\n", body)
        body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
    out = "\n".join(head) + "\n\n" + (body or "").strip()
    if att:
        out += "\n\nAllegati:\n" + "\n".join(f"• {a}" for a in att)
    return out[:limit]


def _which(items, which):
    """Elementi di una categoria: solo_nas, solo_cloud, diversi, oppure pronti (solo su Unraid e pronti, 3.64.0)."""
    if which == "pronti":
        return [x for x in items.get("solo_nas", []) if x.get("pronto")]
    return items.get(which, [])


def _why_waiting(ok, why, rounds):
    if not ok:
        return f"elenco del cloud non affidabile ({why}): resta finché un elenco completo non lo conferma"
    if rounds >= 1:
        return f"manca da iCloud in {rounds} elenco completo su 2: diventa pronto se manca anche nel prossimo"
    return "non ancora confermato da un elenco completo di iCloud (servono 2 elenchi di fila)"


_SHARED_400 = re.compile(r"^cartella (?:/icloud/drive/)?(.+?):.*\(400\)\s*$")


def split_errors(errors):
    """3.64.0: separa gli errori 400 delle cartelle condivise. Apple risponde 400 a chi non è il proprietario quando
    elenca le sottocartelle di una cartella condivisa (Passwords/<persona>, a ogni giro). Non è un guasto e non c'entra
    l'account di chi compare nel percorso: diventano una riga sola per cartella, con la spiegazione dietro la (i)."""
    altri, groups = [], {}
    for e in errors:
        m = _SHARED_400.match(str(e))
        if not m:
            altri.append(e); continue
        rel = m.group(1).strip("/")
        parent, sub = (rel.rsplit("/", 1) if "/" in rel else (rel, ""))
        g = groups.setdefault(parent, [])
        if sub and sub not in g:
            g.append(sub)
    cond = []
    for parent, subs in sorted(groups.items()):
        nome = parent.split("/")[-1]
        dentro = f" ({', '.join(sorted(subs))})" if subs else ""
        cond.append({"cartella": parent, "sottocartelle": sorted(subs),
                     "info": f"«{nome}» è una cartella condivisa: Apple non lascia elencare le sue sottocartelle{dentro} a chi "
                             "non è il proprietario e risponde con un errore a ogni giro. Non dipende da iCloud Control e non "
                             "blocca il confronto: i file lì dentro restano «da verificare», mai pronti per il cestino."})
    return altri, cond


def _summary(rows):
    s = {}
    for r in rows:
        k = f"{r['person']} · {SCOPES.get(r['scope'], (r['scope'],))[0]}"
        s[k] = s.get(k, 0) + 1
    return "\n".join(f"• {k}: {v}" for k, v in sorted(s.items()))


def _is_dir_like(p, cloud, meta):
    """Nell'elenco del Drive ci sono anche le cartelle; con i metadati (0.3.0) solo i file li hanno."""
    return bool(meta) and p not in meta


def _account_of(path, accs):
    for a in accs:
        if _under(path, a["root"]):
            return a["account"]
    return None


def _sub_match(path, sub):
    return f"/{sub}/" in path or path.endswith("/" + sub)


def _safe(s):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(s or "?")).strip() or "?"


def _free(p):
    if not os.path.lexists(p):
        return p
    root, ext = os.path.splitext(p)
    i = 1
    while True:
        q = f"{root} (ripristinato{'' if i == 1 else ' ' + str(i)}){ext}"
        if not os.path.lexists(q):
            return q
        i += 1


def _prune_empty(d, stop):
    stop = os.path.realpath(stop)
    while d and os.path.realpath(d).startswith(stop + "/") and os.path.isdir(d):
        try:
            os.rmdir(d)
        except OSError:
            return
        d = os.path.dirname(d)
