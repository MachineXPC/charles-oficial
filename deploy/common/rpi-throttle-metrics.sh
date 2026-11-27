#!/bin/sh
# Exporta para o Prometheus o estado de energia/temperatura do Raspberry Pi
# (vcgencmd get_throttled). Subtensão é a causa nº 1 de travamentos em Pi:
# fonte fraca ou cabo USB ruim. O painel acende um alerta quando acontece.
set -eu

OUT_DIR=/var/lib/prometheus/node-exporter
command -v vcgencmd >/dev/null 2>&1 || exit 0
[ -d "$OUT_DIR" ] || exit 0

raw=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
case "$raw" in
  0x[0-9a-fA-F]*) ;;
  *) echo "resposta inesperada do vcgencmd: $raw" >&2; exit 1 ;;
esac
value=$((raw))

tmp=$(mktemp "$OUT_DIR/.rpi.XXXXXX")
{
  echo "# HELP rpi_throttled Estado reportado por vcgencmd get_throttled (1 = ativo)."
  echo "# TYPE rpi_throttled gauge"
  for pair in 0:under_voltage_now 1:freq_capped_now 2:throttled_now 3:soft_temp_limit_now \
              16:under_voltage_occurred 17:freq_capped_occurred 18:throttled_occurred 19:soft_temp_limit_occurred; do
    bit=${pair%%:*}
    name=${pair#*:}
    echo "rpi_throttled{flag=\"$name\"} $(( (value >> bit) & 1 ))"
  done
} > "$tmp"
chmod 0644 "$tmp"
mv "$tmp" "$OUT_DIR/rpi.prom"
