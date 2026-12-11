"""Prove del livello di sicurezza (3.47.0, posture.py): punteggio, livelli e controlli dai fatti.
python3 tests/test_posture.py"""
import os, sys, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui"))
import posture as PO  # noqa: E402

IMG = "ghcr.io/sidimam/iclouddr:0.4.4"
NOW = 1_800_000_000


def buoni():
    """Un impianto con tutto a posto."""
    return {"profiles": {"admin": {"role": "admin", "pw": True, "totp_on": True, "oidc": True},
                         "daniela": {"role": "user", "pw": True, "totp_on": False, "oidc": False}},
            "pocket_id": True, "shell_free": True, "cookie": {"httponly": True, "samesite": "Lax"},
            "headers": {"frame": True, "nosniff": True}, "csrf": True, "dev_server": False, "root": True, "docker_sock": False,
            "docker_proxy": True, "docker_filtered": True,
            "oauth": {"configured": True, "file_mode": 0o600, "ms_days": 400},
            "iclouddr": [{"name": "iclouddr-a", "image": IMG, "ports": [], "running": True, "accounts_mode": 0o600}],
            "app_passwords": [], "devices": [{"id": "d1", "name": "iPhone", "last_seen": NOW - 3600}],
            "enroll_confirm": True, "apns_mode": 0o600, "label_admin_only": True, "dup_labels": [],
            "self": {"known": True, "rw_mounts": ["/appdata/iclouddr-a"], "mem_limit": 1 << 30, "no_new_priv": True, "cap_drop_all": True,
                     "wide_mounts": []}}


def stato(r, cid, area=None):
    return next(c["stato"] for c in r["controlli"] if c["id"] == cid and (area is None or c["area"] == area))


class Livello(unittest.TestCase):
    def test_tutto_a_posto_e_alto(self):
        r = PO.valuta(buoni(), IMG, NOW)
        self.assertEqual(r["punteggio"], 100); self.assertEqual(r["livello"], "alto")
        self.assertEqual(r["conteggi"]["rischio"], 0)

    def test_stato_di_oggi_e_medio(self):
        """Come la produzione al 5/12/2026: niente CSRF né header, server di sviluppo, root con socket, enroll senza conferma."""
        f = buoni(); f.update(headers={}, csrf=False, dev_server=True, root=True, docker_sock=True, docker_proxy=False, enroll_confirm=False)
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(r["livello"], "medio", r["punteggio"])
        for cid in ("header", "csrf", "server"):
            self.assertEqual(stato(r, cid), "attenzione")
        self.assertEqual(stato(r, "privilegi"), "rischio")   # 3.52.0: punto 5 dell'audit, alta
        self.assertTrue(next(c for c in r["controlli"] if c["id"] == "csrf")["rimedio"])   # ogni «attenzione» dice cosa fare

    def test_profilo_senza_password_e_basso(self):
        f = buoni(); f["profiles"]["sofia"] = {"role": "user", "pw": False, "totp_on": False, "oidc": False}
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "password"), "rischio"); self.assertEqual(r["livello"], "basso")
        self.assertIn("sofia", next(c for c in r["controlli"] if c["id"] == "password")["dettaglio"])

    def test_nessun_profilo_e_basso(self):
        f = buoni(); f["profiles"] = {}
        self.assertEqual(PO.valuta(f, IMG, NOW)["livello"], "basso")

    def test_admin_senza_secondo_fattore(self):
        f = buoni(); f["profiles"]["admin"].update(totp_on=False, oidc=False)
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "admin2fa"), "attenzione")

    def test_iclouddr_esposto_o_vecchio(self):
        f = buoni(); f["iclouddr"].append({"name": "iclouddr-b", "image": "ghcr.io/sidimam/iclouddr:0.3.2", "ports": ["8080/tcp"],
                                          "running": False, "accounts_mode": 0o644})
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "porte"), "rischio"); self.assertEqual(stato(r, "versione"), "attenzione")
        self.assertEqual(stato(r, "segreti", "iclouddr"), "rischio"); self.assertEqual(stato(r, "spenti"), "attenzione")
        self.assertEqual(r["livello"], "basso")

    def test_iclouddr_piu_nuovo_va_bene(self):
        """3.54.2: un container su una versione successiva a quella attesa non abbassa il livello."""
        f = buoni(); f["iclouddr"].append({"name": "iclouddr-b", "image": "ghcr.io/sidimam/iclouddr:0.4.10", "running": True,
                                          "accounts_mode": 0o600})
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "versione"), "ok")
        f["iclouddr"][-1]["image"] = "ghcr.io/sidimam/iclouddr:0.4.3"
        self.assertEqual(stato(PO.valuta(f, IMG, NOW), "versione"), "attenzione")
        f["iclouddr"][-1]["image"] = "ghcr.io/sidimam/iclouddr"   # senza tag: non si sa, quindi da aggiornare
        self.assertEqual(stato(PO.valuta(f, IMG, NOW), "versione"), "attenzione")

    def test_password_per_app_e_dispositivi_vecchi(self):
        f = buoni(); f["app_passwords"] = ["Simone · Gmail"]
        f["devices"].append({"id": "d2", "name": "Vecchio iPad", "last_seen": NOW - 90 * 86400})
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "oauth", "iclouddr"), "attenzione")
        self.assertIn("Vecchio iPad", next(c for c in r["controlli"] if c["id"] == "dispositivi")["dettaglio"])

    def test_segreto_microsoft(self):
        f = buoni(); f["oauth"]["ms_days"] = 10
        self.assertEqual(stato(PO.valuta(f, IMG, NOW), "oauth", "iCloud Control"), "attenzione")
        f["oauth"]["ms_days"] = -1
        self.assertEqual(stato(PO.valuta(f, IMG, NOW), "oauth", "iCloud Control"), "rischio")
        f["oauth"] = {"configured": False}
        self.assertFalse(any(c["id"] == "oauth" and c["area"] == "iCloud Control" for c in PO.valuta(f, IMG, NOW)["controlli"]))

    def test_punti_4_5_7_della_verifica(self):
        """3.52.0: privilegi (5), etichetta (4) e nomi di file di iclouddr (7) pesano nel punteggio."""
        f = buoni(); f.update(root=True, docker_sock=True, docker_proxy=False); f["self"] = {"known": True, "rw_mounts": ["/appdata", "/var/run/docker.sock"], "mem_limit": 0}
        r = PO.valuta(f, IMG, NOW)
        p = next(c for c in r["controlli"] if c["id"] == "privilegi")
        self.assertEqual(p["stato"], "rischio"); self.assertIn("/var/run/docker.sock", p["dettaglio"]); self.assertIn("limite di memoria", p["dettaglio"])
        self.assertEqual(r["livello"], "medio")
        f = buoni(); f["label_admin_only"] = False
        self.assertEqual(stato(PO.valuta(f, IMG, NOW), "etichetta"), "rischio")   # c'è un profilo «Utente»
        f["profiles"].pop("daniela"); self.assertEqual(stato(PO.valuta(f, IMG, NOW), "etichetta"), "attenzione")
        f = buoni(); f["dup_labels"] = ["anna"]
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "etichetta"), "rischio")   # nomi doppi con profili «Utente»: i dati si mescolano
        self.assertIn("anna", next(c for c in r["controlli"] if c["id"] == "etichetta")["dettaglio"])
        f = buoni(); f["iclouddr"][0]["image"] = "ghcr.io/sidimam/iclouddr:0.4.3"
        r = PO.valuta(f, IMG, NOW)
        self.assertEqual(stato(r, "nomi"), "rischio"); self.assertEqual(r["livello"], "medio")
        self.assertEqual(stato(PO.valuta(buoni(), IMG, NOW), "nomi"), "ok")
        self.assertEqual(PO._ver("ghcr.io/sidimam/iclouddr:0.4.10"), (0, 4, 10)); self.assertEqual(PO._ver("x:latest"), (0,))

    def test_privilegi_passi_2_e_3(self):
        """3.54.0: socket → rischio; proxy che non filtra → rischio; proxy che filtra ma mount larghi o senza limiti → attenzione."""
        det = lambda r: next(c for c in r["controlli"] if c["id"] == "privilegi")
        r = PO.valuta(buoni(), IMG, NOW); self.assertEqual(det(r)["stato"], "ok"); self.assertIn("icloud-control-socket-proxy", det(r)["dettaglio"])
        f = buoni(); f["docker_filtered"] = False
        self.assertEqual(det(PO.valuta(f, IMG, NOW))["stato"], "rischio")
        f = buoni(); f["self"].update(wide_mounts=["/appdata"], mem_limit=0)
        d = det(PO.valuta(f, IMG, NOW)); self.assertEqual(d["stato"], "attenzione")
        self.assertIn("/appdata", d["dettaglio"]); self.assertIn("limite di memoria", d["dettaglio"]); self.assertTrue(d["rimedio"])
        f = buoni(); f.update(root=False, docker_sock=True)   # anche senza root il socket è il NAS
        self.assertEqual(det(PO.valuta(f, IMG, NOW))["stato"], "rischio")

    def test_riassunto_per_area(self):
        r = PO.valuta(buoni(), IMG, NOW)
        sub = PO.riassunto([c for c in r["controlli"] if c["area"] == "iclouddr"])
        self.assertEqual((sub["punteggio"], sub["livello"]), (r["aree"]["iclouddr"], "alto"))

    def test_aree_e_pesi(self):
        r = PO.valuta(buoni(), IMG, NOW)
        self.assertEqual(set(r["aree"]), set(PO.AREE))
        self.assertTrue(all(1 <= c["peso"] <= 3 for c in r["controlli"]))
        self.assertTrue(all(c["stato"] in PO.VAL for c in r["controlli"]))


if __name__ == "__main__":
    unittest.main()
