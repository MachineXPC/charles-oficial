#!/usr/bin/env bash
# Abre o painel do Charles em tela cheia e reabre se o navegador fechar/travar.
set -u

# shellcheck source=/dev/null
[ -f /etc/charles/kiosk.env ] && . /etc/charles/kiosk.env
URL="${CHARLES_URL:-https://charles.home.arpa}"
CA=/usr/local/share/ca-certificates/charles-backend.crt

# Espera o backend responder (até ~2 min) para não abrir numa página de erro após queda de luz.
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 --cacert "$CA" -o /dev/null "$URL/healthz"; then
    break
  fi
  sleep 2
done

BROWSER=$(command -v chromium-browser || command -v chromium)
PROFILE="$HOME/.config/chromium/Default/Preferences"

while true; do
  # Se o Chromium fechou "sem querer" (queda de energia), ele mostraria uma barra de
  # "restaurar páginas" por cima do painel. Isto marca a última saída como normal.
  if [ -f "$PROFILE" ]; then
    sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PROFILE"
  fi
  "$BROWSER" \
    --kiosk "$URL" \
    --lang=pt-BR \
    --noerrdialogs \
    --disable-infobars \
    --no-first-run \
    --disable-session-crashed-bubble \
    --disable-features=Translate,MediaRouter,OptimizationHints \
    --check-for-update-interval=31536000 \
    --password-store=basic \
    --overscroll-history-navigation=0 \
    --disable-pinch \
    --enable-low-end-device-mode \
    --renderer-process-limit=2 \
    --disk-cache-size=33554432
  sleep 3
done
