"""Prove della 3.55.0: anteprima degli elementi del Confronto e del cestino (Simone, 14/12/2026: «manca un visualizzatore
anteprima veloce per capire ad esempio di che foto si tratta») e indice ripulito subito dopo «Sposta nel cestino».
Solo dati SINTETICI. Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import os, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_allinea import AL, Base, w  # noqa: E402


class CtxConForget:
    def __init__(self):
        self.dimenticati = []

    def forget(self, paths):
        self.dimenticati.extend(paths)


class Anteprima(Base):
    def test_solo_elementi_mostrati(self):
        self.two_rounds([self.a, self.c])          # b manca da 2 giri: solo su Unraid
        self.assertEqual(self.eng.preview_path("Simone", "drive", self.b), self.L(self.b))
        self.assertIsNone(self.eng.preview_path("Simone", "drive", self.a))      # in entrambi: non si legge
        self.assertIsNone(self.eng.preview_path("Simone", "drive", "/etc/passwd"))
        self.assertIsNone(self.eng.preview_path("Simone", "drive", self.ctx.DRIVE + "/../../../etc/passwd"))
        self.assertIsNone(self.eng.preview_path("Simone", "foto", self.b))       # ambito senza dati

    def test_collegamento_simbolico_non_si_segue(self):
        D = self.ctx.DRIVE
        segreto = os.path.join(self.t, "segreto.txt"); w(segreto, "no")
        link = self.L(D + "/Doc/link.txt"); os.symlink(segreto, link)
        self.two_rounds([self.a, self.b, self.c])
        self.assertIsNone(self.eng.preview_path("Simone", "drive", D + "/Doc/link.txt"))

    def test_cestino_e_indice_ripulito(self):
        f = CtxConForget()
        self.ctx.forget = f.forget
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone", "Simone", "drive")
        self.eng.execute(plan["id"], "simone")
        self.assertEqual(f.dimenticati, [self.b])   # tolto dall'indice subito, non alla scansione dopo
        (row,) = self.eng.trash_list()
        r, local = self.eng.preview_trash(row["id"])
        self.assertEqual(local, row["tpath"])
        self.assertIsNone(self.eng.preview_trash(row["id"] + 99)[1])
        self.eng.restore("simone", ids=[row["id"]])
        self.assertEqual(self.eng.preview_trash(row["id"]), (None, None))   # non più nel cestino

    def test_indice_che_non_risponde_non_ferma_lo_spostamento(self):
        def rotto(paths):
            raise OSError("database is locked")
        self.ctx.forget = rotto
        self.two_rounds([self.a, self.c])
        plan = self.eng.dry_run("simone", "Simone", "drive")
        self.assertEqual(self.eng.execute(plan["id"], "simone")["spostati"], 1)


class Posta(unittest.TestCase):
    def test_testo_semplice_senza_html(self):
        msg = ("From: Banca <info@banca.example>\r\nTo: simone@example.com\r\nSubject: =?utf-8?q?Estratto_conto_di_novembre?=\r\n"
               "Date: Mon, 14 Dec 2026 08:00:00 +0100\r\nMIME-Version: 1.0\r\n"
               "Content-Type: multipart/mixed; boundary=XX\r\n\r\n"
               "--XX\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
               "<html><head><style>p{color:red}</style></head><body><p>Ciao&nbsp;Simone,</p>"
               "<img src=\"https://traccia.example/p.gif\"><p>il saldo &egrave; <b>pronto</b>.</p></body></html>\r\n"
               "--XX\r\nContent-Type: application/pdf\r\nContent-Disposition: attachment; filename=\"estratto.pdf\"\r\n"
               "Content-Transfer-Encoding: base64\r\n\r\nJVBERi0=\r\n--XX--\r\n")
        p = os.path.join(tempfile.mkdtemp(), "1.eml:2,S")
        with open(p, "w", encoding="utf-8") as f:
            f.write(msg)
        t = AL.mail_preview(p)
        self.assertIn("Subject: Estratto conto di novembre", t)
        self.assertIn("From: Banca <info@banca.example>", t)
        self.assertIn("Ciao\xa0Simone", t)
        self.assertIn("il saldo è pronto.", t)
        self.assertIn("\nil saldo", t)              # niente spazio all'inizio della riga
        self.assertIn("• estratto.pdf", t)
        self.assertNotIn("<", t.split("\n\n", 1)[1].replace("<info@", ""))   # nessun tag, nessun link all'immagine
        self.assertNotIn("traccia.example", t)
        self.assertNotIn("color:red", t)


class Endpoint(unittest.TestCase):
    """L'endpoint del bridge: persona fuori dal profilo → 403, file non mostrato → 404, posta come testo."""

    @classmethod
    def setUpClass(cls):
        from test_sicurezza import _app
        cls.A = _app()
        cls.D = sys.modules["devices"]
        cls.c = cls.A.app.test_client()

    def get(self, q, persone=("Simone",)):
        D = self.D
        dev = {"id": "d_prova", "profile": "simone"}
        with mock.patch.object(D, "_device", lambda: dev), \
             mock.patch.object(D, "persons_for", lambda prof: {p.lower(): {"label": p} for p in persone}), \
             mock.patch.object(D, "audit", lambda *a, **k: None):
            return self.c.get("/api/bridge/v1/allinea/file" + q)

    def test_persona_di_altri_e_ambito_sbagliato(self):
        self.assertEqual(self.get("?persona=Maria&ambito=foto&path=/x.jpg").status_code, 403)
        self.assertEqual(self.get("?persona=Simone&ambito=boh&path=/x.jpg").status_code, 400)
        self.assertEqual(self.get("?persona=Simone&ambito=foto").status_code, 400)

    def test_file_mostrato_e_non_mostrato(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "IMG_0001.JPG")
        with open(f, "wb") as fh:
            fh.write(b"\xff\xd8\xff\xe0fintojpeg")
        with mock.patch.object(self.A.AL_ENGINE, "preview_path", lambda p, s, path: f if path == "/ok.jpg" else None):
            r = self.get("?persona=Simone&ambito=foto&path=/ok.jpg")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.data, b"\xff\xd8\xff\xe0fintojpeg")
            self.assertIn("ok.jpg", r.headers.get("Content-Disposition", ""))   # nome del file chiesto
            self.assertEqual(r.headers.get("Cache-Control"), "no-store")
            r.close()
            r = self.get("?persona=Simone&ambito=foto&path=/altro.jpg")
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r.get_json()["code"], "not_found")

    def test_cestino_solo_delle_proprie_persone(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "doc.pdf"); open(f, "wb").write(b"%PDF-1.4")
        row = {"id": 7, "person": "Maria", "scope": "drive", "title": "doc.pdf", "orig": "/mnt/user/x/doc.pdf"}
        with mock.patch.object(self.A.AL_ENGINE, "preview_trash", lambda tid: (row, f) if tid == 7 else (None, None)):
            self.assertEqual(self.get("?cestino=7").status_code, 404)                        # Maria non è sua
            r = self.get("?cestino=7", persone=("Simone", "Maria")); self.assertEqual(r.status_code, 200); r.close()
            self.assertEqual(self.get("?cestino=abc").status_code, 400)

    def test_posta_come_testo(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "1.eml:2,S")
        open(f, "w").write("From: a@b.example\r\nSubject: Prova\r\n\r\nTesto del messaggio\r\n")
        with mock.patch.object(self.A.AL_ENGINE, "preview_path", lambda p, s, path: f):
            r = self.get("?persona=Simone&ambito=posta&path=/m")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.headers["Content-Type"].startswith("text/plain"))
            self.assertIn("messaggio.txt", r.headers["Content-Disposition"])
            self.assertIn("Testo del messaggio", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
