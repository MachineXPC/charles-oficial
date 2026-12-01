#!/usr/bin/env bash
# Roda o Charles em MODO DEMO no seu PC (Linux/macOS/WSL), sem nenhum Pi:
# dados sintéticos, banco temporário em .dev/ e painel em http://127.0.0.1:8700
#
#   ./scripts/dev/run-demo.sh
set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
CONFIG=core/config/core.demo.toml

if [[ ! -x .venv/bin/python ]]; then
  echo "==> criando ambiente Python em .venv (só na primeira vez)"
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q --require-hashes -r core/requirements.lock
  .venv/bin/pip install -q --no-deps -e core
fi

mkdir -p .dev/credentials
if [[ ! -f .dev/charles-demo.db ]]; then
  echo "==> crie o usuário do painel de demonstração"
  read -rp "    usuário [daniel]: " user
  .venv/bin/charles-admin --config "$CONFIG" user-create "${user:-daniel}"
fi

echo "==> painel em http://127.0.0.1:8700  (Ctrl+C para parar)"
exec .venv/bin/charles-core --config "$CONFIG"
