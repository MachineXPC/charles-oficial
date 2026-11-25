#!/usr/bin/env bash
# Instala um certificado raiz (CA) de outro nó, depois de você conferir a impressão digital.
#
# 1. Do seu PC, copie o arquivo de um nó para o outro (o PC tem a chave SSH dos dois):
#      scp -3 daniel@192.168.1.12:/opt/charles/storage/pki/storage-root.crt daniel@192.168.1.10:~/
# 2. No nó de destino:
#      sudo ./scripts/install-ca.sh ~/storage-root.crt /etc/charles/pki/storage-root.crt
#
# Por que conferir? A impressão digital prova que o arquivo é o mesmo gerado no nó de origem.
set -Eeuo pipefail

# shellcheck source=scripts/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[[ $# -eq 2 ]] || { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
src=$1 dest=$2
require_root
[[ -f $src ]] || die "arquivo $src não existe"
openssl x509 -in "$src" -noout >/dev/null 2>&1 || die "$src não é um certificado"
info "assunto:   $(openssl x509 -in "$src" -noout -subject | cut -d= -f2-)"
info "validade:  $(openssl x509 -in "$src" -noout -enddate | cut -d= -f2)"
info "SHA-256:   $(fingerprint "$src")"
read -rp "    Confere com a impressão digital mostrada no nó de origem? [s/N] " answer
[[ $answer =~ ^[sS]$ ]] || die "cancelado"
install -D -m 0644 "$src" "$dest"
ok "instalado em $dest"
