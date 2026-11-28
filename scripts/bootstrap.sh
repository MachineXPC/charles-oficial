#!/usr/bin/env bash
# Charles V2 — instalação de um nó.
#
# Máquina principal (CHARLES_TOPOLOGY=principal, ex.: Dell T110 II) — backend + storage + agentes + editor:
#   sudo ./scripts/bootstrap.sh principal  # a máquina x86 (rode este primeiro)
#   sudo ./scripts/bootstrap.sh display --backend-ca /caminho/backend-root.crt
#   sudo ./scripts/bootstrap.sh sentinela --backend-ca /caminho/backend-root.crt   # (opcional) o Pi que vigia o T110
#
# Três aparelhos (CHARLES_TOPOLOGY=tres-nos, o padrão):
#   sudo ./scripts/bootstrap.sh storage    # nó de storage (rode este primeiro)
#   sudo ./scripts/bootstrap.sh backend    # Pi Backend
#   sudo ./scripts/bootstrap.sh display --backend-ca /caminho/backend-root.crt
#
# Pode ser rodado de novo quando quiser (atualiza o código e reaplica o hardening).
# Leia docs/DEPLOY.md antes: ele explica cada etapa e o que fazer entre os nós.
set -Eeuo pipefail

# shellcheck source=scripts/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# shellcheck source=scripts/roles/common.sh
source "$REPO_ROOT/scripts/roles/common.sh"

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
  cat <<'EOF'
Opções:
  --cluster ARQUIVO        caminho do cluster.env (padrão: deploy/cluster.env)
  --backend-ca ARQUIVO     (display, sentinela) certificado raiz do Caddy do painel
  --backup-pubkey ARQUIVO  (backend) chave pública SSH que o storage usa para puxar o backup
  --install-claude         (backend, principal) instala o Claude Code (usuário "charles" e, no principal, "agentes")
  --install-editor         (principal) instala o code-server (editor da bancada) para o usuário "agentes"
  --allow-unmounted        (storage) permite seguir sem os SSDs montados (só para testes)
  --force-firewall         ativa o firewall mesmo com sua sessão SSH vindo de fora da LAN
EOF
}

ROLE=${1:-}
[[ $ROLE =~ ^(principal|sentinela|backend|display|storage)$ ]] || { usage; exit 2; }
shift

CLUSTER_FILE=$REPO_ROOT/deploy/cluster.env
BACKEND_CA=""
BACKUP_PUBKEY=""
INSTALL_CLAUDE=0
INSTALL_EDITOR=0
ALLOW_UNMOUNTED=0
FORCE_FIREWALL=0
# As opções são lidas pelos scripts em scripts/roles/ (carregados mais adiante).
# shellcheck disable=SC2034
while [[ $# -gt 0 ]]; do
  case $1 in
    --cluster) CLUSTER_FILE=$2; shift 2 ;;
    --backend-ca) BACKEND_CA=$2; shift 2 ;;
    --backup-pubkey) BACKUP_PUBKEY=$2; shift 2 ;;
    --install-claude) INSTALL_CLAUDE=1; shift ;;
    --install-editor) INSTALL_EDITOR=1; shift ;;
    --allow-unmounted) ALLOW_UNMOUNTED=1; shift ;;
    --force-firewall) FORCE_FIREWALL=1; shift ;;
    -h | --help) usage; exit 0 ;;
    *) die "opção desconhecida: $1" ;;
  esac
done

require_root
require_debian
load_cluster_env "$CLUSTER_FILE"

check_role_topology "$ROLE"

# shellcheck source=/dev/null
source "$REPO_ROOT/scripts/roles/$ROLE.sh"

step "Charles V2 — instalando o nó '$ROLE' em $(hostname) ($PRETTY_NAME)"
common_setup "$ROLE"
"${ROLE}_setup"
"${ROLE}_summary"
common_summary
