#!/usr/bin/env python3
"""PoC Wallet Orders (fase 1): un ordine GLS di prova, firmato, servito dal web service ufficiale, aggiornato via APNs.

Comandi (tutti con --config config.json, da tools/wallet-poc, vedi config.example.json; dati di prova finti):
  test-certs DIR        crea una CA di PROVA e un certificato finto con UID = Order Type ID (solo prove locali:
                        Wallet lo rifiuta, serve a provare firma e verifica senza i certificati Apple)
  diag                  controlla certificato Order Type ID, intermedio WWDR, scadenze (nessun segreto stampato)
  seed                  crea/aggiorna la spedizione GLS di prova (in_transit) e stampa l'orderIdentifier
  build OID -o FILE     scrive il pacchetto .order (per AirDrop o per guardarlo)
  serve [--port N]      avvia il web service /v1 + link temporaneo /poc/download/… (stampato all'avvio)
  link OID              nuovo link temporaneo di download (15 minuti)
  advance OID STATO     cambia stato (in_transit, out_for_delivery, delivered, …) e manda il push
  push OID              rimanda il push ai dispositivi registrati
  show OID              registrazioni, ultimi log di Wallet, stato
  import-scan FILE      importa il risultato di remote_scan.py (spedizioni trovate nella posta vera)
  proposals [--person]  spedizioni in arrivo non ancora consegnate da proporre in Wallet (+ link della pagina)
"""
import argparse, json, os, secrets, sys, time
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "gui"))   # bridge/ e wallet_orders/ stanno in icloud-control/gui
from wallet_orders import apns, certs, model, package, png  # noqa: E402
from wallet_orders.store import Store  # noqa: E402
from wallet_orders.webservice import WebService  # noqa: E402

PERSON = "poc"   # persona finta: i dati del PoC non si mescolano con quelli della famiglia
proposable = lambda s: model.proposable(s)[0]


def _ts(s):
    if not s:
        return None
    from datetime import datetime
    return datetime.fromisoformat(s).timestamp()


def load(path):
    cfg = json.load(open(path))
    base = os.path.dirname(os.path.abspath(path))
    rel = lambda p: p if not p or os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
    cfg["db"] = rel(cfg.get("db", "data/poc.db"))
    for k in ("cert", "key", "wwdr", "p12", "p12_password_file"):
        if cfg.get("signer", {}).get(k):
            cfg["signer"][k] = rel(cfg["signer"][k])
    for k in ("cert", "key", "p8"):
        if cfg.get("apns", {}).get(k):
            cfg["apns"][k] = rel(cfg["apns"][k])
    sf = rel(cfg.get("download_secret_file", "data/download.key"))
    if not os.path.exists(sf):
        os.makedirs(os.path.dirname(sf), exist_ok=True)
        with open(sf, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(sf, 0o600)
    cfg["download_secret"] = open(sf).read().strip()
    return cfg


def images(cfg):
    files = png.logo_set("logo", base=60)
    if cfg.get("provider"):
        files.update(png.logo_set("provider-light", base=60, bg=(255, 255, 255), fg=(0, 122, 255)))
        files.update(png.logo_set("provider-dark", base=60, bg=(28, 28, 30), fg=(10, 132, 255)))
    return files


def order_cfg(cfg):
    oc = {k: cfg[k] for k in ("orderTypeIdentifier", "merchantIdentifier", "managementBaseURL")}
    oc["webServiceURL"] = cfg.get("webServiceURL")
    oc["merchantLogo"] = "logo"
    if cfg.get("provider"):
        oc["provider"] = {**cfg["provider"], "logoLight": "provider-light", "logoDark": "provider-dark"}
    return oc


def can_sign(cfg):
    sg = cfg.get("signer", {})
    return bool(sg.get("wwdr") and os.path.exists(sg["wwdr"]) and ((sg.get("cert") and os.path.exists(sg["cert"])
                and sg.get("key") and os.path.exists(sg["key"])) or (sg.get("p12") and os.path.exists(sg["p12"]))))


def builder(cfg, store):
    state = {}

    def build(oid):
        signer = state.get("s") or state.setdefault("s", package.Signer.from_config(cfg["signer"]))
        o = store.order(oid)
        sh = {**o, "auth_token": o["auth_token"], "created_at": o["created_at"], "updated_at": o["updated_at"]}
        return package.build(model.build_order(sh, order_cfg(cfg)), images(cfg), signer)
    return build


def cmd_test_certs(d):
    import subprocess
    os.makedirs(d, exist_ok=True)
    os.chmod(d, 0o700)
    run = lambda *a: subprocess.run(a, check=True, capture_output=True)
    o = os.environ.get("OPENSSL", "openssl")
    run(o, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365", "-subj", "/CN=TEST WWDR (non Apple)/OU=TEST",
        "-keyout", f"{d}/ca.key", "-out", f"{d}/ca.pem")
    run(o, "req", "-newkey", "rsa:2048", "-nodes", "-subj",
        "/UID=order.com.example.test/CN=Order Type ID: order.com.example.test/OU=TEAMTEST01/O=Test/C=IT",
        "-keyout", f"{d}/order.key", "-out", f"{d}/order.csr")
    run(o, "x509", "-req", "-in", f"{d}/order.csr", "-CA", f"{d}/ca.pem", "-CAkey", f"{d}/ca.key", "-CAcreateserial",
        "-days", "365", "-out", f"{d}/order.pem")
    for f in os.listdir(d):
        os.chmod(os.path.join(d, f), 0o600)
    print(f"certificati di PROVA in {d} (Wallet non li accetta: servono solo alle prove locali)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("test-certs").add_argument("dir")
    sub.add_parser("diag")
    sub.add_parser("seed")
    b = sub.add_parser("build"); b.add_argument("oid"); b.add_argument("-o", "--out", required=True)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8596); s.add_argument("--host", default="127.0.0.1")
    for n in ("link", "push", "show"):
        sub.add_parser(n).add_argument("oid")
    a = sub.add_parser("advance"); a.add_argument("oid"); a.add_argument("status", choices=model.STATES)
    sub.add_parser("import-scan").add_argument("file")
    pr = sub.add_parser("proposals"); pr.add_argument("--person"); pr.add_argument("--all", action="store_true")
    args = ap.parse_args()

    if args.cmd == "test-certs":
        return cmd_test_certs(args.dir)
    cfg = load(args.config)
    store = Store(cfg["db"])

    if args.cmd == "diag":
        sg = cfg["signer"]
        cert = sg.get("cert")
        if not cert:
            print("diag: indicare signer.cert (PEM) per la diagnostica"); return 2
        roots = certs.apple_roots_pem(os.path.join(os.path.dirname(cfg["db"]), "apple-roots.pem")) if sys.platform == "darwin" else None
        probs, d = certs.check(cert, cfg["orderTypeIdentifier"], cfg.get("teamId"), sg.get("wwdr"), roots)
        print(json.dumps(d, indent=1, ensure_ascii=False))
        print("OK" if not probs else "PROBLEMI:\n- " + "\n- ".join(probs))
        return 0 if not probs else 1
    if args.cmd == "import-scan":
        res = json.load(open(args.file))
        n = skipped = 0
        for s in res["shipments"]:
            # Solo spedizioni ancora da consegnare (richiesta di Simone del 30/11/2026). Una già nota (proposta o in Wallet)
            # si aggiorna anche quando arriva «consegnata»: Wallet riceve l'ultimo stato e poi non serve più.
            if not model.proposable(s)[0] and not store.known(s["person"], s["carrier"], s["tracking"]):
                skipped += 1
                continue
            store.upsert_shipment(s["person"], s["carrier"], s["carrier_name"], s["tracking"],
                                  shop_name=s.get("shop") or None, order_number=s.get("order_number") or None,
                                  tracking_url=s.get("tracking_url") or None, status=s["status"], eta=s.get("eta") or None,
                                  delivered_at=_ts(s.get("delivered_at")), eta_window=s.get("eta_window") or None,
                                  direction=s.get("direction"), pickup_note=s.get("pickup_note") or None,
                                  pickup_until=s.get("pickup_until") or None,
                                  first_seen=s.get("first_seen"), last_update=s.get("last_update"), events=s.get("events"),
                                  source=s.get("source", "email"), tracking_display=s.get("tracking_display"),
                                  source_note="Stato letto dalle email: non verificato in tempo reale con il corriere"
                                  if s.get("source", "email") == "email" else None)
            n += 1
        print(f"importate {n} spedizioni da consegnare, ignorate {skipped} (consegnate, in uscita o da verificare)"); return 0
    if args.cmd == "proposals":
        rows = [s for s in store.shipments(args.person) if s["person"] != PERSON and (args.all or proposable(s))]
        for s in rows:
            ok, why = model.proposable(s)
            print(f"{'PROPOSTA' if ok else '        '} {s['person'][:8]:8} {s['carrier_name'][:14]:14} "
                  f"{s.get('tracking_display') or s['tracking']:26} {s['status']:20} {(s['shop_name'] or '-')[:22]:22} {why}")
        ws = WebService(store, {"orderTypeIdentifier": cfg["orderTypeIdentifier"], "download_secret": cfg["download_secret"]}, None)
        pub = (cfg.get("publicBaseURL") or cfg.get("webServiceURL") or "").rstrip("/")
        for p in sorted({s["person"] for s in rows if model.proposable(s)[0]}):
            print(f"pagina di {p}: {pub}/poc/proposals/{ws.page_token(p)}")
        if not can_sign(cfg):
            print("certificato Order Type ID non ancora configurato: le proposte ci sono, i pacchetti si firmano dopo")
        return 0
    if args.cmd == "seed":
        oid = store.upsert_shipment(PERSON, "gls", "GLS", cfg.get("testTracking", "TEST0000000001"),
                                    shop_name=cfg.get("testShop", "Negozio di prova"), shop_url="https://www.example.com/",
                                    order_number="PROVA-0001", tracking_url="https://www.gls-italy.com/",
                                    status="in_transit", items=[{"title": "Articolo di prova", "quantity": 1}],
                                    source_note="Ordine di prova del PoC: dati finti")
        print(oid); return 0
    if args.cmd == "build":
        pkg = builder(cfg, store)(args.oid)
        open(args.out, "wb").write(pkg)
        print(f"{args.out}: {len(pkg)} byte"); return 0
    ws = WebService(store, {"orderTypeIdentifier": cfg["orderTypeIdentifier"], "download_secret": cfg["download_secret"],
                            "download_ttl": cfg.get("download_ttl", 900), "can_sign": can_sign(cfg)}, builder(cfg, store))
    pub = (cfg.get("publicBaseURL") or cfg.get("webServiceURL") or "").rstrip("/")
    if args.cmd == "link":
        print(f"{pub}/poc/download/{ws.download_token(args.oid)}"); return 0
    if args.cmd == "serve":
        class TS(ThreadingMixIn, WSGIServer):
            daemon_threads = True

        class Quiet(WSGIRequestHandler):
            def log_message(self, fmt, *a):   # niente token o query nei log: solo metodo, percorso troncato e codice
                line = (a[0] if a else "").split(" ")
                p = line[1] if len(line) > 1 else ""
                if p.startswith(("/poc/download/", "/poc/proposals/")):
                    p = "/".join(p.split("/")[:3]) + "/…"   # link firmati: mai nei log
                elif p.startswith("/v1/devices/"):
                    p = "/v1/devices/…" + ("/registrations/…" if "/registrations/" in p else "")
                sys.stderr.write(f"{time.strftime('%H:%M:%S')} {line[0] if line else ''} {p.split('?')[0]} {a[1] if len(a) > 1 else ''}\n")
        srv = make_server(args.host, args.port, ws, server_class=TS, handler_class=Quiet)
        print(f"web service su http://{args.host}:{args.port} (pubblico: {pub or 'non impostato'})", flush=True)
        srv.serve_forever()
    if args.cmd in ("advance", "push"):
        if args.cmd == "advance":
            o = store.order(args.oid)
            store.upsert_shipment(o["person"], o["carrier"], o["carrier_name"], o["tracking"], status=args.status,
                                  delivered_at=time.time() if args.status == "delivered" else None,
                                  items=o.get("items"), source_note=o.get("source_note"))
            print(f"stato → {args.status}")
        print(json.dumps(apns.notify_order(store, {**cfg["apns"], "orderTypeIdentifier": cfg["orderTypeIdentifier"],
                                                   "team_id": cfg.get("teamId")}, args.oid), indent=1))
        return 0
    if args.cmd == "show":
        o = store.order(args.oid)
        print(json.dumps({"status": o["status"], "updated_at": o["updated_at"], "packages_generated": o["generated"],
                          "registrations": store.registrations(args.oid), "wallet_logs": store.logs(20)}, indent=1, default=str))
        return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
