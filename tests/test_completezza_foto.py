"""Prove della 3.66.0: Controllo di completezza delle foto. La data del file sul NAS (mtime) spesso è quella del download:
fino alla 3.65 il sito dava 1812 «mancano sul NAS» e 6585 «Live Photo senza video» falsi su 88372 foto. Conta la cartella
AAAA/MM di iclouddr; nomi confrontati in NFC; il video della Live Photo è quello accanto alla foto.
python3 -m unittest discover -s tests"""
import gzip, json, os, sqlite3, sys, tempfile, time, types, unittest

GUI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")


def _t(s):
    return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))


class Completezza(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # Modulo e APP_DIR rimessi com'erano in tearDown: le prove dopo (pausa dei drive, viaggi) usano il devices già collegato ad app.
        self._old_mod, self._old_dir = sys.modules.get("devices"), os.environ.get("APP_DIR")
        os.environ["APP_DIR"] = self.tmp
        sys.path.insert(0, GUI)
        sys.modules.pop("devices", None)
        import devices as D
        self.D = D
        db = os.path.join(self.tmp, "idx.db")
        con = sqlite3.connect(db)
        con.execute("create table items (kind, person, path, title, account, date, date_end, size, extra)")
        dl = _t("2026-11-10 18:14")      # data del download, non dello scatto
        nas = [("2018/10/IMG_0515.HEIC", _t("2018-10-28 01:34")), ("2018/10/IMG_0515.MOV", dl),
               ("2025/06/53db1991.jpg", dl), ("2002/12/Cinecittà 3.jpg", _t("2002-12-30 10:25")),
               ("2019/10/IMG_1649.HEIC", _t("2019-10-12 17:35")), ("2020/01/IMG_0001.JPG", _t("2020-01-05 10:00")),
               ("2021/03/solo.jpg", _t("2021-03-01 10:00"))]
        for rel, d in nas:
            acc = "Personale" if rel.endswith("solo.jpg") else "Famiglia"
            con.execute("insert into items values ('photo','Simone',?,?,?,?,null,1,?)",
                        ("/mnt/user/media/photos/Simone/iCloud/" + acc + "/" + rel, os.path.basename(rel), acc, d, json.dumps({"rel": rel})))
        con.commit(); con.close()
        D._G.update(SI=types.SimpleNamespace(connect=lambda: sqlite3.connect(db)), shared_albums=lambda: [],
                    _icloud_of=lambda p: "x", cfg=lambda: {"users": {"x": {"label": "Simone"}}})
        items = [
            {"id": "1", "name": "IMG_0515.HEIC", "created": _t("2018-10-28 01:34"), "type": "image", "subtypes": ["live"], "resources": ["pairedVideo", "photo"]},
            {"id": "2", "name": "53db1991.jpg", "created": _t("2025-06-16 11:35"), "type": "image", "subtypes": [], "resources": ["photo"]},
            {"id": "3", "name": "Cinecittà 3.jpg", "created": _t("2002-12-30 10:25"), "type": "image", "subtypes": [], "resources": ["photo"]},
            {"id": "4", "name": "IMG_1649.HEIC", "created": _t("2019-10-12 17:35"), "type": "image", "subtypes": ["live"], "resources": ["photo"]},
            {"id": "5", "name": "IMG_0001.JPG", "created": _t("2023-05-13 23:58"), "type": "image", "subtypes": [], "resources": ["photo"]},
        ]
        p = D.inv_path("sdimambro", "photos"); os.makedirs(os.path.dirname(p), exist_ok=True)
        with gzip.open(p, "wt") as f:
            json.dump({"taken": time.time(), "complete": True, "device": "iPhone", "items": items}, f)

    def tearDown(self):
        sys.path.remove(GUI)
        sys.modules.pop("devices", None)
        if self._old_mod is not None:
            sys.modules["devices"] = self._old_mod
        if self._old_dir is None:
            os.environ.pop("APP_DIR", None)
        else:
            os.environ["APP_DIR"] = self._old_dir

    def test_numeri(self):
        r = self.D.compare("sdimambro", "photos")
        self.assertEqual([x["title"] for x in r["missing_on_nas"]], ["IMG_0001.JPG"], "manca solo la foto di un altro mese")
        self.assertEqual(r["counts"]["live_without_video"], 0, "il MOV accanto alla foto conta, e una live senza video sul telefono no")
        self.assertEqual([x["title"] for x in r["missing_on_device"]], ["solo.jpg"])
        self.assertEqual(r["live_without_video"], [])

    def test_live_senza_video_elencata(self):
        import gzip, json
        p = self.D.inv_path("sdimambro", "photos")
        inv = json.load(gzip.open(p, "rt"))
        inv["items"][3]["resources"] = ["pairedVideo", "photo"]       # IMG_1649: il telefono ha il video, il NAS no
        with gzip.open(p, "wt") as f:
            json.dump(inv, f)
        r = self.D.compare("sdimambro", "photos")
        self.assertEqual(r["counts"]["live_without_video"], 1)
        self.assertEqual([(x["title"], x["detail"]) for x in r["live_without_video"]], [("IMG_1649.HEIC", "Famiglia · 2019/10")])


if __name__ == "__main__":
    unittest.main()
