#!/usr/bin/env bash
# Charles V2 — backup diário (roda no nó de storage como root, via charles-backup.timer).
#
# 1. Traz as cópias do banco do Charles Core para uma pasta NOVA e confere: a cópia terminou bem, há
#    uma cópia, ela é recente e o SQLite está íntegro. De onde vêm:
#      - 3 aparelhos: do backend, por rsync via SSH com chave restrita (BACKEND_HOST no backup.env);
#      - máquina principal: de uma pasta local (LOCAL_DB_DIR no backup.env), sem rede nem SSH.
# 2. Envia tudo para o repositório restic (criptografado, deduplicado) no disco de backup.
# 3. Verifica o repositório e, SÓ se o backup foi completo, aplica a retenção.
#
# POLÍTICA (o que precisa estar no backup para ele contar como COMPLETO):
#   obrigatório  banco do Charles Core, cópia de até MAX_DB_AGE_HOURS horas, íntegra
#   obrigatório  configurações locais (/etc/charles e a pasta do compose)
#   opcional     /srv/data/drive (se existir)
# Resultado de cada execução:
#   COMPLETO  tudo o que é obrigatório entrou e o restic terminou bem            → sai com 0
#   PARCIAL   o restic gravou, mas faltou algo obrigatório (ou arquivos ilegíveis) → sai com 2
#   FALHOU    o restic não gravou/verificou (nada novo foi guardado)             → sai com 1
# Num PARCIAL, a cópia antiga do banco que estiver no staging NÃO entra no snapshot (não pode se
# passar por atual) e a retenção NÃO roda (os snapshots completos antigos ficam todos guardados).
# Nenhuma execução que falhe apaga snapshot algum.
#
# O resultado vira métrica do Prometheus → o painel mostra "backup em dia / parcial / falhou / atrasado".
set -Eeuo pipefail

# Caminhos substituíveis por variável só para os testes automáticos (scripts/tests/test_backup.py).
BACKUP_ENV=${CHARLES_BACKUP_ENV:-/etc/charles/backup.env}
# shellcheck source=/dev/null
source "$BACKUP_ENV"
: "${COMPOSE_DIR:?}"
export RESTIC_REPOSITORY=${RESTIC_REPOSITORY:-/srv/backup/restic}
export RESTIC_PASSWORD_FILE=${RESTIC_PASSWORD_FILE:-/etc/charles/credentials/restic-password}
STAGING=${STAGING:-/srv/backup/staging}
ETC_DIR=${CHARLES_ETC_DIR:-/etc/charles}
DRIVE_DIR=${CHARLES_DRIVE_DIR:-/srv/data/drive}
METRICS_DIR=${CHARLES_METRICS_DIR:-/var/lib/prometheus/node-exporter}
METRICS=$METRICS_DIR/charles_backup.prom
SSH_KEY=${CHARLES_BACKUP_SSH_KEY:-/root/.ssh/charles-backup_ed25519}
MAX_DB_AGE_HOURS=${MAX_DB_AGE_HOURS:-26} # o Core copia o banco às 03:00; o backup roda às 03:30
START=$(date +%s)
CORE_DIR=$STAGING/charles-core
problems=()

# --------------------------------------------------------------------------- métricas
previous_metric() {
  [[ -f $METRICS ]] || { echo 0; return; }
  awk -v name="$1" '$1 == name {print $2; found=1} END {if (!found) print 0}' "$METRICS"
}

# $1 = complete | partial | failed ; $2 = 1/0 (banco do Core entrou neste snapshot)
write_metrics() {
  local status=$1 core_ok=$2 now success=0 partial=0 last_success last_partial tmp
  [[ -d $METRICS_DIR ]] || return 0
  now=$(date +%s)
  last_success=$(previous_metric charles_backup_last_success_timestamp_seconds)
  last_partial=$(previous_metric charles_backup_last_partial_timestamp_seconds)
  case $status in
    complete) success=1; last_success=$now ;;
    partial) partial=1; last_partial=$now ;;
  esac
  tmp=$(mktemp "$METRICS_DIR/.charles_backup.XXXXXX")
  cat > "$tmp" <<EOF
# HELP charles_backup_last_run_success 1 se a última execução foi um backup COMPLETO.
# TYPE charles_backup_last_run_success gauge
charles_backup_last_run_success $success
# HELP charles_backup_last_run_partial 1 se a última execução gravou um backup PARCIAL (faltou algo obrigatório).
# TYPE charles_backup_last_run_partial gauge
charles_backup_last_run_partial $partial
# HELP charles_backup_last_success_timestamp_seconds Momento do último backup COMPLETO (não muda em parcial/falha).
# TYPE charles_backup_last_success_timestamp_seconds gauge
charles_backup_last_success_timestamp_seconds ${last_success:-0}
# HELP charles_backup_last_partial_timestamp_seconds Momento do último backup parcial.
# TYPE charles_backup_last_partial_timestamp_seconds gauge
charles_backup_last_partial_timestamp_seconds ${last_partial:-0}
# HELP charles_backup_last_run_timestamp_seconds Momento da última execução (qualquer resultado).
# TYPE charles_backup_last_run_timestamp_seconds gauge
charles_backup_last_run_timestamp_seconds $now
# HELP charles_backup_component_ok 1 se o componente entrou íntegro no último snapshot.
# TYPE charles_backup_component_ok gauge
charles_backup_component_ok{component="core_db"} $core_ok
# HELP charles_backup_last_duration_seconds Duração da última execução.
# TYPE charles_backup_last_duration_seconds gauge
charles_backup_last_duration_seconds $(( now - START ))
EOF
  chmod 0644 "$tmp"
  mv "$tmp" "$METRICS"
}

fail() {
  echo "BACKUP FALHOU: $*" >&2
  echo "  Nenhum snapshot antigo foi apagado. Veja: journalctl -u charles-backup" >&2
  write_metrics failed 0
  exit 1
}

# shellcheck disable=SC2329  # chamada pelo trap ERR abaixo
on_error() {
  # Qualquer erro não tratado vira FALHA (nunca "sucesso" por acidente).
  fail "erro inesperado na linha $1"
}
trap 'on_error $LINENO' ERR

# --------------------------------------------------------------------------- banco do Core
# Devolve 0 se a cópia nova do banco está no staging, conferida. Senão registra o motivo e devolve 1.
fetch_core_db() {
  local new=$STAGING/charles-core.new rc=0 newest age result
  rm -rf "$new"
  install -d -m 0700 "$new"
  if [[ -n ${LOCAL_DB_DIR:-} ]]; then
    # Máquina principal: o Core roda NESTA máquina, então as cópias do banco já estão num disco local.
    if [[ ! -d $LOCAL_DB_DIR ]]; then
      problems+=("banco do Core: a pasta $LOCAL_DB_DIR não existe (charles-db-backup.timer rodou?)")
      rm -rf "$new"
      return 1
    fi
    cp -a "$LOCAL_DB_DIR"/. "$new"/ || rc=$?
    if [[ $rc -ne 0 ]]; then
      problems+=("banco do Core: não consegui copiar de $LOCAL_DB_DIR (código $rc)")
      rm -rf "$new"
      return 1
    fi
  else
    if [[ -z ${BACKEND_HOST:-} ]]; then
      problems+=("banco do Core: BACKEND_HOST não configurado em $BACKUP_ENV (nem LOCAL_DB_DIR, no caso da máquina principal)")
      rm -rf "$new"
      return 1
    fi
    if [[ ! -f $SSH_KEY ]]; then
      problems+=("banco do Core: chave SSH $SSH_KEY ausente (o backend ainda não autorizou o storage? veja docs/DEPLOY.md)")
      rm -rf "$new"
      return 1
    fi
    rsync -a \
      -e "ssh -i $SSH_KEY -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15" \
      "charles-backup@${BACKEND_HOST}:./" "$new/" || rc=$?
    if [[ $rc -ne 0 ]]; then
      problems+=("banco do Core: rsync com o backend ($BACKEND_HOST) falhou (código $rc: backend desligado, rede ou chave)")
      rm -rf "$new"
      return 1
    fi
  fi
  newest=$(find "$new" -maxdepth 1 -type f -name 'charles-*.db' -printf '%T@ %p\n' | sort -n | tail -n1 | cut -d' ' -f2-)
  if [[ -z $newest ]]; then
    problems+=("banco do Core: o backend não tem nenhuma cópia (charles-db-backup.timer rodou?)")
    rm -rf "$new"
    return 1
  fi
  age=$(( ( $(date +%s) - $(stat -c %Y "$newest") ) / 3600 ))
  if [[ $age -ge $MAX_DB_AGE_HOURS ]]; then
    problems+=("banco do Core: a cópia mais nova tem ${age} h (máximo ${MAX_DB_AGE_HOURS} h): o backup do backend parou?")
    rm -rf "$new"
    return 1
  fi
  result=$(sqlite3 -readonly "$newest" 'PRAGMA integrity_check;' 2>&1) || result="erro ao abrir: $result"
  if [[ $result != ok ]]; then
    problems+=("banco do Core: $(basename "$newest") não passou na verificação de integridade (${result%%$'\n'*})")
    rm -rf "$new"
    return 1
  fi
  if ! sqlite3 -readonly "$newest" 'SELECT count(*) FROM schema_migrations;' >/dev/null 2>&1; then
    problems+=("banco do Core: $(basename "$newest") não parece ser um banco do Charles")
    rm -rf "$new"
    return 1
  fi
  # Troca a pasta antiga pela nova só agora, com tudo conferido.
  rm -rf "$CORE_DIR.old"
  if [[ -d $CORE_DIR ]]; then mv "$CORE_DIR" "$CORE_DIR.old"; fi
  mv "$new" "$CORE_DIR"
  rm -rf "$CORE_DIR.old"
  echo "  ok: $(basename "$newest") (${age} h, integridade ok)"
  return 0
}

# --------------------------------------------------------------------------- execução
install -d -m 0700 "$STAGING"
core_ok=0
echo "[1/3] banco do Charles Core (backend)"
if fetch_core_db; then core_ok=1; fi
for dir in "$COMPOSE_DIR" "$ETC_DIR"; do
  [[ -d $dir ]] || problems+=("configurações: $dir não existe")
done

paths=("$STAGING" "$COMPOSE_DIR" "$ETC_DIR")
[[ -d $DRIVE_DIR ]] && paths+=("$DRIVE_DIR")
excludes=(--exclude "$STAGING/charles-core.new" --exclude "$STAGING/charles-core.old")
if [[ $core_ok -eq 0 ]]; then
  # A cópia que ficou de uma execução anterior não pode entrar como se fosse de hoje.
  excludes+=(--exclude "$CORE_DIR")
fi
kind=complete
if ((${#problems[@]})); then kind=partial; fi

echo "[2/3] restic backup ($kind)"
rc=0
restic backup --quiet --tag charles --tag "$kind" --one-file-system "${excludes[@]}" "${paths[@]}" || rc=$?
case $rc in
  0) ;;
  3)
    # O restic gravou o snapshot, mas não conseguiu ler alguns arquivos.
    problems+=("restic: alguns arquivos não puderam ser lidos (snapshot incompleto)")
    kind=partial
    ;;
  *) fail "restic backup terminou com código $rc (repositório, senha ou disco de backup)" ;;
esac

echo "[3/3] verificação e retenção"
rc=0
restic check --quiet || rc=$?
[[ $rc -eq 0 ]] || fail "restic check encontrou problemas no repositório (código $rc)"
if [[ $kind == complete ]]; then
  rc=0
  restic forget --quiet --tag charles,complete --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune || rc=$?
  # Snapshots parciais antigos (de noites com problema) saem depois de 14 dias.
  [[ $rc -ne 0 ]] || restic forget --quiet --tag charles,partial --keep-within 14d --prune || rc=$?
  [[ $rc -eq 0 ]] || fail "restic forget terminou com código $rc"
else
  echo "  retenção NÃO aplicada (backup parcial): os snapshots completos antigos ficam guardados"
fi

duration=$(( $(date +%s) - START ))
if [[ $kind == complete ]]; then
  write_metrics complete "$core_ok"
  echo "BACKUP COMPLETO em ${duration} s"
  exit 0
fi
write_metrics partial "$core_ok"
echo "BACKUP PARCIAL em ${duration} s — o snapshot foi gravado, mas faltou:" >&2
printf '  - %s\n' "${problems[@]}" >&2
exit 2
