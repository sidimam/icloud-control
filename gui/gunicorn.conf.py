"""3.53.0: gunicorn al posto del server di sviluppo di Flask (punto A3 dell'audit, passo 1 del piano «root, socket, mount»).

Un solo processo con più thread: l'app tiene in memoria cache e stato (log dei container, campioni del riavvio automatico,
avvisi, lavori del file manager) e con più processi se li dividerebbe. I lavori in background partono una volta sola, nel
processo che serve le pagine (post_worker_init)."""
import os

bind = "0.0.0.0:" + os.environ.get("GUI_PORT", "8787")
workers = 1
worker_class = "gthread"
threads = int(os.environ.get("GUI_THREADS", "32"))
# le pagine che fanno docker exec possono metterci decine di secondi; con gthread il timeout riguarda il processo, non la pagina
timeout = 300
graceful_timeout = 10
keepalive = 5
chdir = os.path.dirname(os.path.abspath(__file__))
# X-Forwarded-Proto (https da Cloudflare) si crede solo dai proxy di casa: cloudflared e gli altri container (172.16.0.0/12)
forwarded_allow_ips = os.environ.get("TRUSTED_PROXIES", "172.16.0.0/12,127.0.0.1")
accesslog = "-"
access_log_format = '%(h)s - - %(t)s "%(r)s" %(s)s %(b)s'
errorlog = "-"
loglevel = "warning"
# niente intestazioni da richieste troppo grandi (moduli normali e caricamenti nel file manager non ci arrivano)
limit_request_line = 8190
limit_request_fields = 200


def post_worker_init(worker):
    import app
    app.start_background()
