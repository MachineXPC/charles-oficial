#!/usr/bin/env bash
# Mantém o Claude Code sempre aberto dentro do tmux "charles".
# Se ele fechar, reabre continuando a última conversa (claude --continue).
set -u

cd "${HOME}/workspace" 2>/dev/null || cd "${HOME}" || exit 1
export PATH="${HOME}/.local/bin:${PATH}"
# Teto do "heap" do JavaScript (Node/V8) em 384 MB: num Pi de 1 GB, deixa o processo coletar lixo
# mais cedo em vez de crescer até o MemoryMax do systemd. PRECISA DE TESTE com o Claude Code real:
# - se ficar baixo demais, o Claude fecha com "JavaScript heap out of memory" (aí suba para 448/512);
# - a versão do instalador oficial (curl … install.sh) é um executável próprio, que pode não usar o
#   Node/V8 — nesse caso esta variável é simplesmente ignorada. Vale para a versão instalada via npm.
export NODE_OPTIONS="--max-old-space-size=384"
trap 'echo' INT

while true; do
  if command -v claude >/dev/null 2>&1; then
    claude --continue || claude
    echo
    echo "[Charles] O Claude foi encerrado. Reabrindo em 5 s…"
  else
    echo "[Charles] O Claude Code ainda não está instalado para o usuário $(id -un)."
    echo "          Instale (como $(id -un)): curl -fsSL https://claude.ai/install.sh | bash"
    echo "          Depois faça login uma vez com: claude"
  fi
  sleep 5
done
