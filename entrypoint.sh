#!/bin/bash
# Avvia bot Telegram e GUI; se uno dei due muore, il container esce e Docker lo riavvia.
set -u
mkdir -p "${APP_DIR:-/app}/state"
[ -f "${APP_DIR:-/app}/config.json" ] || cp /opt/dispatcher/gui/config.example.json "${APP_DIR:-/app}/config.json"
bash /opt/dispatcher/bot.sh & BOT=$!
# 3.53.0: gunicorn (un processo, più thread) invece del server di sviluppo di Flask; GUI_DEV_SERVER=1 torna a quello vecchio
if [ "${GUI_DEV_SERVER:-0}" = "1" ]; then python3 /opt/dispatcher/gui/app.py & GUI=$!
else gunicorn -c /opt/dispatcher/gui/gunicorn.conf.py app:app & GUI=$!; fi
wait -n $BOT $GUI; echo "un processo è terminato, esco"; kill $BOT $GUI 2>/dev/null; exit 1
