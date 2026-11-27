.DEFAULT_GOAL := help
PY := .venv/bin/python
BIN := .venv/bin
SHELL_SCRIPTS := scripts/*.sh scripts/roles/*.sh scripts/dev/*.sh deploy/backend/*.sh \
	deploy/storage/charles-backup.sh deploy/display/kiosk.sh

.PHONY: help dev lint fmt typecheck test shellcheck deploy-check check demo hud-smoke bancada-smoke lock

help: ## mostra os comandos
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  make %-11s %s\n", $$1, $$2}'

dev: ## cria .venv com o Core, o MCP e as ferramentas
	python3 -m venv .venv
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q --require-hashes -r core/requirements.lock
	$(BIN)/pip install -q --require-hashes -r mcp/requirements.lock
	$(BIN)/pip install -q --no-deps -e core -e mcp
	$(BIN)/pip install -q -r requirements-dev.txt

lint: ## ruff (estilo + regras de segurança)
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

fmt: ## formata o código
	$(BIN)/ruff format .
	$(BIN)/ruff check --fix .

typecheck: ## mypy em modo estrito
	$(BIN)/mypy core/src mcp/src sonda/charles_sonda.py scripts/agentes/charles_hook.py

test: ## testes automatizados
	$(BIN)/pytest

shellcheck: ## análise dos scripts de shell
	$(BIN)/shellcheck -x -P SCRIPTDIR -s bash $(SHELL_SCRIPTS)
	$(BIN)/shellcheck -s sh deploy/common/rpi-throttle-metrics.sh deploy/display/xinitrc

deploy-check: ## valida prometheus/regras/blackbox/compose com os binários oficiais (precisa de Docker)
	scripts/dev/check-deploy.sh

check: lint typecheck test shellcheck ## tudo que o CI roda (sem Docker)

demo: ## sobe o modo demonstração em http://127.0.0.1:8700
	./scripts/dev/run-demo.sh

hud-smoke: ## testa o HUD no Chromium (com o demo rodando)
	node scripts/dev/hud_smoke.cjs http://127.0.0.1:8700 "$${CHARLES_DEMO_PASSWORD:?defina CHARLES_DEMO_PASSWORD}" .dev/screens

bancada-smoke: ## testa a bancada no Chromium (com o demo rodando)
	node scripts/dev/bancada_smoke.cjs http://127.0.0.1:8700 "$${CHARLES_DEMO_PASSWORD:?defina CHARLES_DEMO_PASSWORD}" .dev/screens

lock: ## regenera os requirements.lock (com hashes, para ARM64 e x86)
	$(BIN)/pip install -q uv
	$(BIN)/uv pip compile core/pyproject.toml --universal --python-version 3.11 --generate-hashes --no-header -q -o core/requirements.lock
	$(BIN)/uv pip compile mcp/pyproject.toml --universal --python-version 3.11 --generate-hashes --no-header -q -o mcp/requirements.lock
