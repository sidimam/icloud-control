#!/usr/bin/env python3
"""Scansione delle Maildir sul NAS senza installare niente: il pacchetto `bridge` viaggia via stdin dentro un container
che vede già /documents (oggi icloud-control) e viene importato dalla memoria (nessun file scritto nel container).
Le Maildir si leggono e basta. Esce solo il JSON delle spedizioni (nessun testo delle email).

  python3 tools/wallet-poc/remote_scan.py --days 30 > tools/wallet-poc/data/scan.json
Variabili: SSH_HOST (unraid), CONTAINER (icloud-control), ROOT (/documents).
Finché non esiste il container wallet-bridge è il modo isolato di provare l'ingestion sui dati veri.
"""
import argparse, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(os.path.dirname(os.path.dirname(HERE)), "gui", "bridge")   # da icloud-control/tools/wallet-poc

LOADER = r'''
import sys, importlib.abc, importlib.util
SRC = %s
class _F(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path, target=None):
        if name in SRC: return importlib.util.spec_from_loader(name, self, is_package=name == "bridge")
    def create_module(self, spec): return None
    def exec_module(self, m):
        if m.__name__ == "bridge": m.__path__ = []
        exec(compile(SRC[m.__name__], "<" + m.__name__ + ">", "exec"), m.__dict__)
sys.meta_path.insert(0, _F())
import json, bridge.scan as S
cat = %s
res = S.scan(%r, %d, %r or None, cat or None, index=%r)
json.dump(res, sys.stdout, ensure_ascii=False)
'''


def bundle(root, days, persons, catalog):
    src = {}
    for f in sorted(os.listdir(PKG)):
        if f.endswith(".py"):
            name = "bridge" if f == "__init__.py" else "bridge." + f[:-3]
            src[name] = open(os.path.join(PKG, f)).read()
    return LOADER % (repr(src), repr(catalog or {}), root, days, persons, os.environ.get("INDEX", "/app/state/iclouddb.db"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--person", action="append")
    ap.add_argument("--catalog", default=os.path.join(HERE, "data", "parcel-carriers.json"))
    a = ap.parse_args()
    cat = {}
    if os.path.exists(a.catalog):
        cat = {k: v.get("name", k) for k, v in json.load(open(a.catalog)).items()}
    code = bundle(os.environ.get("ROOT", "/documents"), a.days, a.person or [], cat)
    r = subprocess.run(["ssh", os.environ.get("SSH_HOST", "unraid"), "docker", "exec", "-i",
                        os.environ.get("CONTAINER", "icloud-control"), "python3", "-"],
                       input=code.encode(), capture_output=True)
    sys.stderr.write(r.stderr.decode("utf-8", "replace")[-2000:])
    sys.stdout.write(r.stdout.decode("utf-8", "replace"))
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
