"""Lettura del QR di ritiro dalle immagini allegate alle email (Poste: qrcode.bmp con un codice univoco; InPost:
qrcode.png con «P|<cellulare>|<PIN>»), per mettere in Wallet lo STESSO QR che il punto di ritiro scansiona.

Usa la libreria di zbar (`libzbar.so.0`, pacchetto Alpine `zbar`) via ctypes, passandole i pixel in scala di grigi: lo
`zbarimg` di Alpine apre le immagini con ImageMagick, che lì non ha i moduli per BMP e PNG. BMP e PNG si decodificano qui con
la sola libreria standard. Senza libzbar decode() ritorna "" e Wallet mostra il PIN nelle note.
"""
import ctypes, ctypes.util, struct, zlib

_LIB = {"lib": None, "tried": False}
MAX_SIDE = 4000


def _zbar():
    if not _LIB["tried"]:
        _LIB["tried"] = True
        for name in (ctypes.util.find_library("zbar"), "libzbar.so.0", "libzbar.0.dylib"):
            if not name:
                continue
            try:
                lib = ctypes.CDLL(name)
            except OSError:
                continue
            lib.zbar_image_scanner_create.restype = ctypes.c_void_p
            lib.zbar_image_create.restype = ctypes.c_void_p
            lib.zbar_image_first_symbol.restype = ctypes.c_void_p
            lib.zbar_image_first_symbol.argtypes = [ctypes.c_void_p]
            lib.zbar_symbol_next.restype = ctypes.c_void_p
            lib.zbar_symbol_next.argtypes = [ctypes.c_void_p]
            lib.zbar_symbol_get_data.restype = ctypes.c_void_p
            lib.zbar_symbol_get_data.argtypes = [ctypes.c_void_p]
            lib.zbar_symbol_get_data_length.restype = ctypes.c_uint
            lib.zbar_symbol_get_data_length.argtypes = [ctypes.c_void_p]
            lib.zbar_symbol_get_type.argtypes = [ctypes.c_void_p]
            for f in ("zbar_image_scanner_set_config",):
                getattr(lib, f).argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            lib.zbar_image_set_format.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            lib.zbar_image_set_size.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
            lib.zbar_image_set_data.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
            lib.zbar_scan_image.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            lib.zbar_image_destroy.argtypes = [ctypes.c_void_p]
            lib.zbar_image_scanner_destroy.argtypes = [ctypes.c_void_p]
            _LIB["lib"] = lib
            break
    return _LIB["lib"]


def available():
    return _zbar() is not None


# ---- immagini → scala di grigi (larghezza, altezza, byte)
def _gray(r, g, b):
    return (r * 77 + g * 150 + b * 29) >> 8


def bmp_gray(b):
    if b[:2] != b"BM":
        raise ValueError("non è un BMP")
    off, hsz = struct.unpack_from("<I", b, 10)[0], struct.unpack_from("<I", b, 14)[0]
    w, h = struct.unpack_from("<ii", b, 18)
    bpp, comp = struct.unpack_from("<H", b, 28)[0], struct.unpack_from("<I", b, 30)[0]
    if comp not in (0, 3) or bpp not in (1, 4, 8, 24, 32) or not (0 < w <= MAX_SIDE and 0 < abs(h) <= MAX_SIDE):
        raise ValueError("BMP non gestito")
    ncol = struct.unpack_from("<I", b, 46)[0] or (1 << bpp if bpp <= 8 else 0)
    pal = [_gray(b[14 + hsz + 4 * i + 2], b[14 + hsz + 4 * i + 1], b[14 + hsz + 4 * i]) for i in range(ncol)] if bpp <= 8 else []
    stride = ((w * bpp + 31) // 32) * 4
    rows = []
    for y in range(abs(h)):
        r = b[off + y * stride: off + (y + 1) * stride]
        if bpp == 24:
            px = bytes(_gray(r[3 * x + 2], r[3 * x + 1], r[3 * x]) for x in range(w))
        elif bpp == 32:
            px = bytes(_gray(r[4 * x + 2], r[4 * x + 1], r[4 * x]) for x in range(w))
        else:
            px = bytearray()
            for x in range(w):
                bit = x * bpp
                v = (r[bit // 8] >> (8 - bpp - bit % 8)) & ((1 << bpp) - 1)
                px.append(pal[v] if v < len(pal) else 0)
            px = bytes(px)
        rows.append(px)
    if h > 0:
        rows.reverse()   # BMP dal basso verso l'alto
    return w, abs(h), b"".join(rows)


def png_gray(b):
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("non è un PNG")
    i, idat, pal, trns = 8, [], [], b""
    w = h = depth = ctype = 0
    while i < len(b):
        n, t = struct.unpack_from(">I4s", b, i)
        d = b[i + 8:i + 8 + n]
        i += 12 + n
        if t == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", d)
            if inter or not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
                raise ValueError("PNG non gestito")
        elif t == b"PLTE":
            pal = [_gray(d[j], d[j + 1], d[j + 2]) for j in range(0, len(d) - 2, 3)]
        elif t == b"tRNS":
            trns = d
        elif t == b"IDAT":
            idat.append(d)
        elif t == b"IEND":
            break
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if not ch or depth not in ((1, 2, 4, 8) if ctype in (0, 3) else (8,)):
        raise ValueError("PNG non gestito")
    raw = zlib.decompressobj().decompress(b"".join(idat), w * h * ch + h + 16)
    bpp = max(1, ch * depth // 8)
    stride = (w * ch * depth + 7) // 8
    prev, out, p = bytearray(stride), bytearray(), 0
    for _ in range(h):
        f, line = raw[p], bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            c = prev[x - bpp] if x >= bpp else 0
            up = prev[x]
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + up) & 255
            elif f == 3:
                line[x] = (line[x] + ((a + up) >> 1)) & 255
            elif f == 4:
                pa, pb, pc = abs(up - c), abs(a - c), abs(a + up - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else up if pb <= pc else c)) & 255
        prev = line
        for x in range(w):
            if ctype in (0, 3) and depth < 8:
                bit = x * depth
                v = (line[bit // 8] >> (8 - depth - bit % 8)) & ((1 << depth) - 1)
                g = pal[v] if ctype == 3 and v < len(pal) else v * 255 // ((1 << depth) - 1)
            elif ctype == 0:
                g = line[x]
            elif ctype == 3:
                g = pal[line[x]] if line[x] < len(pal) else 0
                if trns and line[x] < len(trns) and trns[line[x]] < 128:
                    g = 255   # trasparente su bianco
            elif ctype == 4:
                g = line[2 * x] if line[2 * x + 1] >= 128 else 255
            else:
                q = x * ch
                g = _gray(line[q], line[q + 1], line[q + 2])
                if ch == 4 and line[q + 3] < 128:
                    g = 255
            out.append(g)
    return w, h, bytes(out)


def decode(data, ctype="image/png"):
    """Testo del primo QR nell'immagine, "" se non c'è o se manca libzbar."""
    lib = _zbar()
    if not data or lib is None or len(data) > 2 * 1024 * 1024:
        return ""
    try:
        w, h, px = bmp_gray(data) if data[:2] == b"BM" else png_gray(data)
    except (ValueError, struct.error, zlib.error, IndexError):
        return ""
    scanner = lib.zbar_image_scanner_create()
    img = lib.zbar_image_create()
    try:
        lib.zbar_image_scanner_set_config(scanner, 0, 0, 1)           # tutti i simboli…
        lib.zbar_image_set_format(img, struct.unpack("<I", b"Y800")[0])  # …su pixel grigi a 8 bit
        lib.zbar_image_set_size(img, w, h)
        buf = ctypes.create_string_buffer(px, len(px))
        lib.zbar_image_set_data(img, buf, len(px), None)
        if lib.zbar_scan_image(scanner, img) <= 0:
            return ""
        sym = lib.zbar_image_first_symbol(img)
        while sym:
            if lib.zbar_symbol_get_type(sym) == 64:   # ZBAR_QRCODE
                n = lib.zbar_symbol_get_data_length(sym)
                return ctypes.string_at(lib.zbar_symbol_get_data(sym), n).decode("utf-8", "replace")[:400]
            sym = lib.zbar_symbol_next(sym)
        return ""
    finally:
        lib.zbar_image_destroy(img)
        lib.zbar_image_scanner_destroy(scanner)
