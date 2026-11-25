#!/usr/bin/env bash
# Valida as configs do mini PC com os binários OFICIAIS (via Docker), sem instalar nada:
#   - prometheus.yml gerado a partir do cluster.env.example (promtool check config)
#   - regras de alerta (promtool check rules) e os testes das regras (promtool test rules)
#   - config do blackbox_exporter (--config.check)
#   - compose.yaml (docker compose config)
# Uso: scripts/dev/check-deploy.sh   (ou: make deploy-check)
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

PROM_IMG=$(awk '/image: prom\/prometheus:/ {print $2}' deploy/storage/compose.yaml)
BB_IMG=$(awk '/image: prom\/blackbox-exporter:/ {print $2}' deploy/storage/compose.yaml)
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

promtool() { docker run --rm -v "$work:/w:ro" -v "$PWD/deploy/storage/rules:/r:ro" --entrypoint promtool "$PROM_IMG" "$@"; }

echo "==> prometheus.yml ($PROM_IMG)"
promtool check config --syntax-only /w/prometheus.yml
echo "==> regras de alerta"
promtool check rules /r/charles.rules.yml
echo "==> testes das regras (cenários de queda de internet)"
docker run --rm -v "$PWD/deploy/storage/rules:/r:ro" -w /r/tests --entrypoint promtool "$PROM_IMG" test rules internet_test.yml
echo "==> blackbox.yml ($BB_IMG)"
docker run --rm -v "$PWD/deploy/storage/blackbox.yml:/c.yml:ro" "$BB_IMG" --config.file=/c.yml --config.check
echo "==> compose.yaml"
cp deploy/storage/compose.yaml "$work/compose.yaml"
printf 'CHARLES_GIT_DOMAIN=git.exemplo\nCHARLES_STORAGE_DOMAIN=storage.exemplo\nCHARLES_STORAGE_IP=192.168.1.12\nCHARLES_BACKEND_IP=192.168.1.10\n' > "$work/.env"
docker compose --project-directory "$work" -f "$work/compose.yaml" config --quiet
echo "OK: configs do mini PC válidas"
