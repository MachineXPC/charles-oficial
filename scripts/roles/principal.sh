#!/usr/bin/env bash
# Máquina principal (Dell T110 II): faz sozinha o que eram o Pi Backend e o nó de storage, e ainda
# hospeda os agentes (Claude Code) e o editor (code-server):
#   Core + painel + sessão do Claude (backend) · Prometheus + monitor de internet + backup (storage)
#   · usuário "agentes" com o hook do Charles · code-server (opcional).
# O Pi Display continua só mostrando o painel. Veja docs/DEPLOY.md, "Máquina principal".
# shellcheck disable=SC2154  # variáveis CHARLES_* e opções vêm de load_cluster_env / bootstrap.sh

# shellcheck source=scripts/roles/backend.sh
source "$REPO_ROOT/scripts/roles/backend.sh"
# shellcheck source=scripts/roles/storage.sh
source "$REPO_ROOT/scripts/roles/storage.sh"

AGENTES_USER=agentes
EDITOR_BIND=127.0.0.1:8443

principal_setup() {
  check_disks
  install_docker
  backend_packages
  storage_packages
  principal_hardware

  backend_users
  install_code
  configure_core
  configure_mcp
  configure_backup_account
  install_units
  wait_for_caddy_ca
  update_geoip_once

  storage_stack

  agentes_setup
  maybe_install_claude
  agentes_install_claude
  agentes_install_editor
  agentes_check_hook
}

# Particularidades de uma máquina x86 de servidor: o node_exporter só em 127.0.0.1 (quem consulta é
# o Prometheus desta mesma máquina) e a saúde dos discos (SMART), principalmente a do HDD de backup.
principal_hardware() {
  step "Hardware: node_exporter local e saúde dos discos (SMART)"
  apt_install smartmontools
  managed_block /etc/default/prometheus-node-exporter 'ARGS="--web.listen-address=127.0.0.1:9100"'
  systemctl restart prometheus-node-exporter
  # O coletor de SMART do pacote prometheus-node-exporter-collectors grava as métricas que o
  # Prometheus lê (e a regra de alerta DiskSmartFailing vigia).
  if systemctl cat prometheus-node-exporter-smartmon.timer >/dev/null 2>&1; then
    systemctl enable --now prometheus-node-exporter-smartmon.timer >/dev/null 2>&1
    ok "coletor SMART ligado (alerta se um disco declarar falha)"
  else
    warn "o coletor SMART não veio com este sistema; confira depois com: sudo smartctl -a /dev/sdX"
  fi
  ok "node_exporter escutando só em 127.0.0.1:9100"
}

# ------------------------------------------------------------------ agentes
# Os agentes (Claude Code) rodam num usuário PRÓPRIO: sem sudo, sem acesso aos segredos do Core
# (/etc/charles/credentials) nem ao disco de backup (/srv/backup, só root). Um agente com permissões
# amplas não alcança o backup nem o banco do Charles.
agentes_setup() {
  step "Agentes: usuário '$AGENTES_USER', hook do Charles e pasta dos worktrees"
  local home cfg token admin
  if ! id "$AGENTES_USER" >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash "$AGENTES_USER"
    passwd -l "$AGENTES_USER" >/dev/null
    ok "usuário '$AGENTES_USER' criado (sem senha e sem sudo)"
  fi
  home=$(getent passwd "$AGENTES_USER" | cut -d: -f6)
  cfg=$home/.config/charles
  install -d -m 0750 -o "$AGENTES_USER" -g "$AGENTES_USER" "$home/wt"
  install -d -m 0700 -o "$AGENTES_USER" -g "$AGENTES_USER" "$home/.config" "$cfg"
  put "$REPO_ROOT/scripts/agentes/charles_hook.py" "$cfg/charles_hook.py" 0644 "$AGENTES_USER:$AGENTES_USER"

  # Token que SÓ relata (agentes:report). Reemitido se o arquivo sumiu ou faltar o escopo.
  admin=(sudo -u charles-core "$OPT/core/venv/bin/charles-admin" --config "$ETC/core.toml")
  if [[ -s $cfg/agentes.token ]] && "${admin[@]}" token-has agentes-hook --scopes agentes:report >/dev/null 2>&1; then
    ok "token do hook já existe"
  else
    "${admin[@]}" token-revoke agentes-hook >/dev/null 2>&1 || true
    token=$("${admin[@]}" token-create agentes-hook --scopes agentes:report --raw)
    (umask 077 && printf '%s\n' "$token" > "$cfg/agentes.token")
    chown "$AGENTES_USER:$AGENTES_USER" "$cfg/agentes.token"
    ok "token 'agentes-hook' (re)criado: só relata o que o agente faz"
  fi

  # Nunca sobrescreve o que você editou.
  if [[ ! -f $cfg/hook.env ]]; then
    printf 'CHARLES_URL=https://%s\nCHARLES_TOKEN_FILE=%s/agentes.token\nCHARLES_CA_FILE=%s/pki/backend-root.crt\n' \
      "$CHARLES_DOMAIN" "$cfg" "$ETC" > "$cfg/hook.env"
    chown "$AGENTES_USER:$AGENTES_USER" "$cfg/hook.env"
    chmod 0600 "$cfg/hook.env"
    ok "hook.env criado (o Core é https://$CHARLES_DOMAIN, na própria máquina)"
  fi

  # Liga o hook no Claude Code do usuário — só se ele ainda não tem configuração própria.
  if [[ ! -f $home/.claude/settings.json ]]; then
    put "$REPO_ROOT/scripts/agentes/settings.exemplo.json" "$home/.claude/settings.json" 0600 "$AGENTES_USER:$AGENTES_USER"
    chown "$AGENTES_USER:$AGENTES_USER" "$home/.claude"
    chmod 0700 "$home/.claude"
    ok "hooks do Charles ligados em $home/.claude/settings.json"
  else
    warn "$home/.claude/settings.json já existe e foi mantido: junte a ele o bloco \"hooks\" de scripts/agentes/settings.exemplo.json"
  fi
}

agentes_install_claude() {
  local claude=/home/$AGENTES_USER/.local/bin/claude
  if [[ $INSTALL_CLAUDE -eq 1 && ! -x $claude ]]; then
    step "Claude Code para o usuário '$AGENTES_USER' (instalador oficial)"
    sudo -u "$AGENTES_USER" -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash'
  fi
}

# Editor da bancada: code-server do usuário dos agentes, só em 127.0.0.1 (o Caddy desta máquina
# repassa /editor/ depois de conferir a sua sessão). Opcional: --install-editor.
agentes_install_editor() {
  [[ $INSTALL_EDITOR -eq 1 ]] || return 0
  step "Editor (code-server) para o usuário '$AGENTES_USER'"
  local home cfg
  home=$(getent passwd "$AGENTES_USER" | cut -d: -f6)
  cfg=$home/.config/code-server/config.yaml
  if ! command -v code-server >/dev/null; then
    info "instalador oficial do code-server (code-server.dev)"
    curl -fsSL --proto '=https' https://code-server.dev/install.sh | sh
  fi
  if [[ ! -f $cfg ]]; then
    install -d -m 0700 -o "$AGENTES_USER" -g "$AGENTES_USER" "$home/.config/code-server"
    (umask 077 && printf 'bind-addr: %s\nauth: password\npassword: %s\ncert: false\n' \
      "$EDITOR_BIND" "$(openssl rand -base64 18)" > "$cfg")
    chown "$AGENTES_USER:$AGENTES_USER" "$cfg"
    ok "config criada em $cfg (a senha do editor está nesse arquivo)"
  fi
  if [[ $CHARLES_EDITOR_UPSTREAM != "$EDITOR_BIND" ]]; then
    warn "CHARLES_EDITOR_UPSTREAM=$CHARLES_EDITOR_UPSTREAM no cluster.env; para esta máquina use $EDITOR_BIND e rode o bootstrap de novo"
  fi
  systemctl enable --now "code-server@$AGENTES_USER" >/dev/null 2>&1
  ok "code-server ativo em $EDITOR_BIND (só esta máquina alcança; o painel acessa em /editor/)"
}

# Não derruba a instalação: o Core pode ainda estar subindo. Só avisa se o hook não chegou.
agentes_check_hook() {
  local home out
  home=$(getent passwd "$AGENTES_USER" | cut -d: -f6)
  for _ in $(seq 1 10); do
    if out=$(sudo -u "$AGENTES_USER" -H python3 "$home/.config/charles/charles_hook.py" --teste 2>&1); then
      ok "hook dos agentes falou com o Core: ${out##*$'\n'}"
      return 0
    fi
    sleep 2
  done
  warn "o teste do hook não passou ainda (o Core pode estar subindo). Repita: sudo -u $AGENTES_USER python3 $home/.config/charles/charles_hook.py --teste"
}

principal_summary() {
  local fp="(ainda não gerado)" n=3
  [[ -f $ETC/pki/backend-root.crt ]] && fp=$(fingerprint "$ETC/pki/backend-root.crt")
  step "Máquina principal pronta. Próximos passos"
  cat <<EOF
  1. Crie seu login do painel (e depois o PIN e o 2FA):
       sudo -u charles-core charles-admin --config $ETC/core.toml user-create ${CHARLES_ADMIN_USER}
       sudo -u charles-core charles-admin --config $ETC/core.toml pin-set ${CHARLES_ADMIN_USER}
       sudo -u charles-core charles-admin --config $ETC/core.toml totp-enable ${CHARLES_ADMIN_USER}

  2. GUARDE FORA DESTA MÁQUINA a senha do backup (sem ela o backup é ilegível):
       sudo cat $CREDS/restic-password

  3. Instale o Pi Display (ele precisa do certificado do painel e entrega a chave da sonda dele):
       (no seu PC) scp ${CHARLES_ADMIN_USER}@${CHARLES_BACKEND_IP}:$ETC/pki/backend-root.crt ./
       (no Display) sudo ./scripts/bootstrap.sh display --backend-ca ./backend-root.crt
       (aqui) sudo charles-secret sonda-key-display     # cole: sudo cat $CREDS/sonda-key, no Display
       sudo systemctl restart charles-core
EOF
  if [[ -n ${CHARLES_SENTINELA_IP:-} ]]; then
    n=4
    cat <<EOF

  4. Instale a SENTINELA (o Pi que vigia esta máquina e avisa no Telegram se ela cair):
       (no Pi) sudo ./scripts/bootstrap.sh sentinela --backend-ca ./backend-root.crt
       (aqui) sudo charles-secret sonda-key-sentinela   # cole: sudo cat $CREDS/sonda-key, na sentinela
       sudo systemctl restart charles-core
     O resumo do bootstrap da sentinela diz como gravar o token do bot e testar o aviso.
EOF
  fi
  cat <<EOF

  $((n + 1)). Faça login no Claude Code uma vez em cada usuário (e, se faltou, rode de novo com --install-claude):
       sudo -iu charles claude        # a sessão do painel (terminal)
       sudo -iu $AGENTES_USER claude  # os agentes (um worktree por agente: docs/AGENTES.md)

  $((n + 2)). Confira tudo:  sudo -u charles-core charles-admin --config $ETC/core.toml check

  Certificado do painel (confira esta impressão digital ao instalar no Display e na sentinela):
     SHA-256 $fp
  Painel: https://${CHARLES_DOMAIN}
  Discos: dados em /srv/data (SSD), backup em /srv/backup (HDD)
  Prometheus: retenção ${CHARLES_PROM_RETENTION_TIME} / ${CHARLES_PROM_RETENTION_SIZE}, tetos Prometheus ${CHARLES_MEM_PROMETHEUS}
EOF
}
