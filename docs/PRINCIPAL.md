# Máquina principal: Dell T110 II

O Charles tem **três máquinas**, cada uma com um papel:

| Máquina | Papel |
|---|---|
| **Dell T110 II (principal)** — 8 GB de RAM, SSD de 240 GB, HDD de 4 TB | o servidor: o que antes eram o Pi Backend e o nó de storage, mais os agentes (Claude Code) e o editor (code-server) |
| **Raspberry Pi Display** | só mostra o painel em tela cheia |
| **Raspberry Pi Sentinela** (o antigo Pi Backend; opcional, recomendada) | vigia o T110 e avisa no Telegram se ele parar de responder |

É a topologia `CHARLES_TOPOLOGY=principal`. A antiga, de 3 aparelhos (`tres-nos`), continua
funcionando e documentada em [DEPLOY.md](DEPLOY.md). Decisão e motivos: ADR-22 em
[ARCHITECTURE.md](ARCHITECTURE.md).

> **Validação:** os scripts, os modelos de configuração e as regras desta topologia têm testes
> automáticos (`make check`), mas **nada disto foi rodado ainda num T110 de verdade** — como o resto
> do projeto no hardware. Na primeira instalação, leia as saídas e me conte o que estranhar.

## 1. O que roda onde

| Máquina | Roda |
|---|---|
| **T110 II (principal)** | Core + painel + Caddy (HTTPS) · sessão do Claude do painel (tmux + ttyd) · MCP · Prometheus + blackbox (Docker) · backup (restic) · sondas e SMART · **agentes** (usuário `agentes`) · **code-server** (editor) |
| **Pi Display** | só o Chromium em tela cheia, apontando para o painel |
| **Pi Sentinela** | `charles-sentinela` (vigia o painel e avisa no Telegram), sonda e node_exporter — veja a seção 10 |

Quem acessa o quê: só o painel (HTTPS, portas 80/443) e o SSH ficam abertos na rede da casa. O
Core, o Prometheus, a sonda e o code-server escutam só em `127.0.0.1`. No 3D da bancada, o T110 é a
torre e as placas dos dois Pis ficam empilhadas em cima dela.

## 2. Antes de instalar: conferir a máquina (só leitura, sem risco)

Com um pendrive Debian/Ubuntu em modo *live*, ou no sistema já instalado:

```bash
sudo dmidecode -t system -t memory | grep -E 'Product Name|Size:|Type:|Speed|Maximum Capacity'
```
Mostra o modelo (T110 II) e os pentes de memória.

```bash
lscpu | grep -E 'Model name|^CPU\(s\)'; grep -qw aes /proc/cpuinfo && echo "AES-NI: sim" || echo "AES-NI: não"
```
Mostra o processador. Com AES-NI, a criptografia do restic usa o hardware (Xeon E3 e Core i3 dessa
geração têm; Pentium e Celeron, não: o backup funciona, só fica mais lento).

```bash
sudo apt install -y smartmontools && lsblk -o NAME,SIZE,MODEL,SERIAL
sudo smartctl -a /dev/sdX | grep -E 'Model|Power_On_Hours|Reallocated|Pending|overall'
```
Troque `sdX` pelo HDD de 4 TB. Se `Reallocated_Sector_Ct` ou `Current_Pending_Sector` for maior que
zero, **não confie nesse HDD para o backup** (disco usado é o ponto fraco desta máquina).

**RAM:** 8 GB servem para começar (2 ou 3 agentes). O T110 II aceita até **32 GB**, em **DDR3 ECC
UDIMM** (sem buffer). ⚠️ Não compre RDIMM (registrada): é a mais comum em lote de servidor usado e
**não funciona** nele.

**BIOS** (tecla F2 ao ligar): modo SATA em **AHCI** (não RAID/PERC), **AC Power Recovery = On**
(a máquina volta sozinha depois de uma queda de energia) e boot pelo SSD.

## 3. Instalar o Debian

1. Baixe o **Debian 13 (netinst)** e grave num pendrive.
2. Na tela de particionamento escolha **manual**. ⚠️ **Apaga os discos escolhidos** — confira o
   tamanho e o modelo de cada um, e faça backup antes se o HDD de 4 TB tiver arquivos seus.
   - **SSD de 240 GB:**
     - (só se o instalador pedir, em máquina UEFI) ~512 MB de partição de sistema EFI
     - ~60 GB, ext4, ponto de montagem `/`, opção `noatime`
     - ~4 GB, área de troca (*swap*)
     - o resto, ext4, ponto de montagem `/srv/data`, opção `noatime`
   - **HDD de 4 TB:** uma partição inteira, ext4, ponto de montagem `/srv/backup`, opção `noatime`
   - Instale o carregador de boot (GRUB) no **SSD**.
3. Deixe a **senha de root em branco** (assim o seu usuário ganha `sudo`). Usuário: `daniel`.
   Hostname: `charles`.
4. Na seleção de software, marque **só** "Servidor SSH" e "utilitários padrão".
5. Depois do primeiro boot, trave a montagem do backup para não deixar o servidor "preso" se o HDD
   falhar. Abra o `fstab` e acrescente `,nofail` às opções das linhas de `/srv/data` e `/srv/backup`:
   ```bash
   sudoedit /etc/fstab
   sudo systemctl daemon-reload && sudo mount -a
   df -h /srv/data /srv/backup      # cada um no seu disco
   ```
   Sem o `nofail`, um HDD morto faz o Debian parar no modo de emergência: sem rede, sem SSH.
6. Reserve o IP fixo no roteador, copie sua chave e teste:
   ```bash
   ssh-copy-id daniel@192.168.1.10
   ssh daniel@192.168.1.10
   timedatectl      # "System clock synchronized: yes" (obrigatório: DEPLOY.md, seção 3.3)
   ```

O disco de **dados** (SSD) e o de **backup** (HDD) precisam ser discos físicos diferentes; o
bootstrap confere e se recusa a continuar se não forem.

## 4. Configurar e levar o código

No seu PC (na pasta do `charles-v1`):

```bash
cp deploy/cluster.principal.env.example deploy/cluster.env
# edite deploy/cluster.env: usuário, rede, IPs do T110, do Display e da sentinela, roteador, cidade
for ip in 192.168.1.10 192.168.1.11 192.168.1.12; do
  rsync -a --exclude .venv --exclude .dev ./ daniel@$ip:~/charles-v1/
done
```

O mesmo `cluster.env` vai para o T110, para o Display e para a sentinela. (Sem sentinela, apague a
linha `CHARLES_SENTINELA_IP` e use só os dois primeiros IPs.) Não há `CHARLES_STORAGE_IP`: o storage mora
no T110. Os tetos de memória e a retenção do Prometheus já vêm ajustados para uma máquina de 8 GB
(90 dias / 10 GB no SSD); mude à vontade.

## 5. Instalar a máquina principal

```bash
ssh daniel@192.168.1.10
cd ~/charles-v1
sudo ./scripts/bootstrap.sh principal --install-claude --install-editor
```

`--install-claude` instala o Claude Code para o usuário do painel (`charles`) e para o dos agentes
(`agentes`); `--install-editor` instala o code-server. Os dois são opcionais e dá para rodar de novo
depois com eles. O bootstrap pode ser repetido quando quiser.

O que ele faz, em ordem: confere os discos · atualiza o sistema e endurece SSH/firewall/fail2ban ·
instala Docker, Caddy, tmux, ttyd, restic e smartmontools · cria os usuários (cada serviço com o
mínimo de acesso) · instala o Core e o MCP · sobe o Prometheus e o blackbox em Docker (só em
`127.0.0.1`) · liga o backup diário e o monitor de SMART · cria o usuário `agentes`, o token do hook
e o `hook.env` · instala o editor.

Ao final ele mostra os próximos passos. **Faça já o mais importante:**

```bash
sudo cat /etc/charles/credentials/restic-password
```
⚠️ Guarde essa senha **fora do T110** (gerenciador de senhas, papel na gaveta). Sem ela, o backup é
ilegível — inclusive para você.

## 6. Depois da instalação

Os comandos exatos aparecem no resumo do bootstrap. Em resumo:

1. **Seu login do painel:** `charles-admin user-create`, `pin-set`, `totp-enable`.
2. **Pi Display:** `sudo ./scripts/bootstrap.sh display --backend-ca ./backend-root.crt`, com o
   certificado que está em `/etc/charles/pki/backend-root.crt` no T110. Depois, no T110,
   `sudo charles-secret sonda-key-display` (cole o `sudo cat /etc/charles/credentials/sonda-key` do
   Display) e `sudo systemctl restart charles-core`.
3. **Sentinela** (recomendada): seção 10. Faça logo, para o T110 nunca ficar sem alguém de olho nele.
4. **Claude Code:** entre uma vez em cada usuário (o login mostra um endereço para abrir em outro
   aparelho): `sudo -iu charles claude` e `sudo -iu agentes claude`.
5. **Seu PC:** edite o `hosts` (`192.168.1.10 charles.home.arpa`) e confie no certificado
   `backend-root.crt` (DEPLOY.md, seção 10). Só um certificado: não existe mais o do storage.
6. **Telegram** (recomendado): DEPLOY.md, seção 9, na máquina principal.
7. **Confira:** `sudo -u charles-core charles-admin --config /etc/charles/core.toml check`.

## 7. Agentes e editor

- Os agentes rodam no usuário **`agentes`**: sem `sudo`, sem acesso aos segredos do Core
  (`/etc/charles/credentials`), ao banco do Charles nem ao disco de backup (`/srv/backup` é só do root).
  Mesmo um agente com permissão ampla não alcança o backup. Os worktrees ficam em `~agentes/wt`.
- O hook já vem configurado (token só de relatar, `hook.env`, `settings.json`). Confira como o
  usuário `agentes`:
  ```bash
  sudo -u agentes python3 ~agentes/.config/charles/charles_hook.py --teste     # "HTTP 204" = funcionou
  ```
- Para os agentes mexerem em repositórios do GitHub, dê a eles uma chave **só deles**: crie com
  `sudo -u agentes ssh-keygen -t ed25519` e cadastre a pública como *deploy key* (com escrita) em
  cada repositório. Não ponha a sua chave pessoal nem um token com acesso amplo nessa máquina.
- Usar: [AGENTES.md](AGENTES.md) (um worktree por agente) e [EDITOR.md](EDITOR.md). No editor, a
  senha do code-server está em `~agentes/.config/code-server/config.yaml`.

## 8. Discos, backup e saúde

| Disco | Montado em | Guarda |
|---|---|---|
| SSD (sistema) | `/` | Debian, imagens do Docker, Core |
| SSD (dados) | `/srv/data` | métricas do Prometheus, (no futuro) o drive pessoal |
| HDD | `/srv/backup` | repositório restic (criptografado) |

- O backup roda às 03:30 e junta o banco do Core (copiado às 03:00), `/etc/charles` e a pasta do
  stack. Aqui o banco é lido **do próprio disco** (`LOCAL_DB_DIR`): não há SSH nem rsync. A política
  é a de sempre: COMPLETO / PARCIAL / FALHOU, e a retenção só roda depois de um backup completo
  (OPERATIONS.md → "Backup" e "Restaurar o banco do Core").
- O monitor de **SMART** (smartmontools + coletor do node_exporter) alimenta dois alertas: disco que
  declara falha (crítico) e setores ilegíveis por mais de 1 h (aviso). O nome exato das métricas
  depende da versão do pacote e do disco: **confira no primeiro dia** com
  `curl -s 127.0.0.1:9100/metrics | grep smartmon_device_smart_healthy`. Sem saída, o coletor não
  está ligado e o painel não vai alertar sobre o disco.
- ⚠️ **Backup no mesmo computador não é backup completo.** O HDD protege contra o SSD morrer, mas
  não contra incêndio, raio, furto ou ransomware que chegue ao T110. Quando puder, mantenha uma
  cópia externa (um HD externo que você leva para outro lugar, ou o `restic copy` do repositório para
  um armazenamento na nuvem, sempre criptografado pelo restic).

## 9. Riscos e limites

- **Ponto único de falha, com a sentinela como remédio.** Painel, monitoramento, backup e agentes
  estão num computador só: se ele cair, o Core não avisa mais ninguém. Quem avisa, então, é a
  **sentinela** (outro aparelho, na seção 10). Ela só sabe se o painel responde; se a máquina está de
  pé mas o backup falhou, quem avisa é o próprio Core, como sempre. Sem sentinela, o único sinal é o
  resumo das 8 h no Telegram: se ele não vier, a máquina principal caiu.
- **Energia.** Um **nobreak** pequeno é o que mais evita corrupção de disco e perda do banco
  (uma queda de luz com o HDD ligado é o cenário clássico). Sem ele, as escritas do SQLite e do
  restic correm risco em cada queda. Ligue o T110, o roteador e, se der, a sentinela nele: sem
  energia em casa a sentinela também cai, e aí o aviso só chega quando a luz voltar.
- **Consumo e barulho.** É uma torre de servidor ligada 24 h. Estimativa de 40–70 W em repouso
  (uns 30–50 kWh por mês); **meça com um wattímetro** antes de contar com o número.
- **IA local.** Este Xeon não tem AVX2 nem GPU: não é a máquina para rodar modelos locais.
  Os agentes usam a API do Claude na nuvem, então o trabalho pesado da IA não passa por aqui.
- **Memória (estimativa, não medida).** Sistema ~0,3 GB · Core ~0,1 · Docker + Prometheus + blackbox
  ~0,5 · sessão do painel ~0,5 · code-server ~0,5–1 · cada agente ~0,4–0,6 mais o que o build e os
  testes usarem. Com 3 agentes fica perto de 4–5 GB: cabe nos 8 GB, e 16 GB deixam folga. Meça com
  `free -h` e `sudo docker stats --no-stream` depois de alguns dias.
- O alerta `InternetMonitorDown` carrega o rótulo fixo `node: storage` (herdado da topologia de 3
  aparelhos); aqui o nó se chama `principal`. Só afeta o texto do alerta.

## 10. Sentinela: o antigo Pi Backend

O Pi que sobrou não fica parado: vira a **sentinela**. O `charles-sentinela` (um arquivo Python, só
biblioteca padrão, ~64 MB de teto) pede o `/healthz` do painel a cada minuto, conferindo o certificado
do Charles. Depois de **3 falhas seguidas** ele manda uma mensagem no Telegram, e diz se o roteador
responde, para separar "a máquina caiu" de "a rede ou a energia de casa caiu". Enquanto continuar fora,
**lembra a cada 6 h**; quando volta, avisa e diz quanto tempo ficou fora. Uma oscilação isolada
(1 ou 2 falhas) não incomoda ninguém, e mensagens que não saem (sem internet) esperam numa fila.

A sentinela também é um **nó do painel** (sonda e node_exporter): aparece no Infra e no 3D, com a CPU,
a temperatura e o cartão SD dela. Assim os dois se vigiam.

**Instalação**

1. Grave o Raspberry Pi OS Lite 64 bits no cartão (DEPLOY.md, seção 3.1; hostname
   `charles-sentinela`), reserve o IP no roteador (o `CHARLES_SENTINELA_IP` do `cluster.env`) e
   confirme a hora (`timedatectl`). ⚠️ Reaproveitando o cartão do Pi Backend, regrave-o: o sistema
   antigo tem serviços que não devem rodar aqui.
2. No `cluster.env` (nos três aparelhos), `CHARLES_SENTINELA_IP` e, quando tiver o bot do Telegram
   (DEPLOY.md, seção 9), `CHARLES_SENTINELA_CHAT_ID` (o mesmo número do `chat_id` do `core.toml`).
   O ideal é já ter o `CHARLES_SENTINELA_IP` quando instalar o T110 (o `core.toml` e o Prometheus
   nascem com a sentinela). Se o T110 já estava instalado, rode `sudo ./scripts/bootstrap.sh principal`
   de novo: o Prometheus ganha o alvo sozinho, mas o `core.toml` que você já tem **não é
   sobrescrito**: o bootstrap grava `/etc/charles/core.toml.new`; copie para o `core.toml` o bloco
   `[[nodes]]` da sentinela e o `[[volumes]]` do cartão SD (compare com `diff`) e reinicie o Core.
3. Copie o código para o Pi e instale, com o certificado que está no T110:
   ```bash
   scp daniel@192.168.1.10:/etc/charles/pki/backend-root.crt ./     # no seu PC ou no Pi
   sudo ./scripts/bootstrap.sh sentinela --backend-ca ./backend-root.crt
   ```
   O bootstrap mostra a impressão digital do certificado: ela tem de ser **igual** à mostrada no fim
   do bootstrap do T110.
4. Cadastre as chaves, como o resumo do bootstrap manda: no T110, `sudo charles-secret
   sonda-key-sentinela` (cole o `sudo cat /etc/charles/credentials/sonda-key` da sentinela) e
   `sudo systemctl restart charles-core`; na sentinela, `sudo charles-secret telegram-bot-token` (o
   mesmo bot do Core, ou um bot só dela).
5. Ligue e teste:
   ```bash
   sudo systemctl restart charles-sentinela
   sudo systemctl status charles-sentinela
   ```
   O resumo do bootstrap traz o comando de teste (`--teste`), que confere o painel e manda uma
   mensagem de teste.
6. **Teste de verdade, uma vez:** desligue o T110 por uns 4 minutos. A mensagem de queda tem de
   chegar, e a de volta quando ele religar. Sem esse teste, você não sabe se o aviso funciona.

**Limites:** vigia só o painel; não substitui o aviso do Core para backup, disco e alertas. Se a
energia da casa cai, ela cai junto. Se você usa o mesmo bot do Core, o token do bot passa a estar em
mais um aparelho (um segundo bot só da sentinela isola isso).

**Se você já tinha o Pi Backend instalado e com dados:** instale a máquina principal, restaure nela
a cópia mais nova do banco seguindo OPERATIONS.md → "Restaurar o banco do Core" (o banco é o mesmo
formato), e só depois reaproveite o Pi como sentinela.

## 11. Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| bootstrap: "o papel 'principal' pede CHARLES_TOPOLOGY=principal" | `cluster.env` é o de 3 aparelhos | use o modelo `deploy/cluster.principal.env.example` |
| bootstrap: "/srv/data não é um ponto de montagem" | partições não montadas | seção 3, passo 5 (`mount -a`) |
| bootstrap: "estão no MESMO disco" | dados e backup no mesmo disco físico | o backup precisa do HDD; refaça o particionamento |
| painel: "Prometheus indisponível" | container parado | `sudo docker compose --project-directory /opt/charles/storage ps` |
| Display ou sentinela "sonda inacessível" | falta a chave ou a hora está errada | `charles-secret sonda-key-display` (ou `-sentinela`); `timedatectl` nos dois |
| sentinela: nenhuma mensagem chega | token ou chat_id errados, bot sem `/start`, ou serviço parado | `sudo journalctl -u charles-sentinela -n 20`; rode o `--teste` |
| sentinela: avisa que caiu, mas o painel abre | certificado diferente do instalado, ou hora errada | reinstale com `--backend-ca`; `timedatectl` |
| hook: erro de certificado | o Caddy ainda não tinha gerado o certificado | espere um minuto e repita o `--teste`; se persistir, `journalctl -u caddy` |
| editor: "ainda não ligado" | code-server parado ou porta diferente | `systemctl status code-server@agentes`; `CHARLES_EDITOR_UPSTREAM=127.0.0.1:8443` |
