"""Prove della 3.65.2: impaginazione su iPhone (375 px) e iPad mini (768 px). Controlla nei template e nel CSS le regole
che evitano le parole spezzate lettera per lettera, le colonne schiacciate e gli elementi che escono dalla scheda.
python3 -m unittest discover -s tests"""
import os, re, unittest

GUI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui")


def leggi(*p):
    return open(os.path.join(GUI, *p), encoding="utf-8").read()


class RigheDeiProfili(unittest.TestCase):
    """Profili e Stato dei servizi: icona, nome e sottotitolo sopra, etichette sotto, freccia a destra (come una cella di
    Impostazioni di iOS)."""

    def test_profili(self):
        s = leggi("templates", "_admin_sections.html")
        self.assertIn('<summary class="prow">', s)
        riga = s[s.index('<summary class="prow">'):]
        riga = riga[:riga.index("</summary>") + 10]
        self.assertIn('class="k ptxt"', riga)
        self.assertRegex(riga, r'<span class="ptags">.*</span>\{\{ icon\(\'chevron\'', "la freccia sta fuori dalle etichette")

    def test_stato_dei_servizi(self):
        s = leggi("templates", "_svc_status.html")
        self.assertIn('<summary class="prow">', s)
        self.assertIn('<span class="ptags">', s)

    def test_css(self):
        c = leggi("static", "style.css")
        self.assertRegex(c, r"\.prow\{display:grid;grid-template-columns:auto minmax\(0,1fr\) auto auto")
        self.assertIn('grid-template-areas:"ic txt ch" "ic tags ch"', c)
        self.assertRegex(c, r"\.ptags\{display:flex;flex-wrap:wrap")


class NienteParoleSpezzate(unittest.TestCase):
    def test_etichette_e_segmenti_non_vanno_a_capo(self):
        c = leggi("static", "style.css")
        self.assertRegex(c, r"\.tag\{[^}]*white-space:nowrap")
        self.assertRegex(c, r"\.seg span\{[^}]*white-space:nowrap", "«Sistema / Chiaro / Scuro» non si spezzano")
        self.assertIn(".tag.wrap{white-space:normal", c)

    def test_nome_della_riga_non_rigido(self):
        # .li .k con flex:none schiacciava la colonna di destra fino a spezzare le parole
        c = leggi("static", "style.css")
        self.assertIn(".li .k{flex:0 1 auto", c)
        self.assertNotRegex(c, r"\.li \.k\{flex:none")

    def test_interruttori_e_pulsanti_piccoli(self):
        c = leggi("static", "style.css")
        self.assertIn(".li .v:has(>input.sw){flex:none}", c)
        self.assertIn(".li>button.small,.li>form>button.small{flex:none;white-space:nowrap}", c)


class BarraDelleSchede(unittest.TestCase):
    def test_sfumature_e_aggancio(self):
        c = leggi("static", "style.css")
        self.assertIn("nav.tabs{scroll-snap-type:x proximity}", c)
        for k in ("nav.tabs.fade-r", "nav.tabs.fade-l", "nav.tabs.fade-l.fade-r"):
            self.assertIn(k + "{", c)

    def test_script_non_centra_piu_la_scheda(self):
        j = leggi("static", "base.js")
        self.assertIn("fade-l", j)
        self.assertIn("fade-r", j)
        self.assertIn("n.scrollLeft = x - pad", j, "si parte dalla prima scheda da cui quella attiva è tutta visibile")


class AltrePagine(unittest.TestCase):
    def test_calendario(self):
        s = leggi("templates", "calendar.html")
        self.assertIn('<select id="tzsel" class="tzsel">', s)
        c = leggi("static", "style.css")
        self.assertIn(".tzsel{max-width:100%;flex:1 1 100%}", c)
        self.assertIn(".fc .fc-header-toolbar{flex-wrap:wrap", c)

    def test_foto_vuote_su_tutta_la_riga(self):
        self.assertIn('<p class="mut" style="grid-column:1/-1">', leggi("templates", "photos.html"))

    def test_viaggi_etichetta_che_va_a_capo(self):
        self.assertIn('class="tag warn wrap"', leggi("templates", "_admin_sections.html"))


if __name__ == "__main__":
    unittest.main()
