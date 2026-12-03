"""Prove di Apple Mappe per il Raccoglitore (3.39.0): punti, URL firmato della mappa, coordinate con la copia locale.
Niente rete: le risposte di Apple sono finte. python3 -m unittest discover -s tests"""
import io, json, os, sys, tempfile, unittest, urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui"))
import applemaps as AM  # noqa: E402


class _Resp(io.BytesIO):
    def __init__(self, body, ctype="application/json"):
        super().__init__(body)
        self.headers = {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestAppleMaps(unittest.TestCase):
    def setUp(self):
        self._conf, self._sign = AM.SH.conf, AM._sign
        AM.SH.conf = lambda: {"team_id": "TEAM123456", "mapkit_key_id": "KEY1234567"}
        AM._sign = lambda data: b"\x01" * 64
        AM._TOK.update(t="", exp=0)
        self.db = os.path.join(tempfile.mkdtemp(), "g.db")

    def tearDown(self):
        AM.SH.conf, AM._sign = self._conf, self._sign

    def test_punti(self):
        pts = AM.parse_points("41.8,12.25,ff9500,1|50.06,19.94")
        self.assertEqual(pts[0], {"lat": 41.8, "lon": 12.25, "color": "FF9500", "glyph": "1"})
        self.assertEqual(pts[1]["color"], "FF3B30")
        for bad in ("", "91,0", "1,2,ZZZZZZ", "1;2", "41.8,12.25,ff9500,abc", "41.8,12.25,ff9500,10",
                    "|".join(["1,2"] * 11)):                        # Apple: glifo di un carattere, al più 10 segnaposti
            with self.assertRaises(ValueError):
                AM.parse_points(bad)
        self.assertEqual(len(AM.parse_points("|".join(["1,2"] * 60), AM.MAX_PATH)), 60)

    def test_url_firmato(self):
        u = AM.snapshot_url(AM.parse_points("41.8,12.25,FF3B30,1|50.06,19.94,FF3B30,2"), "400x240", "dark")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)
        self.assertTrue(u.startswith("https://snapshot.apple-mapkit.com/api/v1/snapshot?"))
        self.assertEqual(q["center"], ["auto"])
        self.assertEqual(q["colorScheme"], ["dark"])
        self.assertEqual(q["teamId"], ["TEAM123456"])
        self.assertEqual(len(json.loads(q["annotations"][0])), 2)
        self.assertEqual(len(json.loads(q["overlays"][0])[0]["points"]), 2)
        self.assertTrue(q["signature"][0])
        one = urllib.parse.parse_qs(urllib.parse.urlsplit(AM.snapshot_url(AM.parse_points("41.8,12.25"), line=True)).query)
        self.assertNotIn("overlays", one)
        self.assertEqual(one["z"], ["11"])
        with self.assertRaises(ValueError):
            AM.snapshot_url(AM.parse_points("1,2"), "2000x10")
        # l'itinerario completo nella linea, anche con più punti dei segnaposti
        trail = AM.parse_points("|".join(f"{40 + i / 10},{12 + i / 10}" for i in range(30)), AM.MAX_PATH)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(AM.snapshot_url(AM.parse_points("40,12,FF3B30,1"), path=trail)).query)
        self.assertEqual(len(json.loads(q["overlays"][0])[0]["points"]), 30)
        self.assertEqual(q["center"], ["auto"])

    def test_linee(self):
        li = AM.parse_lines("007aff:41.8,12.25|48,12.4|55.62,12.65;8E8E93,2,d:55.62,12.65|55.68,12.57")
        self.assertEqual([(x["color"], x["width"], x["dash"], len(x["points"])) for x in li],
                         [("007AFF", 3, False, 3), ("8E8E93", 2, True, 2)])
        for bad in ("007AFF:1,2", "ZZZZZZ:1,2|3,4", "007AFF:1,2|3", "007AFF,9:1,2|3,4", "007AFF:91,2|3,4",
                    ";".join(["007AFF:1,2|3,4"] * 11), "007AFF:" + "|".join(["1,2"] * 81)):
            with self.assertRaises(ValueError):
                AM.parse_lines(bad)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(AM.snapshot_url(AM.parse_points("41.8,12.25,007AFF,1"), lines=li)).query)
        ov = json.loads(q["overlays"][0])
        self.assertEqual([o["strokeColor"] for o in ov], ["007AFF", "8E8E93"])
        self.assertNotIn("lineDash", ov[0])
        self.assertEqual(ov[1]["lineDash"], [6, 4])
        self.assertEqual(ov[0]["points"][0], "41.800,12.250")
        self.assertEqual(q["center"], ["auto"])           # un solo segnaposto ma le linee: la mappa le inquadra tutte
        # il caso peggiore (10 segnaposti, 10 linee tratteggiate, 80 punti) sta sotto il limite di Apple
        worst = AM.snapshot_url(AM.parse_points("|".join(["41.12345,12.12345,007AFF,1"] * 10)),
                                lines=AM.parse_lines(";".join(["007AFF,3,d:" + "|".join(["41.123,12.123"] * 8)] * 10)))
        self.assertLess(len(urllib.parse.urlsplit(worst).path + "?" + urllib.parse.urlsplit(worst).query), 5100)
        self.assertIn("41.123%2C12.123", worst)

    def test_coordinate_una_volta(self):
        calls = []

        def opener(req, timeout=0):
            calls.append(req.full_url)
            if req.full_url.endswith("/v1/token"):
                return _Resp(json.dumps({"accessToken": "acc", "expiresInSeconds": 1800}).encode())
            if "/v1/search" in req.full_url and "Cracovia" in urllib.parse.unquote(req.full_url):
                return _Resp(json.dumps({"results": [{"name": "Cracovia", "countryCode": "PL",
                                                      "coordinate": {"latitude": 50.0647, "longitude": 19.945}}]}).encode())
            return _Resp(b'{"results": []}')

        g = AM.geocode("Cracovia", opener=opener, db=self.db)
        self.assertEqual((g["lat"], g["country"]), (50.0647, "PL"))
        n = len(calls)
        self.assertEqual(AM.geocode("cracovia", opener=opener, db=self.db)["name"], "Cracovia")
        self.assertEqual(len(calls), n)                       # dalla copia locale
        self.assertIsNone(AM.geocode("Nessunposto", opener=opener, db=self.db))
        n = len(calls)
        self.assertIsNone(AM.geocode("Nessunposto", opener=opener, db=self.db))
        self.assertEqual(len(calls), n)                       # anche il vuoto resta in copia
        AM.geocode("FCO airport", "airport", opener=opener, db=self.db)
        self.assertIn("poiFilter=Airport", calls[-1])


if __name__ == "__main__":
    unittest.main()
