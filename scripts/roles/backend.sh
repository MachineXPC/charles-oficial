#!/usr/bin/env bash
# Pi Backend: Charles Core (API + painel), Caddy (HTTPS), sessão do Claude (tmux + ttyd) e MCP.
# shellcheck disable=SC2154  # variáveis CHARLES_* vêm de load_cluster_env

CADDY_ROOT=/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt

backend_setup() {
  backend_packages
  backend_users
  install_code
  configure_core
  configure_mcp
  configure_backup_account
  install_units
  wait_for_caddy_ca
  update_geoip_once
  maybe_install_claude
}

backend_packages() {
  step "Pacotes do backend"
  apt_install python3-venv tmux ttyd sqlite3 git qrencode libnss3-tools gnupg debian-keyring debian-archive-keyring \
    polkitd
  install_caddy_repo
  apt_install caddy
  ok "python, tmux, ttyd e caddy instalados"
}

backend_users() {
  step "Usuários e grupos (cada serviço com o mínimo de acesso)"
  ensure_assistant_user
  ensure_system_user charles-core /var/lib/charles
  if is_principal; then
    # Só o grupo importa: o banco é copiado para um grupo que o backup (root, na mesma máquina) lê.
    ensure_system_user charles-backup /var/lib/charles-backup
  else
    ensure_system_user charles-backup /var/lib/charles-backup /bin/sh
  fi
  ensure_group charles-term
  usermod -aG charles-term caddy
  ok "charles (Claude) · charles-core (API) · charles-backup (só leitura do backup) · caddy ∈ charles-term"
}

install_caddy_repo() {
  local key=/usr/share/keyrings/caddy-stable-archive-keyring.gpg
  if [[ ! -f /etc/apt/sources.list.d/caddy-stable.list ]]; then
    info "adicionando o repositório oficial do Caddy (versão atual, com assinatura GPG)"
    curl -fsSL --proto '=https' https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor -o "$key"
    curl -fsSL --proto '=https' https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
      > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq
  fi
}

install_code() {
  step "Código do Charles em $OPT"
  install -d -m 0755 "$OPT" "$OPT/bin" "$OPT/src" "$OPT/docs"
  rsync -a --delete --exclude '__pycache__' --exclude 'tests' "$REPO_ROOT/core/" "$OPT/src/core/"
  rsync -a --delete --exclude '__pycache__' --exclude 'tests' "$REPO_ROOT/mcp/" "$OPT/src/mcp/"
  rsync -a --delete "$REPO_ROOT/web/" "$OPT/web/"
  rsync -a --delete "$REPO_ROOT/docs/" "$OPT/docs/" 2>/dev/null || true
  chown -R root:root "$OPT"
  chmod -R u=rwX,go=rX "$OPT"

  info "ambiente Python do Core (dependências com hash verificado)…"
  [[ -x $OPT/core/venv/bin/python ]] || python3 -m venv "$OPT/core/venv"
  "$OPT/core/venv/bin/pip" install -q --upgrade pip
  "$OPT/core/venv/bin/pip" install -q --require-hashes -r "$OPT/src/core/requirements.lock"
  "$OPT/core/venv/bin/pip" install -q --no-deps --force-reinstall "$OPT/src/core"
  info "ambiente Python do MCP…"
  [[ -x $OPT/mcp/venv/bin/python ]] || python3 -m venv "$OPT/mcp/venv"
  "$OPT/mcp/venv/bin/pip" install -q --upgrade pip
  "$OPT/mcp/venv/bin/pip" install -q --require-hashes -r "$OPT/src/mcp/requirements.lock"
  "$OPT/mcp/venv/bin/pip" install -q --no-deps --force-reinstall "$OPT/src/mcp"

  put "$REPO_ROOT/deploy/backend/charles-session.sh" "$OPT/bin/charles-session" 0755
  put "$REPO_ROOT/deploy/backend/update-geoip.sh" "$OPT/bin/update-geoip.sh" 0755
  put "$REPO_ROOT/deploy/backend/charles-secret.sh" /usr/local/sbin/charles-secret 0755
  put "$REPO_ROOT/scripts/dev/mcp_smoke.py" "$OPT/bin/charles-mcp-check.py" 0644
  ln -sf "$OPT/core/venv/bin/charles-admin" /usr/local/bin/charles-admin
  ok "Core $("$OPT/core/venv/bin/python" -c 'import charles_core; print(charles_core.__version__)') instalado"
}

configure_core() {
  step "Configuração e segredos do Core"
  # Três aparelhos: o Core fala com o storage por HTTPS+senha. Máquina principal: o Prometheus está
  # na própria máquina (127.0.0.1) e só falta a chave da sonda do Display.
  local template=$REPO_ROOT/deploy/backend/core.toml.tmpl self_key=sonda-key-backend
  local wanted=(sonda-key-display sonda-key-storage prometheus-password)
  if is_principal; then
    template=$REPO_ROOT/deploy/principal/core.toml.tmpl
    self_key=sonda-key-principal
    wanted=(sonda-key-display)
    [[ -z ${CHARLES_SENTINELA_IP:-} ]] || wanted+=(sonda-key-sentinela)
  fi
  install -d -m 0755 "$ETC" "$ETC/pki"
  install -d -m 0750 -o root -g charles-core "$CREDS"
  render_config "$template" "$ETC/core.toml" 0644
  printf 'CHARLES_DOMAIN=%s\nCHARLES_BACKEND_IP=%s\nCHARLES_EDITOR_UPSTREAM=%s\n' \
    "$CHARLES_DOMAIN" "$CHARLES_BACKEND_IP" "${CHARLES_EDITOR_UPSTREAM:-127.0.0.1:9}" > "$ETC/caddy.env"

  # O Core lê a chave da própria sonda; os segredos são do grupo charles-core (0640).
  install -m 0640 -o root -g charles-core "$CREDS/sonda-key" "$CREDS/$self_key"
  local missing=() name
  for name in "${wanted[@]}"; do
    [[ -s $CREDS/$name ]] || missing+=("$name")
  done
  if ! is_principal && [[ ! -f $ETC/pki/storage-root.crt ]]; then
    missing+=("pki/storage-root.crt")
  fi
  install -d -m 0700 -o charles-core -g charles-core /var/lib/charles
  sudo -u charles-core "$OPT/core/venv/bin/charles-admin" --config "$ETC/core.toml" init-db >/dev/null
  ok "banco pronto em /var/lib/charles/charles.db"
  if ((${#missing[@]})); then
    warn "ainda faltam (normal antes de ligar os outros nós): ${missing[*]} — veja o resumo no final"
  fi
}

# Escopos do token do MCP. Ao acrescentar um escopo aqui, rodar o bootstrap de novo reemite o token.
MCP_SCOPES=status:read,network:read,tasks:read,tasks:write,services:restart,projects:read,projects:write,agentes:read,missoes:read

configure_mcp() {
  step "MCP: ferramentas do Claude (token com escopo mínimo)"
  local dir=/home/charles/.config/charles token admin
  admin=(sudo -u charles-core "$OPT/core/venv/bin/charles-admin" --config "$ETC/core.toml")
  install -d -m 0700 -o charles -g charles "$dir"
  if [[ -s $dir/mcp.token ]] && "${admin[@]}" token-has claude-mcp --scopes "$MCP_SCOPES" >/dev/null 2>&1; then
    ok "token do MCP já existe e tem todos os escopos"
    return
  fi
  # Arquivo sumiu (token perdido) ou faltam escopos novos (atualização): revoga e emite outro.
  "${admin[@]}" token-revoke claude-mcp >/dev/null 2>&1 || true
  token=$("${admin[@]}" token-create claude-mcp --scopes "$MCP_SCOPES" --raw)
  (umask 077 && printf '%s\n' "$token" > "$dir/mcp.token")
  chown charles:charles "$dir/mcp.token"
  ok "token 'claude-mcp' (re)criado: sem terminal, usuários, exclusões; reinicia só a lista fechada"
}

configure_backup_account() {
  install -d -m 0750 -o charles-core -g charles-backup /var/backups/charles
  if is_principal; then
    # O backup roda nesta mesma máquina e lê /var/backups/charles direto: não há conta SSH a autorizar.
    return
  fi
  step "Conta restrita para o storage puxar o backup do banco"
  install -d -m 0750 -o charles-backup -g charles-backup /var/lib/charles-backup /var/lib/charles-backup/.ssh
  if [[ -n $BACKUP_PUBKEY ]]; then
    [[ -f $BACKUP_PUBKEY ]] || die "arquivo $BACKUP_PUBKEY não existe"
    local key
    key=$(head -n1 "$BACKUP_PUBKEY")
    [[ $key =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ .*)?$ ]] || die "$BACKUP_PUBKEY não parece uma chave pública ed25519"
    # Só pode rodar "rsync somente leitura" naquela pasta, só a partir do IP do storage.
    printf 'from="%s",command="/usr/bin/rrsync -ro /var/backups/charles",restrict %s\n' \
      "$CHARLES_STORAGE_IP" "$key" > /var/lib/charles-backup/.ssh/authorized_keys
    chown charles-backup:charles-backup /var/lib/charles-backup/.ssh/authorized_keys
    chmod 0600 /var/lib/charles-backup/.ssh/authorized_keys
    ok "chave do storage autorizada (rsync somente leitura, apenas de $CHARLES_STORAGE_IP)"
  elif [[ ! -s /var/lib/charles-backup/.ssh/authorized_keys ]]; then
    warn "chave do storage ainda não autorizada (opção --backup-pubkey; veja o resumo)"
  fi
}

install_units() {
  backend_gpu_mem

  step "Serviços (systemd)"
  local unit
  for unit in charles-core.service charles-claude.service charles-ttyd.service charles-db-backup.service \
    charles-db-backup.timer charles-geoip.service charles-geoip.timer; do
    put "$REPO_ROOT/deploy/backend/$unit" "/etc/systemd/system/$unit"
  done
  put "$REPO_ROOT/deploy/backend/caddy-override.conf" /etc/systemd/system/caddy.service.d/charles.conf
  if is_principal; then
    # Os tetos de 480/600 MB das units são para um Pi de 1 GB; aqui há RAM de sobra.
    put "$REPO_ROOT/deploy/principal/charles-claude-memory.conf" /etc/systemd/system/charles-claude.service.d/memory.conf
  fi
  # Polkit: o Core pode SÓ reiniciar as units da lista fechada (sem virar root).
  put "$REPO_ROOT/deploy/backend/polkit-50-charles.rules" /etc/polkit-1/rules.d/50-charles.rules 0644
  systemctl restart polkit 2>/dev/null || true
  put "$REPO_ROOT/deploy/backend/Caddyfile" /etc/caddy/Caddyfile
  systemctl daemon-reload
  systemctl enable charles-core charles-claude charles-ttyd charles-db-backup.timer charles-geoip.timer caddy \
    >/dev/null 2>&1
  systemctl restart charles-core charles-claude charles-ttyd caddy
  systemctl start charles-db-backup.timer charles-geoip.timer
  ok "charles-core, charles-claude, charles-ttyd, caddy e timers ativos"
}

wait_for_caddy_ca() {
  for _ in $(seq 1 30); do
    [[ -f $CADDY_ROOT ]] && break
    sleep 1
  done
  if [[ -f $CADDY_ROOT ]]; then
    install -m 0644 "$CADDY_ROOT" "$ETC/pki/backend-root.crt"
    ok "certificado raiz do painel: $ETC/pki/backend-root.crt"
  else
    warn "o Caddy ainda não gerou a autoridade local; veja: journalctl -u caddy"
  fi
}

update_geoip_once() {
  if [[ ! -f /var/lib/charles/geoip/dbip-city-lite.mmdb ]]; then
    step "Geolocalização offline (DB-IP Lite, ~130 MB)"
    "$OPT/bin/update-geoip.sh" || warn "não consegui baixar agora; o timer mensal tenta de novo"
  fi
}

maybe_install_claude() {
  local claude=/home/charles/.local/bin/claude
  if [[ $INSTALL_CLAUDE -eq 1 && ! -x $claude ]]; then
    step "Claude Code para o usuário 'charles' (instalador oficial)"
    sudo -u charles -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash'
  fi
  if [[ -x $claude ]]; then
    if ! sudo -u charles -H "$claude" mcp list 2>/dev/null | grep -q '^charles'; then
      sudo -u charles -H "$claude" mcp add --scope user charles -- "$OPT/mcp/venv/bin/charles-mcp" >/dev/null
      ok "MCP 'charles' registrado no Claude Code"
    fi
    systemctl restart charles-claude charles-ttyd
  fi
}

# O backend não tem monitor: a GPU só precisa do mínimo (16 MB); o resto volta para a RAM.
# Só no backend — o Display usa a GPU para desenhar o painel.
backend_gpu_mem() {
  is_raspberry_pi || return 0
  step "Memória da GPU (backend sem monitor)"
  local cfg=${RPI_CONFIG_TXT:-/boot/firmware/config.txt}
  [[ -f $cfg ]] || cfg=/boot/config.txt
  if [[ ! -f $cfg ]]; then
    warn "config.txt do Raspberry Pi não encontrado; gpu_mem não ajustado"
    return 0
  fi
  # Um gpu_mem escrito à mão fora do nosso bloco ganharia ou perderia conforme a ordem: não mexemos.
  if awk '/^# >>> charles-v1/{skip=1} /^# <<< charles-v1/{skip=0; next} !skip' "$cfg" |
    grep -Eq '^[[:space:]]*gpu_mem(_[0-9]+)?='; then
    warn "$cfg já define gpu_mem fora do bloco do Charles; deixei como está"
    return 0
  fi
  local before
  before=$(sha256sum "$cfg")
  managed_block "$cfg" $'[all]\ngpu_mem=16'
  if [[ $(sha256sum "$cfg") != "$before" ]]; then
    CHARLES_REBOOT_REASONS+=("gpu_mem=16 em $cfg (memória da GPU do backend)")
    ok "gpu_mem=16 gravado; vale depois de reiniciar"
  else
    ok "gpu_mem=16 já configurado"
  fi
}

backend_summary() {
  local fp="(ainda não gerado)"
  [[ -f $ETC/pki/backend-root.crt ]] && fp=$(fingerprint "$ETC/pki/backend-root.crt")
  step "Backend pronto. Próximos passos"
  cat <<EOF
  1. Crie seu login do painel (e depois o PIN e o 2FA):
       sudo -u charles-core charles-admin --config $ETC/core.toml user-create ${CHARLES_ADMIN_USER}
       sudo -u charles-core charles-admin --config $ETC/core.toml pin-set ${CHARLES_ADMIN_USER}
       sudo -u charles-core charles-admin --config $ETC/core.toml totp-enable ${CHARLES_ADMIN_USER}

  2. Traga os segredos dos outros nós (em cada nó: sudo cat /etc/charles/credentials/sonda-key):
       sudo charles-secret sonda-key-display
       sudo charles-secret sonda-key-storage
       sudo charles-secret prometheus-password     (no storage: sudo cat $CREDS/prometheus-password)
       (no seu PC) scp -3 ${CHARLES_ADMIN_USER}@${CHARLES_STORAGE_IP}:/opt/charles/storage/pki/storage-root.crt ${CHARLES_ADMIN_USER}@${CHARLES_BACKEND_IP}:~/
       sudo ./scripts/install-ca.sh ~/storage-root.crt $ETC/pki/storage-root.crt
       sudo systemctl restart charles-core

  3. Claude Code (se ainda não instalou): sudo ./scripts/bootstrap.sh backend --install-claude
     e faça login uma vez:  sudo -iu charles claude

  4. Confira tudo:  sudo -u charles-core charles-admin --config $ETC/core.toml check

  Certificado do painel (confira esta impressão digital ao instalar no Display e no seu PC):
     SHA-256 $fp
  Painel: https://${CHARLES_DOMAIN}
EOF
}
