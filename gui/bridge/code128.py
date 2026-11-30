"""Code 128 (set B) senza librerie: lettura del codice a barre che Amazon mette nell'indirizzo dell'immagine e disegno in SVG
per la scheda Spedizioni (Wallet lo disegna da sé con format «code128»). Verificato con libzbar sui codici veri (30/11/2026)."""

# larghezze barra/spazio dei simboli 0..106 (106 = Stop, 7 elementi), tabella standard ISO/IEC 15417
PATTERNS = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 "
    "123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 "
    "232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 "
    "313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 "
    "111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 "
    "114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112").split()
START_B, STOP = 104, 106


def checksum(text):
    return (START_B + sum(i * (ord(c) - 32) for i, c in enumerate(text, 1))) % 103


def from_font_hex(hexdata):
    """Testo dai caratteri del font Code 128 in esadecimale (0xCC = Start B, dati, controllo, 0xCE = Stop); "" se non torna."""
    try:
        b = bytes.fromhex(hexdata)
    except ValueError:
        return ""
    if len(b) < 4 or b[0] != 0xCC or b[-1] != 0xCE or any(c < 32 or c > 126 for c in b[1:-2]):
        return ""
    text = b[1:-2].decode("ascii")
    chk = b[-2] - 32 if b[-2] < 127 else b[-2] - 100
    return text if checksum(text) == chk else ""


def widths(text):
    if not text or any(not 32 <= ord(c) <= 126 for c in text):
        raise ValueError("Code 128 B: solo ASCII stampabile")
    codes = [START_B] + [ord(c) - 32 for c in text] + [checksum(text), STOP]
    return "".join(PATTERNS[c] for c in codes)


def svg(text, module=2, height=70, quiet=10):
    """SVG del codice a barre (barre nere su bianco, margini di quiete di `quiet` moduli)."""
    x, rects = quiet * module, []
    for i, w in enumerate(widths(text)):
        w = int(w) * module
        if i % 2 == 0:
            rects.append(f'<rect x="{x}" y="0" width="{w}" height="{height}"/>')
        x += w
    total = x + quiet * module
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="{height}" viewBox="0 0 {total} {height}">'
            f'<rect width="{total}" height="{height}" fill="#fff"/><g fill="#000">{"".join(rects)}</g></svg>')
