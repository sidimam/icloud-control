"""Lingua, tema e icone della GUI (dalla 3.2).

Lingua e tema: nel profilo di chi è entrato (campi "lang", "theme"), altrimenti nel cookie, altrimenti italiano e tema di sistema.
I testi sono scritti in italiano nel codice e nei template (`_("…")`); EN traduce in inglese, con gli stessi segnaposto {a0}, {a1}…
Le icone sono disegni SVG propri nello stile dei simboli Apple (tratto arrotondato, colore del testo).
"""
from flask import g, request, session
from markupsafe import Markup, escape
import accounts
from i18n_en import EN

LANGS = {"it": "Italiano", "en": "English"}
THEMES = ("system", "light", "dark")


def _profile():
    n = session.get("user")
    return accounts.peek(n) if n else None


def _lang_theme():
    """(lingua, tema) di chi chiede la pagina, calcolati una volta per richiesta. 3.65.0: prima ogni testo `_()` rileggeva
    il profilo (un os.stat di profiles.json): ~15.000 volte e 0,4 s per la pagina Contatti. Si ricalcola se il profilo
    viene salvato durante la stessa richiesta (accounts.GEN)."""
    hit = g.get("_ui_lt")
    if hit and hit[0] == accounts.GEN[0] and hit[1] == session.get("user"):
        return hit[2]
    p = _profile() or {}
    l = p.get("lang") or request.cookies.get("icloudcontrol_lang") or request.cookies.get("lang") or "it"
    t = p.get("theme") or request.cookies.get("icloudcontrol_theme") or request.cookies.get("theme") or "system"
    v = (l if l in LANGS else "it", t if t in THEMES else "system")
    g._ui_lt = (accounts.GEN[0], session.get("user"), v)
    return v


def current_lang():
    try:
        return _lang_theme()[0]
    except RuntimeError:   # fuori da una richiesta (lavori in background)
        return "it"


def current_theme():
    try:
        return _lang_theme()[1]
    except RuntimeError:
        return "system"


def _(s, **kw):
    t = EN.get(s, s) if current_lang() == "en" else s
    return t.format(**kw) if kw else t


_P = {
    # 3.65.0: meteo, pulizia e chiudi (prima emoji nelle pagine)
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "cloudsun": '<path d="M9 5.5V4M4.2 7.2l-1-1M3 11.5H1.6M13.8 7.2l1-1"/><path d="M5.6 13a4 4 0 0 1 7.6-3.2"/><path d="M9 20h8.5a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.6.6A3.2 3.2 0 0 0 9 20z"/>',
    "rain": '<path d="M7 15h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 6.3 4.4 4.4 0 0 0 7 15z"/><path d="M8 18l-1 2.5M12 18l-1 2.5M16 18l-1 2.5"/>',
    "snow": '<path d="M7 15h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 6.3 4.4 4.4 0 0 0 7 15z"/><path d="M8 18.5v.01M12 18.5v.01M16 18.5v.01M10 21v.01M14 21v.01"/>',
    "storm": '<path d="M7 15h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 6.3 4.4 4.4 0 0 0 7 15z"/><path d="M12.5 15l-2 3.5h3l-2 3.5"/>',
    "fog": '<path d="M7 13h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 4.3 4.4 4.4 0 0 0 7 13z"/><path d="M4 17h16M6 20.5h12"/>',
    "wind": '<path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7"/>',
    "drop": '<path d="M12 3.5s-5.5 6-5.5 10a5.5 5.5 0 0 0 11 0c0-4-5.5-10-5.5-10z"/>',
    "sunrise": '<path d="M4 18h16M7 18a5 5 0 0 1 10 0M12 4v5M9.5 6.5 12 4l2.5 2.5M4.9 11.9l1.4 1.4M19.1 11.9l-1.4 1.4"/>',
    "clip": '<path d="M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>',
    "chev-l": '<path d="M15 5.5L8.5 12 15 18.5"/>',
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4"/>',
    "xmark": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "sparkles": '<path d="M10 3.5l1.6 4.4L16 9.5l-4.4 1.6L10 15.5l-1.6-4.4L4 9.5l4.4-1.6z"/><path d="M18 14l.8 2.2L21 17l-2.2.8L18 20l-.8-2.2L15 17l2.2-.8z"/>',
    "users": '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.8-3.2 3-5 5.5-5s4.7 1.8 5.5 5"/><circle cx="17" cy="9" r="2.5"/><path d="M15.6 14.2c2.3.1 4.1 1.7 4.9 4.8"/>',
    "plus": '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    "person": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="10" r="3"/><path d="M6.6 18.2c1.2-2.2 3.1-3.3 5.4-3.3s4.2 1.1 5.4 3.3"/>',
    "gear": '<circle cx="12" cy="12" r="7" stroke-width="3" stroke-dasharray="2.4 2.1"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.8"/>',
    "logout": '<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4"/><path d="M10 16l-4-4 4-4M6 12h10"/>',
    "cloud": '<path d="M7 18h10a4 4 0 0 0 .7-7.94A6 6 0 0 0 6.3 9.3 4.4 4.4 0 0 0 7 18z"/>',
    "folder": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5z"/>',
    "photo": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.6"/><path d="M21 16l-5-5-8 8"/>',
    "restart": '<path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4.5V9h-4.5"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/>',
    "play": '<path d="M8 5.8v12.4c0 .8.9 1.3 1.6.8l9.4-6.2a1 1 0 0 0 0-1.6L9.6 5c-.7-.5-1.6 0-1.6.8z"/>',
    "doc": '<path d="M7 3h7l4 4v12.5A1.5 1.5 0 0 1 16.5 21h-9A1.5 1.5 0 0 1 6 19.5V4.5A1.5 1.5 0 0 1 7.5 3z"/><path d="M14 3v4h4M9.5 12h5M9.5 15.5h5"/>',
    "bell": '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "key": '<circle cx="8" cy="15" r="3.5"/><path d="M10.5 12.5L19 4M16 7l2.5 2.5M13.5 9.5l2 2"/>',
    "lock": '<rect x="5" y="11" width="14" height="9.5" rx="2.2"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/>',
    "shield": '<path d="M12 3l7 2.8v5.4c0 4.4-2.9 7.9-7 9.8-4.1-1.9-7-5.4-7-9.8V5.8z"/><path d="M9 12.2l2.1 2.1L15.3 10"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="3.8" ry="9"/><path d="M3 12h18"/>',
    "theme": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/>',
    "chevron": '<path d="M9 5.5l6.5 6.5L9 18.5"/>',
    "send": '<path d="M20.5 3.5L3.5 10.6l6.2 2.2 2.2 6.2z"/><path d="M9.7 12.8l4.3-4.3"/>',
    "warn": '<path d="M10.3 4.3a2 2 0 0 1 3.4 0l7.6 13.2a2 2 0 0 1-1.7 3H4.4a2 2 0 0 1-1.7-3z"/><path d="M12 9.5v4.5M12 17.2v.1"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7"/>',
    "trash": '<path d="M4.5 7h15M10 4h4M6.5 7l.8 12a2 2 0 0 0 2 1.9h5.4a2 2 0 0 0 2-1.9l.8-12"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "chart": '<path d="M12 3.5a8.5 8.5 0 1 0 8.5 8.5H12z"/><path d="M15 3.8A8.5 8.5 0 0 1 20.2 9H15z"/>',
    "filter": '<path d="M4 6h16M7 12h10M10 18h4"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "table": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 10h17M3.5 14.5h17M9 10v9"/>',
    "cards": '<rect x="3.5" y="4.5" width="7.5" height="15" rx="1.5"/><rect x="13" y="4.5" width="7.5" height="15" rx="1.5"/>',
    "truck": '<path d="M2.5 6.5h11v10h-11z"/><path d="M13.5 9.5h4l3 3.2v3.8h-7"/><circle cx="6.5" cy="17.5" r="1.9"/><circle cx="16.5" cy="17.5" r="1.9"/>',
    "map": '<path d="M9 4.5l-5.5 2v13l5.5-2 6 2 5.5-2v-13l-5.5 2z"/><path d="M9 4.5v13M15 6.5v13"/>',
    "box": '<path d="M12 3l8 4v10l-8 4-8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r=".8"/><circle cx="4.5" cy="12" r=".8"/><circle cx="4.5" cy="18" r=".8"/>',
    "house": '<path d="M3.5 11L12 4l8.5 7"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-5.5h4V20"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 5h3M11 18.5h2"/>',
    "bolt": '<path d="M13 2.5L5 13.5h6l-1 8 8-11h-6z"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    # 3.42.0: gli stessi disegni del Raccoglitore di famiglia (crm/web/static/icons.svg), per avere icone uguali nelle due app
    "note": '<rect x="4.5" y="3.5" width="15" height="17" rx="3"/><path d="M8 8.5h8M8 12h8M8 15.5h5"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 9.8h17M8 3.3v3.4M16 3.3v3.4"/><circle cx="8.2" cy="13.6" r=".7"/><circle cx="12" cy="13.6" r=".7"/><circle cx="15.8" cy="13.6" r=".7"/><circle cx="8.2" cy="17" r=".7"/><circle cx="12" cy="17" r=".7"/>',
    "contacts": '<rect x="4.5" y="3.5" width="15" height="17" rx="3"/><circle cx="12" cy="10" r="2.6"/><path d="M8 17c.8-2 2.2-3 4-3s3.2 1 4 3"/><path d="M2.8 8h1.7M2.8 12h1.7M2.8 16h1.7"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01M12 7.5h4M12 16.5h4"/>',
    "undo": '<path d="M8.5 5.5 4.5 9.5l4 4"/><path d="M4.8 9.5h9a5.5 5.5 0 0 1 0 11h-3"/>',
    "archive": '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1.3"/><path d="M5 9v9.2c0 .7.6 1.3 1.3 1.3h11.4c.7 0 1.3-.6 1.3-1.3V9M10 13h4"/>',
    "mail": '<rect x="3.2" y="5.5" width="17.6" height="13" rx="2.6"/><path d="m4 7 8 6 8-6"/>',
    "sync": '<path d="M19.5 9A7.5 7.5 0 0 0 6 6.6L4.5 8"/><path d="M4.5 4v4h4"/><path d="M4.5 15A7.5 7.5 0 0 0 18 17.4l1.5-1.4"/><path d="M19.5 20v-4h-4"/>',
    "external": '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"/>',   # 3.50.0: apri fuori (Google Drive)
}


def info(text, label=None):
    """Pulsante «i» (3.17): le descrizioni stanno dietro una i e si aprono in un popup (vedi base.html)."""
    from markupsafe import escape
    lab = label or _("Informazioni")
    return Markup(f'<button type="button" class="ibtn" aria-label="{escape(lab)}" title="{escape(lab)}" aria-expanded="false" data-info="{escape(text)}">i</button>')


BELL_WORDS = {"ok": "Tutto in ordine", "warn": "Avviso", "bad": "Errore", "run": "In corso", "wait": "In attesa", "off": "Spento", "pause": "In pausa"}


def stato(level, text="", label=None):
    """Campanella di stato (3.58.0): verde a posto, arancio avviso, rosso errore, blu in corso, grigia in attesa o spenta.
    Si apre come la «i» (stesso popup di base.html) e mostra lo stato e il motivo."""
    from markupsafe import escape
    level = level if level in BELL_WORDS else "wait"
    word = _(BELL_WORDS[level]); lab = f"{label}: {word}" if label else word
    body = word if not text or text == word else f"{word}\n{text}"
    return Markup(f'<button type="button" class="ibtn bbtn lv-{level}" aria-label="{escape(lab)}" title="{escape(lab)}" aria-expanded="false" data-info="{escape(body)}">{icon("bell", 15)}</button>')


# 3.65.0: le icone stanno in un solo file, /icons.svg (un <symbol> per icona, come icons.svg del Raccoglitore), che il
# browser scarica una volta; nella pagina resta un <use>. Prima ogni icona era un disegno intero ripetuto: 1,4 MB su 3,8
# della pagina Contatti. ASSET_V cambia a ogni versione, così il browser non tiene un file vecchio.
ASSET_V = "0"


def sprite():
    """Il file delle icone: tratto arrotondato, colore del testo (currentColor), come i simboli di Apple."""
    sym = "".join(f'<symbol id="{n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
                  f'stroke-linecap="round" stroke-linejoin="round">{d}</symbol>' for n, d in _P.items())
    return f'<svg xmlns="http://www.w3.org/2000/svg">{sym}</svg>'


# emoji del meteo (dati di WeatherKit e Open-Meteo, che restano emoji anche nelle API) → icona a tratto nella pagina
WX_ICONS = {"☀️": "sun", "🥵": "sun", "🌙": "moon", "🌤️": "cloudsun", "⛅": "cloudsun", "🌥️": "cloudsun", "☁️": "cloud",
            "🌫️": "fog", "🍃": "wind", "💨": "wind", "🌬️": "wind", "🌦️": "rain", "🌧️": "rain", "⛈️": "storm", "🌩️": "storm",
            "🌨️": "snow", "❄️": "snow", "🥶": "snow", "🌪️": "wind", "🌀": "wind", "🌡️": "sun"}


def wx_icon(emoji, size=40):
    n = WX_ICONS.get(emoji or "")
    return icon(n, size, f"ic wxi wx-{n}") if n else Markup(escape(emoji or ""))


def icon(name, size=18, cls="ic"):
    if name not in _P:
        return Markup(f'<svg class="{cls}" width="{size}" height="{size}" aria-hidden="true"></svg>')
    return Markup(f'<svg class="{cls}" width="{size}" height="{size}" aria-hidden="true"><use href="/icons.svg?v={ASSET_V}#{name}"/></svg>')
