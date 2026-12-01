#!/usr/bin/env bash
# Valida as configs do nó de storage com os binários OFICIAIS (via Docker), sem instalar nada:
#   - prometheus.yml gerado a partir do cluster.env.example E do cluster.principal.env.example
#     (promtool check config)
#   - regras de alerta (promtool check rules) e os testes das regras (promtool test rules)
#   - config do blackbox_exporter (--config.check)
#   - compose.yaml (docker compose config)
#   - Caddyfile do Pi Backend (caddy validate, com a mesma imagem do Caddy do storage)
# Uso: scripts/dev/check-deploy.sh   (ou: make deploy-check)
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

PROM_IMG=$(awk '/image: prom\/prometheus:/ {print $2}' deploy/storage/compose.yaml)
BB_IMG=$(awk '/image: prom\/blackbox-exporter:/ {print $2}' deploy/storage/compose.yaml)
CADDY_IMG=$(awk '/image: caddy:/ {print $2}' deploy/storage/compose.yaml)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# shellcheck source=scripts/lib.sh
source scripts/lib.sh
load_cluster_env deploy/cluster.env.example
python3 - deploy/storage/prometheus.yml.tmpl > "$work/prometheus.yml" <<'PY'
import os, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
print(re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: os.environ[m.group(1)], text))
PY
mkdir -p "$work/rules"
cp deploy/storage/rules/charles.rules.yml "$work/rules/"
chmod -R a+rX "$work"

# O mesmo template, na topologia da máquina principal (T110): só a máquina e o Display como nós.
# Ambiente limpo (env -i): as variáveis do exemplo de 3 aparelhos, já exportadas acima, não podem vazar.
# shellcheck disable=SC2016  # o script entre aspas simples é de propósito: expande dentro do bash -c
env -i PATH="$PATH" WORK="$work" bash -c '
  set -Eeuo pipefail
  source scripts/lib.sh
  load_cluster_env deploy/cluster.principal.env.example
  python3 - deploy/storage/prometheus.yml.tmpl > "$WORK/prometheus-principal.yml" <<"PY"
import os, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
print(re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: os.environ[m.group(1)], text))
PY
'
chmod -R a+rX "$work"

promtool() { docker run --rm -v "$work:/w:ro" -v "$PWD/deploy/storage/rules:/r:ro" --entrypoint promtool "$PROM_IMG" "$@"; }

echo "==> prometheus.yml ($PROM_IMG)"
promtool check config --syntax-only /w/prometheus.yml
echo "==> prometheus.yml da máquina principal"
promtool check config --syntax-only /w/prometheus-principal.yml
echo "==> regras de alerta"
promtool check rules /r/charles.rules.yml
echo "==> testes das regras (internet, backup e discos)"
docker run --rm -v "$PWD/deploy/storage/rules:/r:ro" -w /r/tests --entrypoint promtool "$PROM_IMG" test rules internet_test.yml backup_test.yml disks_test.yml
echo "==> blackbox.yml ($BB_IMG)"
docker run --rm -v "$PWD/deploy/storage/blackbox.yml:/c.yml:ro" "$BB_IMG" --config.file=/c.yml --config.check
echo "==> compose.yaml (3 aparelhos e máquina principal: sem o Caddy do storage)"
cp deploy/storage/compose.yaml "$work/compose.yaml"
printf 'CHARLES_STORAGE_DOMAIN=storage.exemplo\nCHARLES_STORAGE_IP=192.168.1.12\nCHARLES_BACKEND_IP=192.168.1.10\n' > "$work/.env"
docker compose --project-directory "$work" -f "$work/compose.yaml" config --quiet
docker compose --project-directory "$work" -f "$work/compose.yaml" config --quiet prometheus blackbox
echo "==> Caddyfile do backend ($CADDY_IMG)"
docker run --rm -v "$PWD/deploy/backend/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -e CHARLES_DOMAIN=charles.home.arpa -e CHARLES_BACKEND_IP=192.168.1.10 \
  "$CADDY_IMG" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
echo "OK: configs do nó de storage (e da máquina principal) e Caddyfile do backend válidos"
