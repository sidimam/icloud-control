"""Prove di Confronto, «Allinea a iCloud», cestino e ripristino (3.42.0) con un NAS finto in una cartella temporanea.
python3 -m unittest discover -s tests"""
import gzip, json, os, shutil, sys, tempfile, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui"))
import allinea as AL  # noqa: E402


def w(p, text="x"):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


class Ctx:
    """NAS finto: «host» = percorsi sotto /mnt/user, «locale» = cartella temporanea."""

    def __init__(self, t):
        self.t = t
        self.notes, self.elenco, self.server, self.sett = [], {}, {}, {}
        self.docs = os.path.join(t, "mnt/user/documents")

    def to_local(self, h): return os.path.join(self.t, h.lstrip("/"))
    def to_host(self, l): return "/" + os.path.relpath(l, self.t)
    def persons(self): return ["Simone"]
    def settings(self): return self.sett
    def notify(self, text): self.notes.append(text)
    def plan_dir(self): return os.path.join(self.t, "state", "piani")
    def trash_root(self, h):
        share = "/".join(h.split("/")[:4])   # /mnt/user/<share>
        return os.path.join(self.to_local(share), AL.TRASH_DIR)
    def share_rel(self, h): return "/".join(h.split("/")[4:])
    DRIVE = "/mnt/user/documents/Simone/iCloud/iCloud Drive"
    def drive(self, p): return {"roots": [(self.DRIVE, "iCloud Drive")], "elenco": self.elenco.get("drive")}
    def photos(self, p): return None
    def index_rows(self, kind, person):
        out = []
        roots = {"file": self.DRIVE, "mail": "/mnt/user/documents/Simone/iCloud/Posta"}
        if kind not in roots:
            return out
        r = self.to_local(roots[kind])
        for dp, dn, fs in os.walk(r):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for f in fs:
                lp = os.path.join(dp, f); h = self.to_host(lp)
                extra = {}
                if kind == "mail":
                    extra["folder"] = os.path.relpath(lp, r).split("/cur/")[0]
                out.append((h, os.path.getsize(lp), extra))
        return out
    def mail_accounts(self, p):
        return [{"account": "iCloud", "root": "/mnt/user/documents/Simone/iCloud/Posta", "server": self.server.get("iCloud")}]
    def pim_bases(self, p): return [("/mnt/user/documents/Simone/iCloud", "iCloud")]
    def index_count(self, kind, p): return 5
    def cloud_only_pim(self, p, scope): return 0
    def pim_ok(self, p, scope): return True, "", time.time()


def elenco(ctx, files, complete=True, when=None, meta=None):
    ctx.elenco["drive"] = {"files": set(files), "meta": meta or {f: [1, 0] for f in files}, "when": when or time.time(),
                           "ignore": ["Home"], "complete": complete, "n_errors": 0 if complete else 3, "errors": []}


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.ctx = Ctx(self.t)
        self.eng = AL.Engine(AL.Store(os.path.join(self.t, "state", "allinea.db")), self.ctx)
        D = self.ctx.DRIVE
        self.a, self.b, self.c = D + "/Doc/a.txt", D + "/Doc/b.txt", D + "/Foto/c.jpg"
        for h in (self.a, self.b, self.c, D + "/Home/x.pdf"):
            w(self.ctx.to_local(h), "1")
        self.L = self.ctx.to_local

    def two_rounds(self, files):
        elenco(self.ctx, files, when=1000); self.eng.track()
        elenco(self.ctx, files, when=2000); self.eng.track()


class Confronto(Base):
    def test_conteggi_e_cartelle_escluse(self):
        elenco(self.ctx, [self.a, self.c, self.ctx.DRIVE + "/Nuovo/d.txt"])
        r = self.eng.compare()
        d = next(s for s in r["persone"][0]["ambiti"] if s["key"] == "drive")
        self.assertEqual((d["entrambi"], d["solo_nas"], d["solo_cloud"]), (2, 1, 1))   # Home esclusa
        self.assertEqual(d["pronti"], 0)   # mai prima di 2 elenchi completi di fila
        it = self.eng.items("Simone", "drive")
        self.assertEqual([x["path"] for x in it["elementi"]], [self.b])

    def test_cartelle_e_file_col_punto_non_sono_solo_nel_cloud(self):
        D = self.ctx.DRIVE
        os.makedirs(self.L(D + "/Vuota"))   # elenco 1: le cartelle sono nell'elenco, nell'indice no
        self.ctx.elenco["drive"] = {"files": {self.a, self.b, self.c, D + "/Doc", D + "/Vuota", D + "/Doc/.localized"},
                                    "when": time.time(), "complete": True, "ignore": ["Home"]}
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertEqual(d["solo_cloud"], 0)

    def test_elenco_incompleto_non_conta(self):
        elenco(self.ctx, [self.a], complete=False, when=1000); self.eng.track()
        elenco(self.ctx, [self.a], complete=False, when=2000); self.eng.track()
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertFalse(d["completo"]); self.assertEqual(d["pronti"], 0)

    def test_calo_brusco(self):
        many = [self.a, self.b, self.c] + [self.ctx.DRIVE + f"/z/{i}" for i in range(20)]
        elenco(self.ctx, many, when=1000); self.eng.track()
        elenco(self.ctx, [self.a], when=2000)
        ok, why = self.eng.trustworthy("Simone", "drive", self.ctx.elenco["drive"])
        self.assertFalse(ok); self.assertIn("di colpo", why)

    def test_pronto_dopo_due_giri(self):
        self.two_rounds([self.a, self.c])
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertEqual(d["pronti"], 1)

    def test_tornato_su_icloud_azzera(self):
        elenco(self.ctx, [self.a, self.c], when=1000); self.eng.track()
        elenco(self.ctx, [self.a, self.b, self.c], when=2000); self.eng.track()
        elenco(self.ctx, [self.a, self.c], when=3000); self.eng.track()
        self.assertEqual(self.eng.scope_data("Simone", "drive")[0]["pronti"], 0)


    def test_cartelle_nell_elenco_non_sono_pacchetti(self):
        # l'elenco vero ha anche le cartelle (Doc): b.txt cancellato da iCloud resta solo su Unraid
        D = self.ctx.DRIVE
        files = [self.a, self.c, D + "/Doc", D + "/Foto"]
        meta = {self.a: [1, 0], self.c: [1, 0]}
        for w_ in (1000, 2000):
            elenco(self.ctx, files, when=w_, meta=meta); self.eng.track()
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertEqual((d["solo_nas"], d["pronti"]), (1, 1))

    def test_pacchetto_su_icloud(self):
        D = self.ctx.DRIVE
        w(self.L(D + "/Testo.pages/Index.zip"), "z")
        elenco(self.ctx, [self.a, self.b, self.c, D + "/Testo.pages"])
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertEqual(d["solo_nas"], 0)

    def test_cartella_non_letta_mai_pronta(self):
        for w_ in (1000, 2000, 3000):
            elenco(self.ctx, [self.a, self.c], when=w_)
            self.ctx.elenco["drive"]["unknown"] = [self.ctx.DRIVE + "/Doc"]
            self.eng.track()
        d = self.eng.scope_data("Simone", "drive")[0]
        self.assertTrue(d["completo"])
        self.assertEqual((d["solo_nas"], d["pronti"]), (1, 0))
        (it,) = self.eng.items("Simone", "drive")["elementi"]
        self.assertIn("da verificare", it["motivo"])
        self.assertEqual(it["giri"], 0)   # i giri non contano finché la cartella non si legge


class Allinea(Base):
    def test_prova_a_secco_esegui_ripristina(self):
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone", "Simone", "drive")
        self.assertEqual(plan["n"], 1)
        self.assertTrue(os.path.exists(self.L(self.b)))   # la prova a secco non sposta niente
        res = self.eng.execute(plan["id"], "simone")
        self.assertEqual(res["spostati"], 1)
        self.assertFalse(os.path.exists(self.L(self.b)))
        (row,) = self.eng.trash_list()
        self.assertIn(AL.TRASH_DIR + "/Simone/drive/", row["tpath"])
        self.assertTrue(os.path.exists(row["tpath"]))
        self.assertTrue(any("Allinea" in n for n in self.ctx.notes))
        r = self.eng.restore("simone", ids=[row["id"]])
        self.assertEqual(r["ripristinati"], 1)
        self.assertTrue(os.path.exists(self.L(self.b)))
        self.assertTrue(any("Ripristino" in n for n in self.ctx.notes))
        # ripristinato = tenuto: non si ripropone più
        self.assertEqual(self.eng.scope_data("Simone", "drive")[0]["solo_nas"], 0)

    def test_soglia_ferma_e_avvisa(self):
        D = self.ctx.DRIVE
        extra = [D + f"/Vecchi/{i}.txt" for i in range(30)]
        for h in extra:
            w(self.L(h))
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone")
        self.assertTrue(plan["oltre"])
        res = self.eng.execute(plan["id"], "simone")
        self.assertTrue(res["bloccato"])
        self.assertTrue(all(os.path.exists(self.L(h)) for h in extra))
        self.assertTrue(any("fermato" in n for n in self.ctx.notes))
        res = self.eng.execute(plan["id"], "simone", forza=True)
        self.assertEqual(res["spostati"], 31)

    def test_piano_di_altri_o_scaduto(self):
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone")
        with self.assertRaises(ValueError):
            self.eng.execute(plan["id"], "daniela")
        p = os.path.join(self.ctx.plan_dir(), plan["id"] + ".json")
        d = json.load(open(p)); d["created"] -= 3600; json.dump(d, open(p, "w"))
        with self.assertRaises(ValueError):
            self.eng.execute(plan["id"], "simone")

    def test_esegue_solo_cio_che_e_ancora_pronto(self):
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone", "Simone", "drive")
        elenco(self.ctx, [self.a, self.b, self.c], when=3000)   # nel frattempo b è tornato su iCloud
        res = self.eng.execute(plan["id"], "simone")
        self.assertEqual((res["spostati"], res["saltati"]), (0, 1))
        self.assertTrue(os.path.exists(self.L(self.b)))


class PimEPosta(Base):
    def test_note_messe_da_parte_vanno_in_ripristinati(self):
        base = self.L("/mnt/user/documents/Simone/iCloud")
        lot = os.path.join(base, AL.QDIR, "note", "2026-12-05_090000")
        w(os.path.join(lot, "Note/Casa/Spesa.html"), "<p>latte</p>")
        w(os.path.join(lot, "manifest.json"), json.dumps({"ambito": "note", "quando": 1, "elementi": [
            {"orig": "Note/Casa/Spesa.html", "file": "Note/Casa/Spesa.html", "titolo": "Spesa", "cartella": "Casa", "id": "A1"}]}))
        d = self.eng.scope_data("Simone", "note")[0]
        self.assertEqual((d["solo_nas"], d["pronti"]), (1, 1))
        plan = self.eng.dry_run("simone", "Simone", "note")
        self.assertEqual(self.eng.execute(plan["id"], "simone")["spostati"], 1)
        self.assertFalse(os.path.exists(lot))   # lotto vuoto tolto
        self.eng.restore("simone", scope="note")
        self.assertTrue(os.path.exists(os.path.join(base, AL.RESTORED_DIR, "Note/Casa/Spesa.html")))

    def test_posta_cancellata_dal_server_e_cartella_sparita(self):
        P = "/mnt/user/documents/Simone/iCloud/Posta"
        w(self.L(P + "/INBOX/cur/1.eml:2,S"), "a"); w(self.L(P + "/INBOX/cur/2.eml:2,ST"), "b")
        w(self.L(P + "/Vecchia/cur/3.eml:2,S"), "c")
        self.ctx.server["iCloud"] = {"completo": True, "when": 1000, "cartelle": {"INBOX": {"messaggi": 2}}}
        d = self.eng.scope_data("Simone", "posta")[0]
        self.assertEqual((d["solo_nas"], d["pronti"], d["solo_cloud"], d["entrambi"]), (2, 1, 1, 1))
        self.eng.track()
        self.ctx.server["iCloud"] = {"completo": True, "when": 2000, "cartelle": {"INBOX": {"messaggi": 2}}}
        self.eng.track()
        self.assertEqual(self.eng.scope_data("Simone", "posta")[0]["pronti"], 2)


class Scadenze(Base):
    def test_avvisi_e_cancellazione(self):
        self.ctx.sett = {"retention_days": 14}
        self.two_rounds([self.a, self.c])
        self.eng.execute(self.eng.dry_run("simone", "Simone", "drive")["id"], "simone")
        (row,) = self.eng.trash_list()
        now = row["moved"] + 8 * 86400
        self.eng.expire(now)
        self.assertTrue(any("fra 7 giorni" in n for n in self.ctx.notes))
        k = len(self.ctx.notes); self.eng.expire(now + 60)
        self.assertEqual(len(self.ctx.notes), k)   # un avviso solo una volta
        self.eng.expire(row["moved"] + 13.5 * 86400)
        self.assertTrue(any("domani" in n for n in self.ctx.notes))
        self.assertEqual(self.eng.expire(row["moved"] + 14 * 86400 + 1), 1)
        self.assertFalse(os.path.exists(row["tpath"]))
        self.assertEqual(self.eng.trash_list(), [])

    def test_retention_tra_1_e_180(self):
        self.assertEqual(AL.clamp_days(0), 1); self.assertEqual(AL.clamp_days(999), 180); self.assertEqual(AL.clamp_days("7"), 7)


class Riepilogo(Base):
    """3.47.0: le novità pronte per «Allinea» arrivano come riepilogo, al più uno al giorno, ogni elemento una volta sola."""
    def at(self, day, hour):
        return time.mktime((2026, 12, day, hour, 0, 0, 0, 0, -1))

    def test_prima_volta_niente_poi_uno_al_giorno(self):
        v = self.eng.compare()
        self.assertIsNone(self.eng.digest(v, self.at(5, 10)))          # niente pronto: segna solo il momento
        self.two_rounds([self.a, self.c])                                  # b diventa pronto
        v = self.eng.compare()
        self.assertIsNone(self.eng.digest(v, self.at(5, 12)))          # stesso giorno: niente
        self.assertIsNone(self.eng.digest(v, self.at(6, 8)))           # giorno dopo ma prima delle 9
        txt = self.eng.digest(v, self.at(6, 9))
        self.assertIn("Simone · iCloud Drive: 1 nuovi", txt); self.assertIn("Niente viene spostato da solo", txt)
        self.assertIsNone(self.eng.digest(v, self.at(7, 10)))          # già annunciato: niente il giorno dopo

    def test_gia_pronti_al_primo_avvio_non_si_annunciano(self):
        self.two_rounds([self.a, self.c])
        v = self.eng.compare()
        self.assertIsNone(self.eng.digest(v, self.at(5, 10)))
        self.assertIsNone(self.eng.digest(v, self.at(6, 10)))

    def test_sparito_e_ricomparso_non_si_riannuncia(self):
        self.eng.digest(self.eng.compare(), self.at(1, 10))
        self.two_rounds([self.a, self.c])
        self.assertIsNotNone(self.eng.digest(self.eng.compare(), self.at(2, 10)))
        vuoto = {"_pronti": {}}                                          # elenco non affidabile: nessun pronto
        self.assertIsNone(self.eng.digest(vuoto, self.at(3, 10)))
        self.assertIsNone(self.eng.digest(self.eng.compare(), self.at(4, 10)))

    def test_mai_e_settimana(self):
        self.eng.digest(self.eng.compare(), self.at(1, 10))
        self.two_rounds([self.a, self.c])
        v = self.eng.compare()
        self.ctx.sett = {"avvisi": "mai"}
        self.assertIsNone(self.eng.digest(v, self.at(9, 10)))
        self.ctx.sett = {"avvisi": "settimana"}
        self.assertIsNone(self.eng.digest(v, self.at(5, 10)))
        self.assertIn("fra una settimana", self.eng.digest(v, self.at(8, 10)))
        self.ctx.sett = {"avvisi": "ogni minuto"}                        # valore non valido → ogni giorno
        self.assertEqual(self.eng.settings()["avvisi"], "giorno")

    def test_i_pronti_non_escono_dalle_api(self):
        self.two_rounds([self.a, self.c])
        v = self.eng.compare()
        self.assertIn(("Simone", "drive"), v["_pronti"])
        json.dumps({k: v[k] for k in ("persone", "totale", "quando")})   # ciò che va in JSON resta serializzabile


if __name__ == "__main__":
    unittest.main()
