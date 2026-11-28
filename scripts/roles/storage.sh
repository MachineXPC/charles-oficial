#!/usr/bin/env bash
# Nó de storage: Prometheus (métricas), blackbox (internet) e Caddy (HTTPS) em Docker + backup com restic.
# Na topologia de 3 aparelhos roda num Raspberry Pi 3B (1 GB), Wyse 3040 (2 GB) ou mini PC x86; na topologia
# principal, estas mesmas funções rodam no T110 II (scripts/roles/principal.sh). Limites e retenção: cluster.env.
# shellcheck disable=SC2154  # variáveis CHARLES_* vêm de load_cluster_env

STORAGE_DIR=$OPT/storage

# Hash das configs montadas como arquivo nos containers (para saber se precisam reiniciar).
storage_config_hash() {
  cat "$STORAGE_DIR/Caddyfile" "$STORAGE_DIR/blackbox.yml" "$STORAGE_DIR/prometheus/prometheus.yml" \
    "$STORAGE_DIR"/prometheus/rules/*.yml "$STORAGE_DIR/secrets/prometheus-auth.caddy" 2>/dev/null | sha256sum
}

# Containers do stack. Na máquina principal o Caddy do storage NÃO sobe: a porta 443 é do Caddy do
# painel (nativo), e o Core fala com o Prometheus direto em 127.0.0.1.
storage_services() {
  if is_principal; then
    echo "prometheus blackbox"
  else
    echo "caddy prometheus blackbox"
  fi
}

storage_setup() {
  check_disks
  install_docker
  storage_packages
  storage_stack
}

storage_packages() {
  step "Pacotes de backup"
  if is_principal; then
    apt_install restic sqlite3
    ok "restic instalado"
  else
    apt_install restic apache2-utils sqlite3
    ok "restic e htpasswd instalados"
  fi
}

storage_stack() {
  step "Arquivos do stack em $STORAGE_DIR"
  local before after services
  # shellcheck disable=SC2207  # lista de nomes de serviço simples, sem espaços nem curingas
  services=($(storage_services))
  before=$(storage_config_hash)
  install -d -m 0755 "$STORAGE_DIR" "$STORAGE_DIR/prometheus" "$STORAGE_DIR/prometheus/rules" "$STORAGE_DIR/pki"
  install -d -m 0700 "$STORAGE_DIR/secrets"
  put "$REPO_ROOT/deploy/storage/compose.yaml" "$STORAGE_DIR/compose.yaml"
  if ! is_principal; then
    put "$REPO_ROOT/deploy/storage/Caddyfile" "$STORAGE_DIR/Caddyfile"
  fi
  put "$REPO_ROOT/deploy/storage/blackbox.yml" "$STORAGE_DIR/blackbox.yml"
  put "$REPO_ROOT/deploy/storage/rules/charles.rules.yml" "$STORAGE_DIR/prometheus/rules/charles.rules.yml"
  render "$REPO_ROOT/deploy/storage/prometheus.yml.tmpl" "$STORAGE_DIR/prometheus/prometheus.yml" 0644
  cat > "$STORAGE_DIR/.env" <<EOF
CHARLES_STORAGE_DOMAIN=$CHARLES_STORAGE_DOMAIN
CHARLES_STORAGE_IP=$CHARLES_STORAGE_IP
CHARLES_BACKEND_IP=$CHARLES_BACKEND_IP
CHARLES_PROM_DATA=$CHARLES_PROM_DATA
CHARLES_PROM_RETENTION_TIME=$CHARLES_PROM_RETENTION_TIME
CHARLES_PROM_RETENTION_SIZE=$CHARLES_PROM_RETENTION_SIZE
CHARLES_MEM_PROMETHEUS=$CHARLES_MEM_PROMETHEUS
CHARLES_MEM_CADDY=$CHARLES_MEM_CADDY
CHARLES_MEM_BLACKBOX=$CHARLES_MEM_BLACKBOX
CHARLES_GOMEMLIMIT_PROMETHEUS=$(gomemlimit "$CHARLES_MEM_PROMETHEUS")
CHARLES_GOMEMLIMIT_CADDY=$(gomemlimit "$CHARLES_MEM_CADDY")
CHARLES_GOMEMLIMIT_BLACKBOX=$(gomemlimit "$CHARLES_MEM_BLACKBOX")
EOF
  # Os dados do Prometheus ficam no disco de dados (checado em check_disks), nunca no SD/sistema.
  if [[ $CHARLES_PROM_DATA != /srv/data/* ]]; then
    warn "CHARLES_PROM_DATA=$CHARLES_PROM_DATA está fora de /srv/data: num Pi isso pode ser o cartão SD"
  fi
  install -d -m 0750 -o 65534 -g 65534 "$CHARLES_PROM_DATA"
  ok "configuração gerada"

  storage_secrets

  after=$(storage_config_hash)

  step "Subindo ${services[*]}"
  docker compose --project-directory "$STORAGE_DIR" pull -q "${services[@]}"
  docker compose --project-directory "$STORAGE_DIR" up -d --remove-orphans "${services[@]}"
  # O Docker monta ARQUIVOS pelo inode: um arquivo reescrito (install/render) não aparece no
  # container até ele reiniciar. Sem isto, rodar o bootstrap de novo não aplicaria config nova.
  if [[ $before != "$after" ]]; then
    docker compose --project-directory "$STORAGE_DIR" restart "${services[@]}"
    ok "configuração nova aplicada (${services[*]} reiniciados)"
  fi
  if ! is_principal; then
    export_storage_ca
  fi
  setup_backup
}

check_disks() {
  step "Discos de dados e backup montados"
  local mp missing=0
  for mp in /srv/data /srv/backup; do
    if mountpoint -q "$mp"; then
      ok "$mp → $(findmnt -no SOURCE "$mp") ($(df -h --output=size "$mp" | tail -1 | tr -d ' '))"
    else
      warn "$mp não é um ponto de montagem"
      missing=1
    fi
  done
  if [[ $missing -eq 1 && $ALLOW_UNMOUNTED -ne 1 ]]; then
    die "monte os discos antes (docs/DEPLOY.md, seção 'Discos do nó de storage').
       Formatar disco APAGA os dados — por isso o script não faz isso sozinho."
  fi
  # Compara o DISCO físico, não só a partição: /dev/sda1 e /dev/sda2 são o mesmo disco.
  if mountpoint -q /srv/data && mountpoint -q /srv/backup &&
    [[ $(disk_of /srv/data) == "$(disk_of /srv/backup)" ]]; then
    die "/srv/data e /srv/backup estão no MESMO disco ($(disk_of /srv/data)) — backup no mesmo disco não protege contra falha do disco"
  fi
}

# Disco físico de um ponto de montagem (ex.: /srv/data em /dev/sda1 → sda).
disk_of() {
  local src parent
  src=$(findmnt -no SOURCE "$1")
  parent=$(lsblk -no PKNAME "$src" 2>/dev/null | head -n1)
  parent=${parent:-$src}
  echo "${parent#/dev/}"
}

install_docker() {
  step "Docker (repositório oficial, com assinatura GPG)"
  if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL --proto '=https' https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian %s stable\n' \
      "$(dpkg --print-architecture)" "$OS_CODENAME" > /etc/apt/sources.list.d/docker.list
    apt-get update -qq
    apt_install docker-ce docker-ce-cli containerd.io docker-compose-plugin
  fi
  install -d -m 0755 /etc/docker
  if [[ ! -f /etc/docker/daemon.json ]]; then
    cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "journald",
  "live-restore": true,
  "no-new-privileges": true,
  "userland-proxy": false,
  "icc": false
}
EOF
    systemctl restart docker
  fi
  systemctl enable --now docker >/dev/null 2>&1
  ok "$(docker --version)"
}

storage_secrets() {
  step "Segredos do storage"
  install -d -m 0750 "$CREDS"
  if is_principal; then
    # Sem Caddy do storage não há senha do Prometheus: ele só escuta em 127.0.0.1.
    ensure_secret "$CREDS/restic-password" root:root 0600
    return
  fi
  ensure_secret "$CREDS/prometheus-password" root:root 0600
  if [[ ! -s $STORAGE_DIR/secrets/prometheus-auth.caddy ]] ||
    [[ $CREDS/prometheus-password -nt $STORAGE_DIR/secrets/prometheus-auth.caddy ]]; then
    local hash
    # A senha vai pela entrada padrão (não aparece na lista de processos).
    hash=$(tr -d '\n' < "$CREDS/prometheus-password" | htpasswd -niB -C 12 charles-core | cut -d: -f2-)
    [[ $hash == \$2* ]] || die "falha ao gerar o hash da senha do Prometheus"
    (umask 077 && printf 'basic_auth {\n\tcharles-core %s\n}\n' "$hash" > "$STORAGE_DIR/secrets/prometheus-auth.caddy")
    ok "senha do Prometheus protegida com bcrypt"
  fi

  ensure_secret "$CREDS/restic-password" root:root 0600
}

export_storage_ca() {
  local root=/data/caddy/pki/authorities/local/root.crt
  for _ in $(seq 1 30); do
    if docker compose --project-directory "$STORAGE_DIR" cp "caddy:$root" "$STORAGE_DIR/pki/storage-root.crt" >/dev/null 2>&1; then
      chmod 0644 "$STORAGE_DIR/pki/storage-root.crt"
      ok "certificado raiz do storage: $STORAGE_DIR/pki/storage-root.crt"
      return
    fi
    sleep 2
  done
  warn "o Caddy ainda não gerou o certificado raiz; veja: docker compose --project-directory $STORAGE_DIR logs caddy"
}

setup_backup() {
  step "Backup (restic no SSD de backup)"
  export RESTIC_REPOSITORY=/srv/backup/restic
  export RESTIC_PASSWORD_FILE=$CREDS/restic-password
  if [[ ! -f $RESTIC_REPOSITORY/config ]]; then
    install -d -m 0700 "$RESTIC_REPOSITORY"
    restic init --quiet
    ok "repositório restic criado (criptografado)"
  fi
  if is_principal; then
    # O Core roda nesta máquina: o backup lê as cópias do banco direto do disco, sem SSH nem rsync.
    cat > "$ETC/backup.env" <<EOF
LOCAL_DB_DIR=/var/backups/charles
COMPOSE_DIR=$STORAGE_DIR
EOF
  else
    if [[ ! -f /root/.ssh/charles-backup_ed25519 ]]; then
      install -d -m 0700 /root/.ssh
      ssh-keygen -q -t ed25519 -N "" -C "charles-backup@$(hostname)" -f /root/.ssh/charles-backup_ed25519
      ok "chave SSH do backup criada"
    fi
    install -m 0644 /root/.ssh/charles-backup_ed25519.pub "$STORAGE_DIR/pki/backup-pubkey.pub"
    cat > "$ETC/backup.env" <<EOF
BACKEND_HOST=$CHARLES_BACKEND_IP
COMPOSE_DIR=$STORAGE_DIR
EOF
  fi
  put "$REPO_ROOT/deploy/storage/charles-backup.sh" "$OPT/bin/charles-backup" 0755
  put "$REPO_ROOT/deploy/storage/charles-backup.service" /etc/systemd/system/charles-backup.service
  put "$REPO_ROOT/deploy/storage/charles-backup.timer" /etc/systemd/system/charles-backup.timer
  systemctl daemon-reload
  systemctl enable --now charles-backup.timer >/dev/null 2>&1
  ok "backup diário às 03:30 (7 diários, 4 semanais, 6 mensais)"
}

storage_summary() {
  local fp="(ainda não gerado)"
  [[ -f $STORAGE_DIR/pki/storage-root.crt ]] && fp=$(fingerprint "$STORAGE_DIR/pki/storage-root.crt")
  step "Storage pronto. Próximos passos"
  cat <<EOF
  1. GUARDE FORA DESTE COMPUTADOR a senha do backup (sem ela o backup é ilegível):
       sudo cat $CREDS/restic-password

  2. Ao instalar o backend, use a chave do backup (copie pelo seu PC):
       scp -3 ${CHARLES_ADMIN_USER}@${CHARLES_STORAGE_IP}:$STORAGE_DIR/pki/backup-pubkey.pub ${CHARLES_ADMIN_USER}@${CHARLES_BACKEND_IP}:~/
       (no backend) sudo ./scripts/bootstrap.sh backend --backup-pubkey ~/backup-pubkey.pub

  3. Segredos que o backend vai pedir:
       sudo cat $CREDS/prometheus-password
       sudo cat $CREDS/sonda-key

  Certificado do storage (SHA-256): $fp
  Prometheus: retenção ${CHARLES_PROM_RETENTION_TIME} / ${CHARLES_PROM_RETENTION_SIZE}, dados em ${CHARLES_PROM_DATA}
  Tetos de memória: Prometheus ${CHARLES_MEM_PROMETHEUS}, Caddy ${CHARLES_MEM_CADDY}, blackbox ${CHARLES_MEM_BLACKBOX}
     (pontos de partida para 1 GB de RAM; confira com: sudo docker stats --no-stream)
EOF
}
