#!/usr/bin/env bash
# Charles V1 — backup diário (roda no nó de storage como root, via charles-backup.timer).
#
# 1. Puxa as cópias do banco do Charles Core do backend (rsync via SSH com chave restrita)
# 2. Envia tudo para o repositório restic (criptografado, deduplicado) no disco de backup
# 3. Aplica a retenção (7 diários, 4 semanais, 6 mensais) e verifica a integridade
#
# O resultado vira métrica do Prometheus → o HUD mostra "backup em dia/atrasado/falhou".
set -Eeuo pipefail

# shellcheck source=/dev/null
source /etc/charles/backup.env
: "${COMPOSE_DIR:?}"
export RESTIC_REPOSITORY=${RESTIC_REPOSITORY:-/srv/backup/restic}
export RESTIC_PASSWORD_FILE=${RESTIC_PASSWORD_FILE:-/etc/charles/credentials/restic-password}
STAGING=${STAGING:-/srv/backup/staging}
METRICS_DIR=/var/lib/prometheus/node-exporter
METRICS=$METRICS_DIR/charles_backup.prom
SSH_KEY=/root/.ssh/charles-backup_ed25519
START=$(date +%s)

write_metrics() {
  local ok=$1 last=0
  [[ -d $METRICS_DIR ]] || return 0
  if [[ -f $METRICS ]]; then
    last=$(awk '/^charles_backup_last_success_timestamp_seconds /{print $2}' "$METRICS")
  fi
  if [[ $ok -eq 1 ]]; then last=$(date +%s); fi
  local tmp
  tmp=$(mktemp "$METRICS_DIR/.charles_backup.XXXXXX")
  cat > "$tmp" <<EOF
# HELP charles_backup_last_run_success 1 se a última execução do backup terminou bem.
# TYPE charles_backup_last_run_success gauge
charles_backup_last_run_success $ok
# HELP charles_backup_last_success_timestamp_seconds Momento do último backup com sucesso.
# TYPE charles_backup_last_success_timestamp_seconds gauge
charles_backup_last_success_timestamp_seconds ${last:-0}
# HELP charles_backup_last_duration_seconds Duração da última execução.
# TYPE charles_backup_last_duration_seconds gauge
charles_backup_last_duration_seconds $(( $(date +%s) - START ))
EOF
  chmod 0644 "$tmp"
  mv "$tmp" "$METRICS"
}

on_error() {
  echo "BACKUP FALHOU na linha $1" >&2
  write_metrics 0
}
trap 'on_error $LINENO' ERR

install -d -m 0700 "$STAGING" "$STAGING/charles-core"

echo "[1/3] banco do Charles Core (backend)"
if [[ -n ${BACKEND_HOST:-} && -f $SSH_KEY ]]; then
  rsync -a --delete \
    -e "ssh -i $SSH_KEY -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15" \
    "charles-backup@${BACKEND_HOST}:./" "$STAGING/charles-core/"
else
  echo "  pulado: chave do backup ainda não autorizada no backend (veja docs/DEPLOY.md)"
fi

echo "[2/3] restic backup"
paths=("$STAGING" "$COMPOSE_DIR" /etc/charles)
[[ -d /srv/data/drive ]] && paths+=(/srv/data/drive)
restic backup --quiet --tag charles --one-file-system "${paths[@]}"

echo "[3/3] retenção e verificação"
restic forget --quiet --tag charles --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
restic check --quiet

write_metrics 1
echo "backup concluído em $(( $(date +%s) - START )) s"
