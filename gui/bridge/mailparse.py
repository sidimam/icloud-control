"""Da un file Maildir a un messaggio normalizzato: mittente, oggetto, data, Message-ID, testo (plain + HTML ripulito), link.

Il testo serve solo ai parser e non viene salvato. Dei link si tengono indirizzo e testo dell'ancora, per scegliere il
link ufficiale del corriere; non vengono mai aperti.
"""
import email, email.policy, email.utils, html, re
from dataclasses import dataclass, field

INVISIBLE = re.compile(r"[​‌‍͏­﻿⁠]|&zwnj;|&nbsp;")


@dataclass
class Msg:
    path: str
    from_addr: str
    from_name: str
    from_domain: str
    subject: str
    date: float
    message_id: str
    text: str
    links: list = field(default_factory=list)   # [(href, testo dell'ancora)]
    images: list = field(default_factory=list)  # immagini allegate: [(nome file, content-type, Content-ID)]
    img_srcs: list = field(default_factory=list)  # indirizzi delle <img> dell'HTML (mai aperti)


def _html_to_text(h):
    links = []
    for href, txt in re.findall(r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', h, re.S | re.I):
        links.append((html.unescape(href).strip(), re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", txt))).strip()))
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", h)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|td)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return s, links


def _junk(p):
    p = p or ""
    return not p.strip() or p.count("&zwnj;") > 20 or len(re.findall(r"[{};]", p)) > max(20, len(p) // 60)


def _clean(s):
    s = INVISIBLE.sub(" ", s or "")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def parse_file(path, max_bytes=3 * 1024 * 1024):
    with open(path, "rb") as f:
        raw = f.read(max_bytes)
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = email.utils.parseaddr(str(msg.get("From") or ""))
    try:
        date = email.utils.parsedate_to_datetime(str(msg.get("Date"))).timestamp()
    except (TypeError, ValueError, IndexError):
        date = 0.0
    plain, htm, links, images, srcs = [], [], [], [], []
    for part in msg.walk():
        ct = part.get_content_type()
        if ct.startswith("image/"):
            images.append((part.get_filename() or "", ct, str(part.get("Content-ID") or "").strip("<> ")))
            continue
        if part.get_filename() or ct not in ("text/plain", "text/html"):
            continue
        try:
            body = part.get_content()
        except Exception:   # charset sconosciuto, parte rotta: si salta
            continue
        if ct == "text/plain":
            plain.append(body)
        else:
            t, l = _html_to_text(body)
            htm.append(t); links += l
            srcs += [html.unescape(u) for u in re.findall(r'<img\b[^>]*?src\s*=\s*["\']([^"\']+)["\']', body, re.I)]
    # alcuni mittenti (inoltri di Vinted, Mango) mettono nel text/plain solo CSS o caratteri invisibili: quella parte si
    # scarta e l'HTML viene prima, altrimenti le frasi utili finiscono oltre le prime migliaia di caratteri
    good = [p for p in plain if not _junk(p)]
    text = _clean("\n".join(htm + good if htm else plain))
    links += [(u, "") for u in re.findall(r"https?://[^\s<>\"')]+", "\n".join(plain + htm))]   # anche gli indirizzi scritti come testo
    subj = _clean(str(msg.get("Subject") or ""))
    mid = str(msg.get("Message-ID") or "").strip() or f"{addr}|{date}|{subj}"
    return Msg(path, addr.lower(), name, addr.rsplit("@", 1)[-1].lower() if "@" in addr else "", subj, date, mid, text, links,
               images, srcs)


def image_part(path, name="", cid=""):
    """Byte e tipo di un'immagine allegata (per il QR di ritiro), cercata per nome file o Content-ID. None se non c'è."""
    with open(path, "rb") as f:
        msg = email.message_from_bytes(f.read(3 * 1024 * 1024), policy=email.policy.default)
    for part in msg.walk():
        if not part.get_content_type().startswith("image/"):
            continue
        if (name and part.get_filename() == name) or (cid and str(part.get("Content-ID") or "").strip("<> ") == cid):
            return part.get_content(), part.get_content_type()
    return None
