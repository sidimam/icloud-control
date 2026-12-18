"""Prove della 3.66.0: solo servizi Apple (Simone: «Devo utilizzare le Apple Maps, no quelle di OpenStreet, sempre le Apple Map.
Sfrutta anche il Weather Kit di Apple»). Dati SINTETICI, nessuna chiamata di rete (risposte di Apple finte).
python3 -m unittest discover -s tests"""
import io, json, os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)
import weatherkit as WK  # noqa: E402


def _hour(iso, code="Clear", t=10.4, rain=0.3, day=True):
    return {"forecastStart": iso, "conditionCode": code, "temperature": t, "precipitationChance": rain, "daylight": day}


class TestMeteo(unittest.TestCase):
    def test_prossime_ore(self):
        d = {"forecastHourly": {"hours": [_hour("2026-12-18T08:00:00Z"), _hour("2026-12-18T09:00:00Z", "Rain", 8.6, .8),
                                          _hour("2026-12-18T10:00:00Z", "Cloudy", 9.2, 0)] + [_hour(f"2026-12-18T{h:02d}:00:00Z") for h in range(11, 24)]}}
        now = 1797584400   # 18/12/2026 09:00 UTC
        h = WK.next_hours(d, "Europe/Rome", n=12, now=now)
        self.assertEqual(len(h), 12)
        self.assertEqual((h[0]["h"], h[0]["code"], h[0]["temp"], h[0]["rain"]), ("10", "Rain", 9, 80))   # 09 UTC = 10 a Roma; l'ora delle 08 è passata
        self.assertEqual(WK.next_hours({}, "Europe/Rome"), [])

    def test_allerte_piu_gravi_prima(self):
        d = {"weatherAlerts": {"alerts": [{"description": "Vento forte", "severity": "minor", "source": "Protezione civile"},
                                          {"description": "Allerta arancione per temporali", "severity": "SEVERE", "detailsUrl": "https://esempio.it/a"}]}}
        a = WK.alerts(d)
        self.assertEqual([x["text"] for x in a], ["Allerta arancione per temporali", "Vento forte"])
        self.assertEqual(a[0]["severity"], "severe"); self.assertEqual(a[0]["url"], "https://esempio.it/a")
        self.assertEqual(WK.alerts({}), [])

    def test_fetch_chiede_ore_e_allerte_col_paese(self):
        seen = {}
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def fake(req, timeout=0):
            seen["url"] = req.full_url
            return R(json.dumps({"currentWeather": {}, "forecastDaily": {"days": [{}] * 10}, "forecastHourly": {"hours": []}}).encode())
        old_tok, old_open = WK._token, WK.urllib.request.urlopen
        WK._token = lambda team, ttl=3600: "x"; WK.urllib.request.urlopen = fake
        try:
            d = WK.fetch("TEAM", 41.9, 12.5, country="it", days=5)
        finally:
            WK._token, WK.urllib.request.urlopen = old_tok, old_open
        self.assertIn("forecastHourly", seen["url"]); self.assertIn("weatherAlerts", seen["url"]); self.assertIn("countryCode=IT", seen["url"])
        self.assertEqual(len(d["forecastDaily"]["days"]), 5)


class TestSoloApple(unittest.TestCase):
    """Nessun riferimento a OpenStreetMap, Nominatim, Leaflet o Open-Meteo nel codice che gira (commenti storici a parte)."""
    def test_niente_openstreetmap(self):
        bad = re.compile(r"tile\.openstreetmap|nominatim\.openstreetmap|openstreetmap\.org/\?|open-meteo\.com|leaflet\.js|L\.map\(|L\.tileLayer", re.I)
        hits = []
        for base, _d, files in os.walk(GUI):
            for f in files:
                if f.endswith((".py", ".html", ".js")) and f != "i18n_en.py":
                    for n, line in enumerate(open(os.path.join(base, f), encoding="utf-8"), 1):
                        if bad.search(line):
                            hits.append(f"{f}:{n}")
        self.assertEqual(hits, [])
        self.assertNotIn("leaflet@", open(os.path.join(ROOT, "Dockerfile")).read().lower())

    def test_ricerca_luoghi_apple(self):
        try:
            import applemaps as AM
        except Exception as e:   # serve l'ambiente dell'immagine (shipments, wallet_orders)
            self.skipTest(str(e))
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        calls = []
        def opener(req, timeout=0):
            calls.append(req.full_url)
            if "/v1/search" in req.full_url:
                return R(json.dumps({"results": [{"name": "Roma", "formattedAddressLines": ["Roma", "Lazio", "Italia"],
                                                  "coordinate": {"latitude": 41.8933, "longitude": 12.4829}}]}).encode())
            return R(b'{"results": []}')
        old = AM._access; AM._access = lambda o=None: "tok"
        try:
            r = AM.search("Roma", opener=opener)
        finally:
            AM._access = old
        self.assertEqual(r, [{"name": "Roma", "where": "Lazio, Italia", "lat": 41.89, "lon": 12.48}])
        self.assertTrue(calls[0].startswith(AM.API + "/v1/search?"))


if __name__ == "__main__":
    unittest.main()
