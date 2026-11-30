"""PNG minimi generati in codice (logo del PoC): niente asset copiati da terzi, niente librerie grafiche."""
import struct, zlib


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def box_logo(size, bg=(0, 122, 255), fg=(255, 255, 255)):
    """Quadrato colorato con un pacco stilizzato (rettangolo + nastro). RGBA, angoli arrotondati."""
    r = size * 0.22
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # angoli arrotondati
            cx = min(max(x, r), size - 1 - r); cy = min(max(y, r), size - 1 - r)
            inside = (x - cx) ** 2 + (y - cy) ** 2 <= r * r
            if not inside:
                row += bytes((0, 0, 0, 0)); continue
            u, v = x / size, y / size
            parcel = 0.25 <= u <= 0.75 and 0.30 <= v <= 0.72
            ribbon = parcel and (0.47 <= u <= 0.53 or 0.30 <= v <= 0.40)
            c = bg if not parcel else (fg if not ribbon else bg)
            row += bytes((*c, 255))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", raw) + _chunk(b"IEND", b"")


def logo_set(name, base=60, **kw):
    """{nome.png, nome@2x.png, nome@3x.png} come nelle immagini dei pass/ordini Apple."""
    return {f"{name}.png": box_logo(base, **kw), f"{name}@2x.png": box_logo(base * 2, **kw), f"{name}@3x.png": box_logo(base * 3, **kw)}
