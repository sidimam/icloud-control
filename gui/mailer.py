"""Invio di email (3.41.0): avvisi automatici anche per posta, oltre che su Telegram.

Il server si configura con le variabili del template (di solito da un --env-file in /boot/config/secrets, mai nel template):
SMTP_HOST, SMTP_PORT (587), SMTP_SECURITY (starttls | ssl | none), SMTP_USER, SMTP_PASSWORD, SMTP_FROM («Nome <indirizzo>»).
Con SMTP_HOST o SMTP_FROM vuoti l'invio è spento; i destinatari si scelgono nella scheda Amministrazione › Notifiche.
Per iCloud: smtp.mail.me.com, 587, starttls, l'Apple ID come utente, una password specifica per le app, un mittente del
dominio personalizzato o un alias dell'account."""
import os, re, smtplib, ssl, threading
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

ADDR = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def conf():
    e = os.environ.get
    return {"host": e("SMTP_HOST", "").strip(), "port": int(e("SMTP_PORT", "587") or 587),
            "security": (e("SMTP_SECURITY", "starttls").strip().lower() or "starttls"),
            "user": e("SMTP_USER", "").strip(), "password": e("SMTP_PASSWORD", ""), "from": e("SMTP_FROM", "").strip()}


def ready(c=None):
    c = c or conf()
    return bool(c["host"] and parseaddr(c["from"])[1])


def parse_recipients(text):
    """«a@x.it, b@y.it» → (validi, non validi). Separatori: virgola, punto e virgola, spazi, a capo."""
    ok, bad = [], []
    for t in re.split(r"[,;\s]+", text or ""):
        if not t: continue
        (ok if ADDR.match(t) else bad).append(t)
    return list(dict.fromkeys(ok)), bad


def build(c, to, subject, body):
    m = EmailMessage()
    m["From"] = c["from"]; m["To"] = ", ".join(to); m["Subject"] = subject
    m["Date"] = formatdate(localtime=True); m["Message-ID"] = make_msgid(domain=parseaddr(c["from"])[1].split("@")[-1] or None)
    m["Auto-Submitted"] = "auto-generated"   # avviso automatico: i risponditori automatici non rispondono
    m.set_content(body)
    return m


def send(to, subject, body, c=None, timeout=30):
    """Manda subito; solleva l'eccezione di smtplib se il server rifiuta (per la prova dalla GUI)."""
    c = c or conf()
    if not ready(c): raise RuntimeError("SMTP non configurato (SMTP_HOST e SMTP_FROM)")
    to = [t for t in to if ADDR.match(t)]
    if not to: raise ValueError("nessun destinatario valido")
    msg = build(c, to, subject, body)
    if c["security"] == "ssl":
        s = smtplib.SMTP_SSL(c["host"], c["port"], timeout=timeout, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(c["host"], c["port"], timeout=timeout)
    with s:
        if c["security"] == "starttls": s.starttls(context=ssl.create_default_context())
        if c["user"]: s.login(c["user"], c["password"])
        s.send_message(msg)
    return len(to)


def send_bg(to, subject, body, log=None):
    """Per gli avvisi: in un thread, così un server lento non blocca il giro dell'autoheal; gli errori finiscono nel log."""
    def run():
        try: send(to, subject, body)
        except Exception as e:  # noqa: BLE001 - un avviso non deve mai far cadere il chiamante
            if log: log(f"email non inviata a {', '.join(to)}: {type(e).__name__} {str(e)[:200]}")
    t = threading.Thread(target=run, daemon=True); t.start(); return t


def subject_for(text, prefix="iCloud Control"):
    """Oggetto dalla prima riga dell'avviso, senza il prefisso di Telegram e accorciato."""
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    first = re.sub(r"^ICLOUD:\s*", "", first).strip()
    if len(first) > 90: first = first[:89].rstrip() + "…"
    return f"{prefix}: {first}" if first else prefix
