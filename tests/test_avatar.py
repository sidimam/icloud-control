"""Prove della 3.66.0: immagine del profilo. Solo dati SINTETICI (immagine generata qui). Servono vipsthumbnail e Pillow o
vips dell'immagine: python3 -m unittest discover -s tests"""
import os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "gui"))
import avatar as AVT  # noqa: E402

HAS_VIPS = shutil.which("vipsthumbnail") is not None


def _jpeg(w=800, h=500):
    """Un JPEG vero generato con vips (niente file presi da fuori)."""
    d = tempfile.mkdtemp(); p = os.path.join(d, "x.jpg")
    subprocess.run(["vips", "black", p + "[Q=90]", str(w), str(h)], check=True, capture_output=True)
    data = open(p, "rb").read(); shutil.rmtree(d); return data


class TestAvatar(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self._old = AVT.DIR; AVT.DIR = os.path.join(self.d, "avatars")

    def tearDown(self):
        AVT.DIR = self._old; shutil.rmtree(self.d, ignore_errors=True)

    def test_rifiuti(self):
        for name, data, msg in (("../x", b"\xff\xd8\xff", "Profilo"), ("simone", b"", "Scegli"), ("simone", b"GIF89a....", "Formato"),
                                ("simone", b"\xff\xd8\xff" + b"0" * AVT.MAX_BYTES, "troppo grande")):
            with self.assertRaises(AVT.Error) as c:
                AVT.save(name, data)
            self.assertIn(msg, str(c.exception))
        self.assertEqual(AVT.path("../etc/passwd"), "")
        self.assertEqual(AVT.version("nessuno"), 0)

    @unittest.skipUnless(HAS_VIPS, "vipsthumbnail non c'è (si prova nell'immagine)")
    def test_salva_quadrata_e_rimuovi(self):
        out = AVT.save("simone", _jpeg())
        self.assertTrue(os.path.exists(out)); self.assertGreater(AVT.version("simone"), 0)
        size = subprocess.run(["vipsheader", "-f", "width", out], capture_output=True, text=True).stdout.strip(), \
            subprocess.run(["vipsheader", "-f", "height", out], capture_output=True, text=True).stdout.strip()
        self.assertEqual(size, (str(AVT.SIZE), str(AVT.SIZE)))
        self.assertEqual(AVT.listing(), ["simone"])
        self.assertEqual(os.listdir(AVT.DIR), ["simone.jpg"])   # niente file temporanei rimasti
        # un file che sembra un JPEG ma non lo è: errore, e l'immagine di prima resta
        with self.assertRaises(AVT.Error):
            AVT.save("simone", b"\xff\xd8\xff" + b"non sono una foto" * 10)
        self.assertTrue(os.path.exists(out))
        self.assertTrue(AVT.remove("simone")); self.assertFalse(AVT.remove("simone")); self.assertEqual(AVT.listing(), [])


if __name__ == "__main__":
    unittest.main()
