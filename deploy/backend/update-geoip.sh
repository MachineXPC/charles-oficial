#!/usr/bin/env bash
# Baixa as bases gratuitas DB-IP Lite (cidade e ASN, licença CC BY 4.0) do mês.
# A consulta de IPs acontece offline no Pi: nada sobre suas conexões sai da rede.
set -Eeuo pipefail

DEST=/var/lib/charles/geoip
OWNER=charles-core
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

install -d -m 0750 -o "$OWNER" -g "$OWNER" "$DEST"
updated=0
for kind in city asn; do
  for month in "$(date +%Y-%m)" "$(date -d 'last month' +%Y-%m)"; do
    url="https://download.db-ip.com/free/dbip-${kind}-lite-${month}.mmdb.gz"
    if curl -fsSL --proto '=https' --tlsv1.2 --max-time 600 -o "$tmp/${kind}.gz" "$url"; then
      gunzip -t "$tmp/${kind}.gz"
      gunzip -c "$tmp/${kind}.gz" > "$tmp/${kind}.mmdb"
      # Todo arquivo MaxMind DB termina com o marcador de metadados "MaxMind.com".
      if ! tail -c 200000 "$tmp/${kind}.mmdb" | grep -aq "MaxMind.com"; then
        echo "arquivo baixado não parece uma base .mmdb: $url" >&2
        exit 1
      fi
      install -m 0640 -o "$OWNER" -g "$OWNER" "$tmp/${kind}.mmdb" "$DEST/dbip-${kind}-lite.mmdb"
      echo "base ${kind} atualizada (${month})"
      updated=1
      break
    fi
  done
done

if [[ $updated -eq 1 ]]; then
  systemctl try-restart charles-core.service
fi
