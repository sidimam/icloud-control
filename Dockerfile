# iCloud Control (ex icloud-dispatcher): bot Telegram + GUI web per i container iCloud. Immagine: ghcr.io/sidimam/icloud-control.
# 3.44.0: base Alpine fissata per digest (prima docker:cli senza versione) e CLI docker dal pacchetto di Alpine;
# apk upgrade = ultime correzioni di sicurezza a ogni build.
FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc
LABEL org.opencontainers.image.source="https://github.com/sidimam/icloud-control"
RUN apk upgrade --no-cache \
 && apk add --no-cache docker-cli bash curl jq openssl zbar python3 py3-flask py3-gunicorn py3-pip tzdata vips-tools vips-heif vips-poppler ffmpeg exiftool \
 && pip install --no-cache-dir --break-system-packages pyotp==2.12.4 qrcode==8.2 icalendar==7.3.2 recurring-ical-events==3.8.2
# Calendario (FullCalendar, MIT) e mappa (Leaflet, BSD) dentro l'immagine: la GUI non carica script da Internet.
# 3.44.0: ogni file è controllato con lo sha256 di vendor.sha256 (un CDN compromesso non entra nell'immagine).
# FullCalendar resta alla serie 6 (la 7 è riscritta) e markercluster alla 1.5.3 (la 2.0 è un modulo ES per Leaflet 2).
COPY vendor.sha256 /tmp/vendor.sha256
RUN mkdir -p /opt/dispatcher/gui/static/vendor \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/fullcalendar.js https://cdn.jsdelivr.net/npm/fullcalendar@6.1.22/index.global.min.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/fullcalendar-it.js https://cdn.jsdelivr.net/npm/@fullcalendar/core@6.1.22/locales/it.global.min.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/luxon.js https://cdn.jsdelivr.net/npm/luxon@3.7.2/build/global/luxon.min.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/fullcalendar-luxon.js https://cdn.jsdelivr.net/npm/@fullcalendar/luxon3@6.1.22/index.global.min.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/leaflet.js https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/leaflet.css https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/markercluster.js https://cdn.jsdelivr.net/npm/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js \
 && curl -fsSL -o /opt/dispatcher/gui/static/vendor/markercluster.css https://cdn.jsdelivr.net/npm/leaflet.markercluster@1.5.3/dist/MarkerCluster.css \
 && (cd /opt/dispatcher/gui/static/vendor && sha256sum -c /tmp/vendor.sha256) && rm /tmp/vendor.sha256
COPY bot.sh /opt/dispatcher/bot.sh
COPY gui/ /opt/dispatcher/gui/
COPY entrypoint.sh /opt/dispatcher/entrypoint.sh
RUN chmod 755 /opt/dispatcher/bot.sh /opt/dispatcher/entrypoint.sh
ENV TZ=UTC GUI_PORT=8787 APP_DIR=/app
EXPOSE 8787
ENTRYPOINT ["/opt/dispatcher/entrypoint.sh"]
