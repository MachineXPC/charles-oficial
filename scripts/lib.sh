#!/usr/bin/env bash
# Funções compartilhadas pelos scripts de instalação do Charles V1.
# shellcheck disable=SC2034  # variáveis usadas pelos scripts que fazem "source" deste arquivo

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
OPT=/opt/charles
ETC=/etc/charles
CREDS=$ETC/credentials

if [[ -t 1 ]]; then
  C_BLUE=$'\e[1;34m'; C_GREEN=$'\e[1;32m'; C_YELLOW=$'\e[1;33m'; C_RED=$'\e[1;31m'; C_RESET=$'\e[0m'
else
  C_BLUE=""; C_GREEN=""; C_YELLOW=""; C_RED=""; C_RESET=""
fi

step() { printf '\n%s==> %s%s\n' "$C_BLUE" "$*" "$C_RESET"; }
info() { printf '    %s\n' "$*"; }
ok() { printf '    %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '    %s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*" >&2; }
die() { printf '\n%sERRO:%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; exit 1; }

require_root() {
  [[ $EUID -eq 0 ]] || die "rode com sudo (ex.: sudo $0 backend)"
}

require_debian() {
  [[ -r /etc/os-release ]] || die "não encontrei /etc/os-release"
  # shellcheck source=/dev/null
  . /etc/os-release
  case "${ID:-}:${ID_LIKE:-}" in
    debian:* | raspbian:* | *:*debian*) ;;
    *) die "sistema não suportado (${PRETTY_NAME:-?}). Use Raspberry Pi OS ou Debian." ;;
  esac
  command -v systemctl >/dev/null || die "systemd é necessário"
  OS_CODENAME=${VERSION_CODENAME:-}
  [[ -n $OS_CODENAME ]] || die "não consegui descobrir a versão do Debian (VERSION_CODENAME)"
}

is_raspberry_pi() {
  grep -qa "Raspberry Pi" /proc/device-tree/model 2>/dev/null
}

# --------------------------------------------------------------- cluster.env
CLUSTER_KEYS=(CHARLES_ADMIN_USER CHARLES_LAN_CIDR CHARLES_BACKEND_IP CHARLES_DISPLAY_IP CHARLES_STORAGE_IP
  CHARLES_ROUTER_IP
  CHARLES_DOMAIN CHARLES_GIT_DOMAIN CHARLES_STORAGE_DOMAIN CHARLES_HOME_NAME CHARLES_HOME_LAT CHARLES_HOME_LON
  CHARLES_TIMEZONE)

# Lê o cluster.env SEM executá-lo como código (nada de "source" num arquivo editado à mão).
load_cluster_env() {
  local file=$1 line key value
  [[ -f $file ]] || die "arquivo $file não existe. Copie deploy/cluster.env.example para deploy/cluster.env e ajuste."
  while IFS= read -r line || [[ -n $line ]]; do
    [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
    [[ $line =~ ^([A-Z_]+)=(.*)$ ]] || die "linha inválida em $file: $line"
    key=${BASH_REMATCH[1]}
    value=${BASH_REMATCH[2]}
    value=${value%\"}; value=${value#\"}
    case " ${CLUSTER_KEYS[*]} " in
      *" $key "*) ;;
      *) die "chave desconhecida em $file: $key" ;;
    esac
    printf -v "$key" '%s' "$value"
    export "${key?}"
  done < "$file"
  for key in "${CLUSTER_KEYS[@]}"; do
    [[ -n ${!key:-} ]] || die "faltou $key em $file"
  done
  validate_cluster
}

validate_cluster() {
  [[ $CHARLES_ADMIN_USER =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || die "CHARLES_ADMIN_USER inválido"
  local d
  for d in CHARLES_DOMAIN CHARLES_GIT_DOMAIN CHARLES_STORAGE_DOMAIN; do
    [[ ${!d} =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] || die "$d inválido: ${!d}"
  done
  [[ $CHARLES_HOME_NAME =~ ^[[:alnum:][:space:]._-]{1,40}$ ]] || die "CHARLES_HOME_NAME inválido"
  [[ $CHARLES_TIMEZONE =~ ^[A-Za-z_]+(/[A-Za-z_+-]+)*$ ]] || die "CHARLES_TIMEZONE inválido"
  python3 - "$CHARLES_LAN_CIDR" "$CHARLES_BACKEND_IP" "$CHARLES_DISPLAY_IP" "$CHARLES_STORAGE_IP" \
    "$CHARLES_ROUTER_IP" "$CHARLES_HOME_LAT" "$CHARLES_HOME_LON" <<'PY' || die "IPs/coordenadas inválidos no cluster.env"
import ipaddress, sys
cidr, *ips, lat, lon = sys.argv[1:]
net = ipaddress.ip_network(cidr, strict=False)
for ip in ips:
    if ipaddress.ip_address(ip) not in net:
        sys.exit(f"{ip} não está dentro de {cidr}")
if len(set(ips)) != len(ips):
    sys.exit("IPs repetidos")
if not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
    sys.exit("latitude/longitude fora da faixa")
PY
}

# ---------------------------------------------------------------- arquivos
# Substitui {{VARIAVEL}} pelo valor da variável de ambiente; falha se sobrar alguma.
render() {
  local template=$1 dest=$2 mode=${3:-0644} owner=${4:-root:root}
  local tmp
  tmp=$(mktemp)
  python3 - "$template" > "$tmp" <<'PY'
import os, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
def sub(m):
    name = m.group(1)
    if name not in os.environ:
        sys.exit(f"variável {name} não definida para {sys.argv[1]}")
    return os.environ[name]
out = re.sub(r"\{\{([A-Z_]+)\}\}", sub, text)
sys.stdout.write(out)
PY
  install -m "$mode" -o "${owner%%:*}" -g "${owner##*:}" "$tmp" "$dest"
  rm -f "$tmp"
}

# Como render, mas nunca sobrescreve um arquivo que você editou: grava <arquivo>.new e avisa.
render_config() {
  local template=$1 dest=$2 mode=${3:-0644} owner=${4:-root:root}
  if [[ -f $dest ]]; then
    render "$template" "$dest.new" "$mode" "$owner"
    if cmp -s "$dest" "$dest.new"; then
      rm -f "$dest.new"
    else
      warn "$dest já existe e foi mantido; a versão nova ficou em $dest.new (compare com: diff $dest $dest.new)"
    fi
  else
    render "$template" "$dest" "$mode" "$owner"
    ok "criado $dest"
  fi
}

put() {
  local src=$1 dest=$2 mode=${3:-0644} owner=${4:-root:root}
  install -D -m "$mode" -o "${owner%%:*}" -g "${owner##*:}" "$src" "$dest"
}

# Gera um segredo aleatório (256 bits) só se ainda não existir.
ensure_secret() {
  local path=$1 owner=${2:-root:root} mode=${3:-0600}
  if [[ ! -s $path ]]; then
    install -d -m 0750 "$(dirname "$path")"
    (umask 077 && openssl rand -hex 32 > "$path")
    ok "segredo gerado: $path"
  fi
  chown "$owner" "$path"
  chmod "$mode" "$path"
}

# -------------------------------------------------------- usuários e pacotes
ensure_group() {
  getent group "$1" >/dev/null || groupadd --system "$1"
}

ensure_system_user() {
  local name=$1 home=${2:-/nonexistent} shell=${3:-/usr/sbin/nologin}
  if ! id "$name" >/dev/null 2>&1; then
    useradd --system --home-dir "$home" --no-create-home --shell "$shell" --user-group "$name"
    ok "usuário de sistema $name criado"
  fi
}

apt_install() {
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@" >/dev/null
}

# Bloco gerenciado em arquivo (ex.: /etc/hosts) entre marcadores — idempotente.
managed_block() {
  local file=$1 content=$2
  local begin="# >>> charles-v1 (gerenciado; não edite) >>>" end="# <<< charles-v1 <<<"
  touch "$file"
  python3 - "$file" "$begin" "$end" "$content" <<'PY'
import sys
path, begin, end, content = sys.argv[1:]
text = open(path, encoding="utf-8").read()
block = f"{begin}\n{content}\n{end}\n"
if begin in text and end in text:
    head, rest = text.split(begin, 1)
    _, tail = rest.split(end, 1)
    text = head + block + tail.lstrip("\n")
else:
    text = text.rstrip("\n") + "\n\n" + block
open(path, "w", encoding="utf-8").write(text)
PY
}

ip_in_cidr() {
  python3 -c 'import ipaddress,sys; sys.exit(0 if ipaddress.ip_address(sys.argv[1]) in ipaddress.ip_network(sys.argv[2], strict=False) else 1)' "$1" "$2"
}

fingerprint() {
  openssl x509 -noout -fingerprint -sha256 -in "$1" | cut -d= -f2
}
