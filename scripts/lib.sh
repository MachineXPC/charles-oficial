#!/usr/bin/env bash
# Funções compartilhadas pelos scripts de instalação do Charles V2.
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

# Topologia "principal": uma máquina x86 (Dell T110 II) no lugar de Pi Backend + nó de storage.
is_principal() {
  [[ ${CHARLES_TOPOLOGY:-tres-nos} == principal ]]
}

# O papel pedido ao bootstrap tem de combinar com a topologia do cluster.env; senão metade da
# instalação iria para o lugar errado.
check_role_topology() {
  case $1:$CHARLES_TOPOLOGY in
    principal:principal | display:* | sentinela:principal | backend:tres-nos | storage:tres-nos) ;;
    sentinela:*) die "o papel 'sentinela' só existe na topologia 'principal' (CHARLES_TOPOLOGY=principal)" ;;
    principal:*) die "o papel 'principal' pede CHARLES_TOPOLOGY=principal no cluster.env (modelo: deploy/cluster.principal.env.example)" ;;
    *) die "com CHARLES_TOPOLOGY=principal a instalação é 'principal' (a máquina x86), 'display' e 'sentinela' (os Pis); o papel '$1' é da topologia de 3 aparelhos" ;;
  esac
}

is_raspberry_pi() {
  grep -qa "Raspberry Pi" /proc/device-tree/model 2>/dev/null
}

# Coletados durante a instalação e mostrados no resumo final (common_summary).
CHARLES_DISABLED_SERVICES=()
CHARLES_REBOOT_REASONS=()

# --------------------------------------------------------------- cluster.env
CLUSTER_KEYS=(CHARLES_ADMIN_USER CHARLES_LAN_CIDR CHARLES_BACKEND_IP CHARLES_DISPLAY_IP CHARLES_STORAGE_IP
  CHARLES_ROUTER_IP
  CHARLES_DOMAIN CHARLES_STORAGE_DOMAIN CHARLES_HOME_NAME CHARLES_HOME_LAT CHARLES_HOME_LON
  CHARLES_TIMEZONE)

# Opcionais (nó de storage): se faltarem no cluster.env, valem estes padrões, pensados para um
# nó de 1 GB de RAM. Um cluster.env antigo, sem elas, continua funcionando.
declare -gA CLUSTER_DEFAULTS=(
  # tres-nos: Pi Backend + Pi Display + nó de storage (o desenho original).
  # principal: UMA máquina x86 (ex.: Dell T110 II) faz backend + storage + agentes + editor; o Pi Display só mostra.
  [CHARLES_TOPOLOGY]=tres-nos
  [CHARLES_PROM_DATA]=/srv/data/prometheus
  [CHARLES_PROM_RETENTION_TIME]=15d
  [CHARLES_PROM_RETENTION_SIZE]=2GB
  [CHARLES_MEM_PROMETHEUS]=320m
  [CHARLES_MEM_CADDY]=96m
  [CHARLES_MEM_BLACKBOX]=64m
  # Editor da bancada (code-server na máquina dos agentes). Padrão: porta fechada (não ligado).
  [CHARLES_EDITOR_UPSTREAM]=127.0.0.1:9
  # Sentinela (topologia principal): um Pi que vigia a máquina principal e avisa no Telegram se ela cair.
  # Vazio = sem sentinela. O chat_id do Telegram é o mesmo do [telegram] do core.toml.
  [CHARLES_SENTINELA_IP]=""
  [CHARLES_SENTINELA_CHAT_ID]=""
)
# Chaves que já existiram e saíram: erro com instrução, em vez de "chave desconhecida".
declare -gA CLUSTER_REMOVED=(
  [CHARLES_GIT_DOMAIN]="o Gitea saiu do projeto (o git é o GitHub): apague esta linha"
)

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
    if [[ -n ${CLUSTER_REMOVED[$key]:-} ]]; then
      die "$key em $file não é mais usada: ${CLUSTER_REMOVED[$key]}"
    fi
    case " ${CLUSTER_KEYS[*]} ${!CLUSTER_DEFAULTS[*]} " in
      *" $key "*) ;;
      *) die "chave desconhecida em $file: $key" ;;
    esac
    printf -v "$key" '%s' "$value"
    export "${key?}"
  done < "$file"
  # Topologia "principal": o storage mora na mesma máquina do backend, então o IP e o nome do
  # storage não precisam ser escritos (valem os do backend).
  if [[ ${CHARLES_TOPOLOGY:-tres-nos} == principal ]]; then
    if [[ -z ${CHARLES_STORAGE_IP:-} ]]; then
      CHARLES_STORAGE_IP=${CHARLES_BACKEND_IP:-}
      export CHARLES_STORAGE_IP
    fi
    if [[ -z ${CHARLES_STORAGE_DOMAIN:-} ]]; then
      CHARLES_STORAGE_DOMAIN=${CHARLES_DOMAIN:-}
      export CHARLES_STORAGE_DOMAIN
    fi
  fi
  for key in "${CLUSTER_KEYS[@]}"; do
    [[ -n ${!key:-} ]] || die "faltou $key em $file"
  done
  for key in "${!CLUSTER_DEFAULTS[@]}"; do
    [[ -n ${!key:-} ]] || printf -v "$key" '%s' "${CLUSTER_DEFAULTS[$key]}"
    export "${key?}"
  done
  validate_cluster
}

validate_cluster() {
  [[ $CHARLES_TOPOLOGY =~ ^(tres-nos|principal)$ ]] ||
    die "CHARLES_TOPOLOGY inválido: '$CHARLES_TOPOLOGY' (use 'tres-nos' ou 'principal')"
  [[ $CHARLES_ADMIN_USER =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || die "CHARLES_ADMIN_USER inválido"
  local d
  for d in CHARLES_DOMAIN CHARLES_STORAGE_DOMAIN; do
    [[ ${!d} =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] || die "$d inválido: ${!d}"
  done
  [[ $CHARLES_HOME_NAME =~ ^[[:alnum:][:space:]._-]{1,40}$ ]] || die "CHARLES_HOME_NAME inválido"
  [[ $CHARLES_TIMEZONE =~ ^[A-Za-z_]+(/[A-Za-z_+-]+)*$ ]] || die "CHARLES_TIMEZONE inválido"
  [[ $CHARLES_PROM_DATA =~ ^/[A-Za-z0-9/_.-]+$ && $CHARLES_PROM_DATA != *..* ]] ||
    die "CHARLES_PROM_DATA inválido (caminho absoluto, ex.: /srv/data/prometheus)"
  [[ $CHARLES_PROM_RETENTION_TIME =~ ^[1-9][0-9]{0,3}(h|d|w|y)$ ]] ||
    die "CHARLES_PROM_RETENTION_TIME inválido (ex.: 15d, 4w)"
  [[ $CHARLES_PROM_RETENTION_SIZE =~ ^[1-9][0-9]{0,4}(MB|GB|TB)$ ]] ||
    die "CHARLES_PROM_RETENTION_SIZE inválido (ex.: 2GB, 512MB)"
  # Só IP:porta (vai parar na config do Caddy): nada de esquema, caminho ou espaço.
  [[ $CHARLES_EDITOR_UPSTREAM =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}:[0-9]{1,5}$ ]] ||
    die "CHARLES_EDITOR_UPSTREAM inválido (IP:porta da máquina dos agentes, ex.: 192.168.1.20:8443)"
  if [[ -n $CHARLES_SENTINELA_IP ]]; then
    [[ $CHARLES_TOPOLOGY == principal ]] ||
      die "CHARLES_SENTINELA_IP só vale na topologia 'principal' (na de 3 aparelhos o Pi Backend já é o backend)"
  fi
  [[ -z $CHARLES_SENTINELA_CHAT_ID || $CHARLES_SENTINELA_CHAT_ID =~ ^-?[0-9]{1,20}$ ]] ||
    die "CHARLES_SENTINELA_CHAT_ID inválido (o número do chat; veja docs/PRINCIPAL.md)"
  local m
  for m in CHARLES_MEM_PROMETHEUS CHARLES_MEM_CADDY CHARLES_MEM_BLACKBOX; do
    [[ ${!m} =~ ^[1-9][0-9]{1,4}m$ ]] || die "$m inválido (em megabytes, ex.: 320m)"
  done
  python3 - "$CHARLES_LAN_CIDR" "$CHARLES_TOPOLOGY" "$CHARLES_BACKEND_IP" "$CHARLES_DISPLAY_IP" \
    "$CHARLES_STORAGE_IP" "$CHARLES_ROUTER_IP" "$CHARLES_HOME_LAT" "$CHARLES_HOME_LON" "$CHARLES_SENTINELA_IP" <<'PY' ||
import ipaddress, sys
cidr, topology, backend, display, storage, router, lat, lon, sentinela = sys.argv[1:]
net = ipaddress.ip_network(cidr, strict=False)
# Na topologia "principal" o storage é a própria máquina principal (mesmo IP); nos outros casos
# cada aparelho tem o seu e nenhum IP pode se repetir. A sentinela (opcional) é mais um aparelho.
ips = [backend, display, router] if topology == "principal" else [backend, display, storage, router]
if sentinela:
    ips.append(sentinela)
for ip in [*ips, storage]:
    if ipaddress.ip_address(ip) not in net:
        sys.exit(f"{ip} não está dentro de {cidr}")
if topology == "principal" and storage != backend:
    sys.exit("na topologia 'principal' o storage é a máquina principal: CHARLES_STORAGE_IP tem de ser igual a CHARLES_BACKEND_IP (ou ficar vazio)")
if len(set(ips)) != len(ips):
    sys.exit("IPs repetidos")
if not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
    sys.exit("latitude/longitude fora da faixa")
PY
    die "IPs/coordenadas inválidos no cluster.env"
  CHARLES_PROM_NODES=$(prom_nodes_block)
  CHARLES_CORE_SENTINELA=$(core_sentinela_block)
  export CHARLES_PROM_NODES CHARLES_CORE_SENTINELA
}

# Alvos do node_exporter no prometheus.yml (entram no lugar de {{CHARLES_PROM_NODES}}).
# tres-nos: os 3 aparelhos. principal: a própria máquina (127.0.0.1) e o Display.
prom_nodes_block() {
  if [[ $CHARLES_TOPOLOGY == principal ]]; then
    cat <<EOF
      - targets: ["127.0.0.1:9100"]
        labels:
          node: principal
      - targets: ["$CHARLES_DISPLAY_IP:9100"]
        labels:
          node: display
EOF
    if [[ -n $CHARLES_SENTINELA_IP ]]; then
      cat <<EOF
      - targets: ["$CHARLES_SENTINELA_IP:9100"]
        labels:
          node: sentinela
EOF
    fi
  else
    cat <<EOF
      - targets: ["$CHARLES_BACKEND_IP:9100"]
        labels:
          node: backend
      - targets: ["$CHARLES_DISPLAY_IP:9100"]
        labels:
          node: display
      - targets: ["127.0.0.1:9100"]
        labels:
          node: storage
EOF
  fi
}

# Nó da sentinela no core.toml da máquina principal (entra no lugar de {{CHARLES_CORE_SENTINELA}}).
# Sem CHARLES_SENTINELA_IP, fica vazio.
core_sentinela_block() {
  [[ -n $CHARLES_SENTINELA_IP && $CHARLES_TOPOLOGY == principal ]] || return 0
  cat <<EOF
[[nodes]]
name = "sentinela"
label = "Pi Sentinela"
role = "sentinela"
sonda_url = "http://$CHARLES_SENTINELA_IP:9101"
sonda_key_secret = "sonda-key-sentinela"

[[volumes]]
name = "Cartão SD (sentinela)"
node = "sentinela"
mountpoint = "/"
EOF
}

# GOMEMLIMIT ≈ 80% do teto do container ("320m" → "256MiB"): o coletor de lixo do Go aperta
# antes de o kernel matar o processo por falta de memória.
gomemlimit() {
  local mb=${1%m}
  printf '%sMiB' $(( mb * 80 / 100 ))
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
