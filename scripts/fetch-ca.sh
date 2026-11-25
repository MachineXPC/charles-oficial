#!/usr/bin/env bash
# Copia o certificado raiz (CA) de outro nó via SSH e instala localmente.
# Por que SSH? A chave do servidor SSH já foi verificada no primeiro acesso, então
# ninguém na rede consegue trocar o certificado no caminho (diferente de baixar por HTTP).
#
#   ./scripts/fetch-ca.sh daniel@192.168.1.12 /opt/charles/storage/pki/storage-root.crt /etc/charles/pki/storage-root.crt
set -Eeuo pipefail

# shellcheck source=scripts/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[[ $# -eq 3 ]] || { sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
remote=$1 remote_path=$2 dest=$3

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
scp -q "$remote:$remote_path" "$tmp"
openssl x509 -in "$tmp" -noout >/dev/null 2>&1 || die "o arquivo recebido não é um certificado"
info "assunto:   $(openssl x509 -in "$tmp" -noout -subject | cut -d= -f2-)"
info "validade:  $(openssl x509 -in "$tmp" -noout -enddate | cut -d= -f2)"
info "SHA-256:   $(fingerprint "$tmp")"
read -rp "    A impressão digital confere com a mostrada no nó de origem? [s/N] " answer
[[ $answer =~ ^[sS]$ ]] || die "cancelado"
sudo install -D -m 0644 "$tmp" "$dest"
ok "instalado em $dest"
