#!/usr/bin/env bash
# Pi Display: liga direto no painel, em tela cheia, com o navegador travado no endereço do Charles.
# shellcheck disable=SC2154  # variáveis CHARLES_* vêm de load_cluster_env

display_setup() {
  step "Pacotes da interface gráfica mínima"
  local browser=chromium-browser unclutter=unclutter-xfixes
  apt-cache show chromium-browser >/dev/null 2>&1 || browser=chromium
  # Debian 13 trocou o "unclutter" antigo pelo "unclutter-xfixes" (mesmo comando).
  apt-cache show unclutter-xfixes >/dev/null 2>&1 || unclutter=unclutter
  apt_install xserver-xorg xinit openbox "$browser" "$unclutter" x11-xserver-utils libnss3-tools fonts-dejavu-core curl
  ok "X + openbox + $browser instalados"

  step "Usuário 'kiosk' (sem senha, sem sudo, sem SSH)"
  if ! id kiosk >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash kiosk
    ok "usuário kiosk criado"
  fi
  passwd -l kiosk >/dev/null
  usermod -aG video,render,input kiosk 2>/dev/null || usermod -aG video,input kiosk

  step "Sessão gráfica automática"
  install -d -m 0755 "$OPT/display"
  put "$REPO_ROOT/deploy/display/kiosk.sh" "$OPT/display/kiosk.sh" 0755
  put "$REPO_ROOT/deploy/display/bash_profile" /home/kiosk/.bash_profile 0644 kiosk:kiosk
  put "$REPO_ROOT/deploy/display/xinitrc" /home/kiosk/.xinitrc 0755 kiosk:kiosk
  put "$REPO_ROOT/deploy/display/openbox-autostart" /home/kiosk/.config/openbox/autostart 0644 kiosk:kiosk
  chown -R kiosk:kiosk /home/kiosk/.config
  put "$REPO_ROOT/deploy/display/xorg-10-charles-kiosk.conf" /etc/X11/xorg.conf.d/10-charles-kiosk.conf
  put "$REPO_ROOT/deploy/display/getty-autologin.conf" /etc/systemd/system/getty@tty1.service.d/autologin.conf
  install -d -m 0755 "$ETC"
  printf 'CHARLES_URL=https://%s\n' "$CHARLES_DOMAIN" > "$ETC/kiosk.env"
  ok "tty1 entra sozinho no usuário kiosk e abre o painel em https://$CHARLES_DOMAIN"

  step "Navegador travado (políticas do Chromium)"
  local dir
  for dir in /etc/chromium/policies/managed /etc/chromium-browser/policies/managed; do
    install -d -m 0755 "$dir"
    render "$REPO_ROOT/deploy/display/chromium-policy.json.tmpl" "$dir/charles.json" 0644
  done
  ok "só o endereço do Charles abre; sem DevTools, downloads, anônimo ou extensões"

  step "Chromium renovado toda madrugada"
  put "$REPO_ROOT/deploy/display/charles-kiosk-restart.service" /etc/systemd/system/charles-kiosk-restart.service
  put "$REPO_ROOT/deploy/display/charles-kiosk-restart.timer" /etc/systemd/system/charles-kiosk-restart.timer

  trust_backend_ca
  systemctl daemon-reload
  systemctl enable --now charles-kiosk-restart.timer >/dev/null 2>&1
  ok "o navegador do painel reabre todo dia por volta das 04:20 (o laço do kiosk o traz de volta)"
  systemctl set-default multi-user.target >/dev/null
}

trust_backend_ca() {
  step "Confiança no certificado do painel"
  local dest=/usr/local/share/ca-certificates/charles-backend.crt
  if [[ -z $BACKEND_CA ]]; then
    if [[ -f $dest ]]; then
      ok "certificado do backend já instalado"
      return
    fi
    warn "sem --backend-ca: o painel vai mostrar erro de certificado até você instalar o CA do backend"
    return
  fi
  [[ -f $BACKEND_CA ]] || die "arquivo $BACKEND_CA não existe"
  openssl x509 -in "$BACKEND_CA" -noout >/dev/null 2>&1 || die "$BACKEND_CA não é um certificado válido"
  info "impressão digital SHA-256: $(fingerprint "$BACKEND_CA")"
  info "ela deve ser IGUAL à mostrada no final do bootstrap do backend."
  read -rp "    Confere? [s/N] " answer
  [[ $answer =~ ^[sS]$ ]] || die "cancelado: certificado não confirmado"
  install -m 0644 "$BACKEND_CA" "$dest"
  update-ca-certificates >/dev/null
  install -d -m 0700 -o kiosk -g kiosk /home/kiosk/.pki/nssdb
  if [[ ! -f /home/kiosk/.pki/nssdb/cert9.db ]]; then
    sudo -u kiosk certutil -d sql:/home/kiosk/.pki/nssdb -N --empty-password
  fi
  sudo -u kiosk certutil -d sql:/home/kiosk/.pki/nssdb -D -n "Charles Backend" >/dev/null 2>&1 || true
  sudo -u kiosk certutil -d sql:/home/kiosk/.pki/nssdb -A -t "C,," -n "Charles Backend" -i "$dest"
  ok "certificado confiado pelo sistema e pelo Chromium"
}

display_summary() {
  step "Display pronto. Próximos passos"
  cat <<EOF
  1. No backend, cadastre a chave deste agente:
       (aqui)    sudo cat $CREDS/agent-key
       (backend) sudo charles-secret agent-key-display && sudo systemctl restart charles-core
  2. Reinicie este Pi:  sudo reboot
     Ele vai ligar direto no painel. Na primeira vez, faça login e marque
     "Este é o painel fixo" — depois ele só pede o PIN quando bloquear.
EOF
}
