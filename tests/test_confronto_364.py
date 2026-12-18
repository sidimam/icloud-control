"""3.64.0: cartelle condivise nel Confronto, motivo degli elementi non pronti, elenchi su tutta la famiglia, «Rimuovi
comunque» per gli arancioni e testi della soglia di sicurezza e del cestino (Simone, 18/12/2026).
python3 -m unittest discover -s tests"""
import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_allinea import Base, elenco, w  # noqa: E402
import allinea as AL  # noqa: E402

E400 = "cartella /icloud/drive/Passwords/{}: ICloudPyAPIResponseException: Bad Request (400)"


class CartelleCondivise(unittest.TestCase):
    def test_una_riga_per_cartella_senza_gli_errori_grezzi(self):
        errs = [E400.format(n) for n in ("Daniela", "Maria", "Simone", "Sofia")] + ["file /icloud/drive/x.pdf: Timeout"]
        altri, cond = AL.split_errors(errs)
        self.assertEqual(altri, ["file /icloud/drive/x.pdf: Timeout"])
        (c,) = cond
        self.assertEqual(c["cartella"], "Passwords")
        self.assertEqual(c["sottocartelle"], ["Daniela", "Maria", "Simone", "Sofia"])
        self.assertIn("non è il proprietario", c["info"])
        self.assertIn("Daniela", c["info"])

    def test_altri_errori_restano(self):
        altri, cond = AL.split_errors(["cartella /icloud/drive/Doc: Timeout", "boh"])
        self.assertEqual((len(altri), cond), (2, []))


class Confronto364(Base):
    def test_nel_confronto_gli_errori_400_diventano_condivise(self):
        elenco(self.ctx, [self.a, self.b, self.c])
        self.ctx.elenco["drive"]["errors"] = [E400.format("Daniela"), E400.format("Maria")]
        v = self.eng.compare()
        sc = next(a for a in v["persone"][0]["ambiti"] if a["key"] == "drive")
        self.assertTrue(all("condivise" in a for a in v["persone"][0]["ambiti"]))
        self.assertEqual(sc["errori"], [])
        self.assertEqual(sc["condivise"][0]["sottocartelle"], ["Daniela", "Maria"])
        json.dumps({k: v[k] for k in ("persone", "totale", "quando")})

    def test_ogni_arancione_dice_perche(self):
        elenco(self.ctx, [self.a, self.c], when=1000); self.eng.track()   # b manca da 1 elenco
        (it,) = self.eng.items("Simone", "drive")["elementi"]
        self.assertFalse(it["pronto"])
        self.assertIn("1 elenco completo su 2", it["motivo"])
        elenco(self.ctx, [self.a, self.c], when=2000, complete=False)
        (it,) = self.eng.items("Simone", "drive")["elementi"]
        self.assertIn("non affidabile", it["motivo"])

    def test_pronti_ed_elenco_di_tutta_la_famiglia(self):
        self.two_rounds([self.a, self.c])
        self.assertEqual(len(self.eng.items("Simone", "drive", "pronti")["elementi"]), 1)
        v = self.eng.compare()
        r = AL.Engine.items_all(v, ["Simone", "Daniela"], "solo_nas")
        self.assertEqual(r["totale"], 1)
        self.assertEqual(r["per_persona"], {"Simone": 1})
        (x,) = r["elementi"]
        self.assertEqual((x["persona"], x["ambito"], x["label"]), ("Simone", "drive", "iCloud Drive"))
        self.assertEqual(AL.Engine.items_all(v, ["Daniela"], "solo_nas")["totale"], 0)   # chi non vede Simone non lo vede
        self.assertEqual(AL.Engine.items_all(v, ["Simone"], "pronti")["totale"], 1)
        self.assertEqual(AL.Engine.items_all(v, ["Simone"], "solo_nas", "foto")["totale"], 0)

    def test_rimuovi_comunque_solo_se_scelti_uno_per_uno(self):
        elenco(self.ctx, [self.a, self.c], when=1000); self.eng.track()   # b non ancora pronto
        plan = self.eng.dry_run("simone", "Simone", "drive", [self.b])
        self.assertEqual(plan["n"], 0)                                     # senza il permesso esplicito, niente
        plan = self.eng.dry_run("simone", "Simone", "drive", None, anche_non_pronti=True)
        self.assertEqual(plan["n"], 0)                                     # mai in blocco, solo con la scelta
        plan = self.eng.dry_run("simone", "Simone", "drive", [self.b], anche_non_pronti=True)
        self.assertEqual(plan["n"], 1)
        self.assertEqual(plan["groups"][0]["non_pronti"], 1)
        res = self.eng.execute(plan["id"], "simone")
        self.assertEqual(res["spostati"], 1)
        self.assertFalse(os.path.exists(self.L(self.b)))

    def test_testi_della_soglia_di_sicurezza(self):
        D = self.ctx.DRIVE
        for i in range(30):
            w(self.L(D + f"/Vecchi/{i}.txt"))
        self.two_rounds([self.a, self.c])
        res = self.eng.execute(self.eng.dry_run("simone")["id"], "simone")
        self.assertTrue(res["bloccato"])
        txt = self.ctx.notes[-1]
        self.assertIn("soglia di sicurezza", txt)
        self.assertIn("Sposta comunque", txt)
        self.assertNotIn("soglia 20", txt)

    def test_avviso_del_cestino_dice_che_non_sono_piu_in_icloud(self):
        self.ctx.sett = {"retention_days": 14}
        self.two_rounds([self.a, self.c])
        self.eng.execute(self.eng.dry_run("simone", "Simone", "drive")["id"], "simone")
        (row,) = self.eng.trash_list()
        self.eng.expire(row["moved"] + 8 * 86400)
        txt = [n for n in self.ctx.notes if "fra 7 giorni" in n][0]
        self.assertIn("Non sono più in iCloud", txt)
        self.assertIn("Simone · iCloud Drive: 1", txt)


if __name__ == "__main__":
    unittest.main()
