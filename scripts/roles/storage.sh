#!/usr/bin/env bash
# Mini PC: Prometheus (métricas), Gitea (git), Caddy (HTTPS) em Docker + backup com restic.
# shellcheck disable=SC2154  # variáveis CHARLES_* vêm de load_cluster_env

STORAGE_DIR=$OPT/storage
PROM_DATA=/var/lib/charles-storage/prometheus
GITEA_DATA=/srv/data/gitea
IMG_GITEA=gitea/gitea:1.24-rootless

# Hash das configs montadas como arquivo nos containers (para saber se precisam reiniciar).
storage_config_hash() {
  cat "$STORAGE_DIR/Caddyfile" "$STORAGE_DIR/blackbox.yml" "$STORAGE_DIR/prometheus/prometheus.yml" \
    "$STORAGE_DIR"/prometheus/rules/*.yml "$STORAGE_DIR/secrets/prometheus-auth.caddy" 2>/dev/null | sha256sum
}

storage_setup() {
  check_disks
  install_docker
  step "Pacotes de backup"
  apt_install restic apache2-utils sqlite3
  ok "restic e htpasswd instalados"

  step "Arquivos do stack em $STORAGE_DIR"
  local before after
  before=$(storage_config_hash)
  install -d -m 0755 "$STORAGE_DIR" "$STORAGE_DIR/prometheus" "$STORAGE_DIR/prometheus/rules" "$STORAGE_DIR/pki"
  install -d -m 0700 "$STORAGE_DIR/secrets"
  put "$REPO_ROOT/deploy/storage/compose.yaml" "$STORAGE_DIR/compose.yaml"
  put "$REPO_ROOT/deploy/storage/Caddyfile" "$STORAGE_DIR/Caddyfile"
  put "$REPO_ROOT/deploy/storage/blackbox.yml" "$STORAGE_DIR/blackbox.yml"
  put "$REPO_ROOT/deploy/storage/rules/charles.rules.yml" "$STORAGE_DIR/prometheus/rules/charles.rules.yml"
  render "$REPO_ROOT/deploy/storage/prometheus.yml.tmpl" "$STORAGE_DIR/prometheus/prometheus.yml" 0644
  cat > "$STORAGE_DIR/.env" <<EOF
CHARLES_GIT_DOMAIN=$CHARLES_GIT_DOMAIN
CHARLES_STORAGE_DOMAIN=$CHARLES_STORAGE_DOMAIN
CHARLES_STORAGE_IP=$CHARLES_STORAGE_IP
CHARLES_BACKEND_IP=$CHARLES_BACKEND_IP
CHARLES_PROMETHEUS_DATA=$PROM_DATA
CHARLES_GITEA_DATA=$GITEA_DATA
EOF
  install -d -m 0750 -o 65534 -g 65534 "$PROM_DATA"
  install -d -m 0750 -o 1000 -g 1000 "$GITEA_DATA" "$GITEA_DATA/data" "$GITEA_DATA/config"
  ok "configuração gerada"

  storage_secrets

  after=$(storage_config_hash)

  step "Subindo Caddy, Prometheus, blackbox e Gitea"
  docker compose --project-directory "$STORAGE_DIR" pull -q
  docker compose --project-directory "$STORAGE_DIR" up -d --remove-orphans
  # O Docker monta ARQUIVOS pelo inode: um arquivo reescrito (install/render) não aparece no
  # container até ele reiniciar. Sem isto, rodar o bootstrap de novo não aplicaria config nova.
  if [[ $before != "$after" ]]; then
    docker compose --project-directory "$STORAGE_DIR" restart caddy prometheus blackbox
    ok "configuração nova aplicada (Caddy, Prometheus e blackbox reiniciados)"
  fi
  export_storage_ca
  setup_backup
}

check_disks() {
  step "SSDs montados"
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
    die "monte os SSDs antes (docs/DEPLOY.md, seção 'Discos do mini PC').
       Formatar disco APAGA os dados — por isso o script não faz isso sozinho."
  fi
  if mountpoint -q /srv/data && mountpoint -q /srv/backup &&
    [[ $(findmnt -no SOURCE /srv/data) == "$(findmnt -no SOURCE /srv/backup)" ]]; then
    die "/srv/data e /srv/backup estão no MESMO disco — backup no mesmo disco não protege contra falha do disco"
  fi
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
  local s
  if [[ ! -s $STORAGE_DIR/secrets/gitea_secret_key ]]; then
    docker run --rm --entrypoint gitea "$IMG_GITEA" generate secret SECRET_KEY > "$STORAGE_DIR/secrets/gitea_secret_key"
    docker run --rm --entrypoint gitea "$IMG_GITEA" generate secret INTERNAL_TOKEN > "$STORAGE_DIR/secrets/gitea_internal_token"
    ok "chaves internas do Gitea geradas"
  fi
  for s in gitea_secret_key gitea_internal_token; do
    chown 1000:1000 "$STORAGE_DIR/secrets/$s"
    chmod 0400 "$STORAGE_DIR/secrets/$s"
  done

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
  if [[ ! -f /root/.ssh/charles-backup_ed25519 ]]; then
    install -d -m 0700 /root/.ssh
    ssh-keygen -q -t ed25519 -N "" -C "charles-backup@$(hostname)" -f /root/.ssh/charles-backup_ed25519
    ok "chave SSH do backup criada"
  fi
  install -m 0644 /root/.ssh/charles-backup_ed25519.pub "$STORAGE_DIR/pki/backup-pubkey.pub"
  cat > "$ETC/backup.env" <<EOF
BACKEND_HOST=$CHARLES_BACKEND_IP
COMPOSE_DIR=$STORAGE_DIR
GITEA_DATA=$GITEA_DATA
EOF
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

  2. Crie seu usuário no Gitea e o token de leitura para o painel:
       cd $STORAGE_DIR
       sudo docker compose exec gitea gitea admin user create --admin --username ${CHARLES_ADMIN_USER} \\
            --email ${CHARLES_ADMIN_USER}@${CHARLES_DOMAIN} --random-password --must-change-password
       sudo docker compose exec gitea gitea admin user generate-access-token --username ${CHARLES_ADMIN_USER} \\
            --token-name charles-core --scopes read:repository,read:user --raw
     (no backend: sudo charles-secret gitea-token e descomente [gitea] no core.toml)

  3. Ao instalar o backend, use a chave do backup (copie pelo seu PC):
       scp -3 ${CHARLES_ADMIN_USER}@${CHARLES_STORAGE_IP}:$STORAGE_DIR/pki/backup-pubkey.pub ${CHARLES_ADMIN_USER}@${CHARLES_BACKEND_IP}:~/
       (no backend) sudo ./scripts/bootstrap.sh backend --backup-pubkey ~/backup-pubkey.pub

  4. Segredos que o backend vai pedir:
       sudo cat $CREDS/prometheus-password
       sudo cat $CREDS/agent-key

  Certificado do storage (SHA-256): $fp
  Gitea: https://${CHARLES_GIT_DOMAIN}
EOF
}
