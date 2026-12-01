#!/usr/bin/env bash
# Grava um segredo do Core sem que ele apareça na tela nem no histórico do terminal.
# Uso:  sudo charles-secret sonda-key-display     (depois cole o valor e tecle Enter)
set -Eeuo pipefail

name=${1:-}
if [[ ! $name =~ ^[a-z0-9][a-z0-9-]{0,63}$ ]]; then
  echo "Uso: sudo charles-secret NOME   (ex.: sonda-key-display, prometheus-password, telegram-bot-token)" >&2
  exit 2
fi
if [[ $EUID -ne 0 ]]; then
  echo "Rode com sudo." >&2
  exit 1
fi

dir=/etc/charles/credentials
read -rsp "Cole o valor de '${name}' e tecle Enter: " value
echo
value=${value//[$'\t\r\n ']/}
if [[ -z $value ]]; then
  echo "Valor vazio: nada foi salvo." >&2
  exit 1
fi

# O grupo charles-core (o Core lê o segredo) só existe onde há Core; na sentinela o segredo é só do root
# (o systemd o entrega ao serviço por LoadCredential).
group=charles-core
getent group charles-core >/dev/null || group=root

umask 077
printf '%s\n' "$value" > "${dir}/.${name}.tmp"
chown "root:${group}" "${dir}/.${name}.tmp"
chmod 0640 "${dir}/.${name}.tmp"
mv -f "${dir}/.${name}.tmp" "${dir}/${name}"
echo "Segredo '${name}' salvo. Aplique reiniciando o serviço que o usa (charles-core, ou charles-sentinela na sentinela)."
