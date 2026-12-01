#!/usr/bin/env bash
# Etapas comuns a todos os nós: sistema atualizado, SSH só com chave, firewall,
# fail2ban, atualizações automáticas, node_exporter e a sonda do Charles.
# shellcheck disable=SC2154  # variáveis CHARLES_* vêm de load_cluster_env

node_ip() {
  case $1 in
    principal) echo "$CHARLES_BACKEND_IP" ;;
    sentinela) echo "$CHARLES_SENTINELA_IP" ;;
    backend) echo "$CHARLES_BACKEND_IP" ;;
    display) echo "$CHARLES_DISPLAY_IP" ;;
    storage) echo "$CHARLES_STORAGE_IP" ;;
  esac
}

common_setup() {
  local role=$1

  step "Sistema: fuso horário e atualizações"
  timedatectl set-timezone "$CHARLES_TIMEZONE"
  info "atualizando a lista de pacotes e o sistema (pode demorar no Pi)…"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get full-upgrade -y -qq >/dev/null
  apt_install ufw fail2ban python3-systemd unattended-upgrades apt-listchanges \
    prometheus-node-exporter prometheus-node-exporter-collectors \
    python3 curl ca-certificates openssl rsync
  ok "pacotes base instalados"

  step "Nomes internos (/etc/hosts)"
  if is_principal; then
    managed_block /etc/hosts "$CHARLES_BACKEND_IP $CHARLES_DOMAIN"
    ok "$CHARLES_DOMAIN → $CHARLES_BACKEND_IP (máquina principal)"
  else
    managed_block /etc/hosts "$CHARLES_BACKEND_IP $CHARLES_DOMAIN
$CHARLES_STORAGE_IP $CHARLES_STORAGE_DOMAIN"
    ok "$CHARLES_DOMAIN → $CHARLES_BACKEND_IP; $CHARLES_STORAGE_DOMAIN → $CHARLES_STORAGE_IP"
  fi

  harden_ssh "$role"
  harden_kernel_and_logs
  setup_unattended_upgrades
  setup_fail2ban
  setup_firewall "$role"
  install_sonda "$role"
  if is_raspberry_pi; then
    setup_pi_extras
  fi
  disable_unused_services
  check_memory_cgroup
}

harden_ssh() {
  local role=$1 home keys allow
  step "SSH: só chave, sem senha, sem root"
  home=$(getent passwd "$CHARLES_ADMIN_USER" | cut -d: -f6)
  [[ -n $home ]] || die "o usuário $CHARLES_ADMIN_USER (CHARLES_ADMIN_USER) não existe neste nó"
  keys="$home/.ssh/authorized_keys"
  # Trava de segurança: sem chave cadastrada, desligar a senha trancaria você para fora.
  if [[ ! -s $keys ]] || ! grep -qE '^(ssh-(ed25519|rsa)|ecdsa-sha2-|sk-)' "$keys"; then
    die "nenhuma chave SSH em $keys.
       No seu PC: ssh-keygen -t ed25519   e depois   ssh-copy-id $CHARLES_ADMIN_USER@$(hostname -I | awk '{print $1}')
       Teste o login por chave e rode o bootstrap de novo."
  fi
  allow=$CHARLES_ADMIN_USER
  # Só o Pi Backend (3 aparelhos) tem a conta restrita que o storage usa para puxar o backup do banco;
  # na máquina principal o backup lê o banco no próprio disco.
  [[ $role == backend ]] && allow+=" charles-backup"
  ALLOW_USERS=$allow render "$REPO_ROOT/deploy/common/sshd-charles.conf.tmpl" /etc/ssh/sshd_config.d/01-charles.conf 0644
  sshd -t || die "configuração do SSH inválida — nada foi aplicado"
  if sshd -T 2>/dev/null | grep -qi '^passwordauthentication yes'; then
    warn "outro arquivo em /etc/ssh/sshd_config.d ainda liga a senha; revise: grep -ri password /etc/ssh/sshd_config*"
  fi
  systemctl reload ssh 2>/dev/null || systemctl reload sshd
  ok "SSH endurecido (usuários permitidos: $allow)"
}

harden_kernel_and_logs() {
  step "Kernel e logs"
  put "$REPO_ROOT/deploy/common/sysctl-99-charles.conf" /etc/sysctl.d/99-charles.conf
  sysctl --system >/dev/null
  put "$REPO_ROOT/deploy/common/journald-charles.conf" /etc/systemd/journald.conf.d/charles.conf
  systemctl restart systemd-journald
  ok "sysctl endurecido; journald limitado a 96 MB"
}

setup_unattended_upgrades() {
  step "Atualizações de segurança automáticas"
  cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF
  put "$REPO_ROOT/deploy/common/apt-52charles-unattended" /etc/apt/apt.conf.d/52charles-unattended
  systemctl enable --now unattended-upgrades >/dev/null 2>&1 || true
  ok "unattended-upgrades ativo (sem reboot automático; o painel avisa quando precisar)"
}

setup_fail2ban() {
  step "fail2ban"
  ensure_group charles-sec
  install -d -m 0750 -o root -g charles-sec /var/lib/charles-security
  touch /var/lib/charles-security/bans.log
  chown root:charles-sec /var/lib/charles-security/bans.log
  chmod 0640 /var/lib/charles-security/bans.log
  put "$REPO_ROOT/deploy/common/fail2ban-jail.local" /etc/fail2ban/jail.d/charles.local
  put "$REPO_ROOT/deploy/common/fail2ban-action-charles-log.conf" /etc/fail2ban/action.d/charles-log.conf
  put "$REPO_ROOT/deploy/common/logrotate-charles-security" /etc/logrotate.d/charles-security
  systemctl enable fail2ban >/dev/null 2>&1
  systemctl restart fail2ban
  ok "fail2ban protegendo o SSH (bloqueios aparecem no globo da bancada)"
}

setup_firewall() {
  local role=$1 client_ip
  step "Firewall (ufw): bloqueia tudo que não for explicitamente permitido"
  client_ip=${SSH_CLIENT%% *}
  if [[ -n $client_ip ]] && ! ip_in_cidr "$client_ip" "$CHARLES_LAN_CIDR" && [[ $FORCE_FIREWALL -ne 1 ]]; then
    die "sua sessão SSH vem de $client_ip, fora de $CHARLES_LAN_CIDR — o firewall cortaria você.
       Ajuste CHARLES_LAN_CIDR ou rode com --force-firewall se tiver certeza."
  fi
  ufw default deny incoming >/dev/null
  ufw default allow outgoing >/dev/null
  ufw limit from "$CHARLES_LAN_CIDR" to any port 22 proto tcp comment 'charles: ssh (LAN)' >/dev/null
  case $role in
    principal)
      # Só o painel (HTTPS) e o SSH. Prometheus, sonda, Core e code-server escutam apenas em 127.0.0.1:
      # nada disso é alcançável pela rede (o Display é quem consulta a sonda dele, não o contrário).
      ufw allow from "$CHARLES_LAN_CIDR" to any port 80,443 proto tcp comment 'charles: painel' >/dev/null
      ;;
    backend)
      ufw allow from "$CHARLES_LAN_CIDR" to any port 80,443 proto tcp comment 'charles: painel' >/dev/null
      ufw allow from "$CHARLES_STORAGE_IP" to any port 9100 proto tcp comment 'charles: metricas' >/dev/null
      ;;
    display | sentinela)
      ufw allow from "$CHARLES_STORAGE_IP" to any port 9100 proto tcp comment 'charles: metricas' >/dev/null
      ufw allow from "$CHARLES_BACKEND_IP" to any port 9101 proto tcp comment 'charles: sonda' >/dev/null
      ;;
    storage)
      ufw allow from "$CHARLES_LAN_CIDR" to any port 80,443 proto tcp comment 'charles: git/https' >/dev/null
      ufw allow from "$CHARLES_BACKEND_IP" to any port 9101 proto tcp comment 'charles: sonda' >/dev/null
      ;;
  esac
  ufw --force enable >/dev/null
  ok "ufw ativo:"
  ufw status | sed -n '5,$p' | sed 's/^/      /'
}

# Até 2026-11 a sonda se chamava "agente" (charles-agent). "Agente" agora é a IA; se o nó já tinha
# a versão antiga, para o serviço velho (liberaria a porta 9101) e reaproveita as chaves.
migrate_old_agent() {
  if [[ -f /etc/systemd/system/charles-agent.service ]]; then
    systemctl disable --now charles-agent >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/charles-agent.service "$ETC/agent.env"
    systemctl daemon-reload
    ok "serviço antigo charles-agent removido (agora é charles-sonda)"
  fi
  local old new
  for old in "$CREDS"/agent-key*; do
    [[ -e $old ]] || continue
    new=$CREDS/sonda-key${old#"$CREDS"/agent-key}
    [[ -e $new ]] || mv "$old" "$new"
  done
}

install_sonda() {
  local role=$1 bind peers assistant=""
  step "Sonda do Charles"
  migrate_old_agent
  ensure_group charles-sec
  ensure_system_user charles-sonda
  usermod -aG charles-sec charles-sonda
  put "$REPO_ROOT/sonda/charles_sonda.py" "$OPT/sonda/charles_sonda.py" 0644
  install -d -m 0755 "$ETC"
  install -d -m 0750 -o root -g root "$CREDS"
  ensure_secret "$CREDS/sonda-key" root:root 0600
  if [[ $role == backend || $role == principal ]]; then
    ensure_assistant_user
    bind=127.0.0.1; peers=127.0.0.1; assistant=charles
  else
    bind=$(node_ip "$role"); peers=$CHARLES_BACKEND_IP
  fi
  NODE=$role SONDA_BIND=$bind SONDA_PEERS=$peers ASSISTANT_USER=$assistant \
    render "$REPO_ROOT/deploy/common/sonda.env.tmpl" "$ETC/sonda.env" 0644
  put "$REPO_ROOT/deploy/common/charles-sonda.service" /etc/systemd/system/charles-sonda.service
  systemctl daemon-reload
  systemctl enable charles-sonda >/dev/null 2>&1
  systemctl restart charles-sonda
  ok "sonda ouvindo em $bind:9101 (aceita só $peers, com assinatura HMAC)"
}

# Usuário comum "charles": dono da sessão do Claude. Sem sudo e sem acesso aos segredos.
ensure_assistant_user() {
  if ! id charles >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash charles
    passwd -l charles >/dev/null
    ok "usuário 'charles' criado (sem senha e sem sudo)"
  fi
  install -d -m 0750 -o charles -g charles /home/charles/workspace
}

setup_pi_extras() {
  step "Ajustes de Raspberry Pi"
  put "$REPO_ROOT/deploy/common/rpi-throttle-metrics.sh" "$OPT/bin/rpi-throttle-metrics.sh" 0755
  put "$REPO_ROOT/deploy/common/charles-rpi-metrics.service" /etc/systemd/system/charles-rpi-metrics.service
  put "$REPO_ROOT/deploy/common/charles-rpi-metrics.timer" /etc/systemd/system/charles-rpi-metrics.timer
  systemctl daemon-reload
  systemctl enable --now charles-rpi-metrics.timer >/dev/null 2>&1
  ok "métricas de subtensão/temperatura do Pi ativas"

  # Swap comprimido na RAM (zram): mais memória efetiva para o Pi de 1 GB e menos
  # escrita no cartão SD do que o swap em arquivo padrão.
  if dpkg -s rpi-swap >/dev/null 2>&1; then
    ok "rpi-swap já fornece zram neste sistema"
  else
    apt_install zram-tools
    printf 'ALGO=zstd\nPERCENT=50\nPRIORITY=100\n' > /etc/default/zramswap
    systemctl restart zramswap >/dev/null 2>&1 || true
    if systemctl list-unit-files dphys-swapfile.service >/dev/null 2>&1; then
      systemctl disable --now dphys-swapfile >/dev/null 2>&1 || true
    fi
    ok "zram ativo (swap comprimido na RAM; swap em arquivo no SD desligado)"
  fi

  # Bluetooth não é usado: desligar reduz a superfície de ataque.
  systemctl disable --now bluetooth.service hciuart.service >/dev/null 2>&1 || true
  ok "bluetooth desligado"
}

# Serviços de desktop que não servem para nada num servidor: menos RAM e menos portas abertas.
# Idempotente: só mexe no que existe e ainda está ligado.
disable_unused_services() {
  step "Serviços sem uso num servidor"
  local svc unit
  for svc in avahi-daemon ModemManager triggerhappy cups cups-browsed; do
    systemctl cat "$svc.service" >/dev/null 2>&1 || continue
    if systemctl is-enabled --quiet "$svc.service" 2>/dev/null || systemctl is-active --quiet "$svc.service"; then
      # Alguns sobem também por socket/path (avahi, cups, triggerhappy): desliga tudo.
      for unit in "$svc.service" "$svc.socket" "$svc.path"; do
        systemctl cat "$unit" >/dev/null 2>&1 && systemctl disable --now "$unit" >/dev/null 2>&1
      done
      CHARLES_DISABLED_SERVICES+=("$svc")
    fi
  done
  if ((${#CHARLES_DISABLED_SERVICES[@]})); then
    ok "desligados: ${CHARLES_DISABLED_SERVICES[*]}"
  else
    ok "nada a desligar (não instalados ou já desligados)"
  fi
}

# Os tetos de memória (MemoryMax/MemoryHigh do systemd e mem_limit do Docker) dependem do
# controle de memória do kernel (cgroup v2 "memory"). Sem ele, os limites são ignorados.
check_memory_cgroup() {
  local controllers=/sys/fs/cgroup/cgroup.controllers
  [[ -r $controllers ]] || return 0
  if ! grep -qw memory "$controllers"; then
    warn "o kernel está sem o controle de memória (cgroup 'memory'): os tetos de memória NÃO valem"
    CHARLES_REBOOT_REASONS+=("ative o cgroup de memória: acrescente 'cgroup_enable=memory' ao fim da linha de /boot/firmware/cmdline.txt")
  fi
}

# Resumo comum a todos os nós (depois do resumo do papel).
common_summary() {
  step "Ajustes deste nó"
  if ((${#CHARLES_DISABLED_SERVICES[@]})); then
    echo "  Serviços desligados agora: ${CHARLES_DISABLED_SERVICES[*]}"
  else
    echo "  Serviços desligados agora: nenhum (já estavam desligados ou não existem)"
  fi
  if ((${#CHARLES_REBOOT_REASONS[@]})); then
    echo "  ⚠ REINICIE este nó para aplicar (sudo reboot) — o bootstrap não reinicia sozinho:"
    printf '     - %s\n' "${CHARLES_REBOOT_REASONS[@]}"
  fi
}
