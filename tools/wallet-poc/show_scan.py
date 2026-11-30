#!/usr/bin/env python3
"""Tabella leggibile di data/scan.json (diagnostica, nessun testo delle email)."""
import datetime, json, sys
d = json.load(open(sys.argv[1]))
print(d["stats"])
for s in d["shipments"]:
    ev = " > ".join(e["status"] for e in s["events"])
    print(f'{s["person"][:3]} {s["direction"]:3} {s["carrier"]:8} {s["tracking_display"]:26} {s["status"]:20} '
          f'{(s["shop"] or "-")[:22]:22} {datetime.datetime.fromtimestamp(s["last_update"]).strftime("%d/%m %H:%M")} '
          f'{("ETA " + s["eta"][:16]) if s["eta"] else "":21} {"url" if s["tracking_url"] else "   "} [{ev}]')
