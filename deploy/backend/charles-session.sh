#!/usr/bin/env bash
# Mantém o Claude Code sempre aberto dentro do tmux "charles".
# Se ele fechar, reabre continuando a última conversa (claude --continue).
set -u

cd "${HOME}/workspace" 2>/dev/null || cd "${HOME}" || exit 1
export PATH="${HOME}/.local/bin:${PATH}"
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
