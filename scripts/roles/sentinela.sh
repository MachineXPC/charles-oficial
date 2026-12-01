#!/usr/bin/env bash
# Sentinela (o antigo Pi Backend): vigia a máquina principal e avisa no Telegram se ela parar de
# responder. Também aparece no painel como um nó (sonda + node_exporter), então a máquina principal
# vigia a sentinela e a sentinela vigia a máquina principal.
# shellcheck disable=SC2154  # variáveis CHARLES_* e opções vêm de load_cluster_env / bootstrap.sh

sentinela_setup() {
  [[ -n $CHARLES_SENTINELA_IP ]] ||
    die "defina CHARLES_SENTINELA_IP no cluster.env (o IP fixo deste Pi) e rode de novo"
  step "Sentinela: usuário, pacotes e código"
  apt_install iputils-ping python3
  ensure_system_user charles-sentinela
  put "$REPO_ROOT/sentinela/charles_sentinela.py" "$OPT/sentinela/charles_sentinela.py" 0644
  put "$REPO_ROOT/deploy/backend/charles-secret.sh" /usr/local/sbin/charles-secret 0755
  trust_principal_ca

  step "Serviço da sentinela"
  install -d -m 0755 "$ETC"
  install -d -m 0750 -o root -g root "$CREDS"
  render_config "$REPO_ROOT/deploy/sentinela/sentinela.env.tmpl" "$ETC/sentinela.env" 0644
  put "$REPO_ROOT/deploy/sentinela/charles-sentinela.service" /etc/systemd/system/charles-sentinela.service
  systemctl daemon-reload
  systemctl enable charles-sentinela >/dev/null 2>&1
  if [[ -s $CREDS/telegram-bot-token ]] && grep -Eq '^CHARLES_SENTINELA_CHAT_ID=-?[0-9]+$' "$ETC/sentinela.env" &&
    [[ -f $ETC/pki/backend-root.crt ]]; then
    systemctl restart charles-sentinela
    ok "sentinela vigiando https://$CHARLES_DOMAIN/healthz (avisa no Telegram)"
  else
    warn "a sentinela ainda não pode rodar (falta o token do bot, o chat_id ou o certificado): veja o resumo no final"
  fi
}

# Confia no certificado do painel (a sentinela confere o HTTPS de verdade, não ignora erro de certificado).
trust_principal_ca() {
  step "Confiança no certificado do painel"
  local dest=$ETC/pki/backend-root.crt
  install -d -m 0755 "$ETC/pki"
  if [[ -z $BACKEND_CA ]]; then
    if [[ -f $dest ]]; then
      ok "certificado do painel já instalado"
      return
    fi
    warn "sem --backend-ca: a sentinela não vai conseguir conferir o painel até você instalar o certificado"
    return
  fi
  [[ -f $BACKEND_CA ]] || die "arquivo $BACKEND_CA não existe"
  openssl x509 -in "$BACKEND_CA" -noout >/dev/null 2>&1 || die "$BACKEND_CA não é um certificado válido"
  info "impressão digital SHA-256: $(fingerprint "$BACKEND_CA")"
  info "ela deve ser IGUAL à mostrada no final do bootstrap da máquina principal."
  read -rp "    Confere? [s/N] " answer
  [[ $answer =~ ^[sS]$ ]] || die "cancelado: certificado não confirmado"
  install -m 0644 "$BACKEND_CA" "$dest"
  ok "certificado do painel instalado em $dest"
}

sentinela_summary() {
  step "Sentinela pronta. Próximos passos"
  cat <<EOS
  1. Na máquina principal, cadastre a chave da sonda desta sentinela:
       (aqui)      sudo cat $CREDS/sonda-key
       (principal) sudo charles-secret sonda-key-sentinela && sudo systemctl restart charles-core
  2. Aqui, grave o token do bot do Telegram (o mesmo do Core, ou o de um bot só da sentinela):
       sudo charles-secret telegram-bot-token
  3. Confira o chat_id em $ETC/sentinela.env (o número do seu chat) e ligue:
       sudo systemctl restart charles-sentinela
  4. Teste (confere o painel e manda uma mensagem de teste no Telegram):
       sudo systemd-run --pty --wait -p User=charles-sentinela -p EnvironmentFile=$ETC/sentinela.env \\
         -p LoadCredential=telegram-bot-token:$CREDS/telegram-bot-token \\
         /usr/bin/python3 -I $OPT/sentinela/charles_sentinela.py --teste
  5. De verdade: desligue a máquina principal por uns 4 minutos; a mensagem de queda deve chegar, e a de
     volta quando ela religar.
EOS
}
