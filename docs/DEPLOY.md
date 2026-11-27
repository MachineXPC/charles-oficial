# Instalação do Charles V2 — passo a passo

> **O servidor do Charles é o Dell T110 II.** Para instalar assim, siga **[PRINCIPAL.md](PRINCIPAL.md)**:
> o T110 faz o papel do backend e do storage (e hospeda agentes e editor), o Pi Display mostra o
> painel e um Pi vira a sentinela. **Este guia descreve a topologia antiga de 3 aparelhos** (Pi
> Backend, Pi Display e um nó de storage à parte), que continua funcionando; as seções de Telegram
> (9) e do seu PC (10) valem para as duas.

Ordem: **nó de storage → Pi Backend → Pi Display**. Cada nó leva de 15 a 40 minutos (um Raspberry
Pi é lento para instalar pacotes). Avisos de risco aparecem como ⚠️.

> Quer só ver o painel antes de ter o hardware? Rode o modo demo no seu PC:
> `./scripts/dev/run-demo.sh` e abra http://127.0.0.1:8700. No **Windows**, veja antes
> "Windows: use o WSL" logo abaixo.

### Topologia antiga com só 2 Raspberry Pi 3B (sem nó de storage)

Para quem só tem **2 Raspberry Pi 3B de 1 GB** e ainda não tem o servidor (o T110 II da topologia
nova resolve isso: [PRINCIPAL.md](PRINCIPAL.md)); o nó de storage (mini PC, Wyse ou um terceiro Pi)
vem depois. Com 1 GB, **cada Pi aguenta um papel pesado só**: o Backend já tem o Claude
Code (até 600 MB) + o Core; o Display já tem o Chromium. **Não** coloque Prometheus/Docker em nenhum
dos dois. Instale assim:

1. pule as seções 4 e 6 (discos e storage);
2. instale o **Backend** (seção 7) e o **Display** (seção 8), nessa ordem;
3. no backend, edite `/etc/charles/core.toml` e **comente o bloco `[prometheus]`** (ponha `#` no
   começo de cada linha dele) e o nó `storage` em `[[nodes]]` e `[[volumes]]`; depois
   `sudo systemctl restart charles-core`. (Se você esquecer, o Core sobe do mesmo jeito e mostra
   "certificado/senha do storage ainda não instalado" — mas fica mais claro comentando.)

O que funciona assim: login com 2FA, painel, terminal do Claude, kanban, globo de conexões, bloqueios
do fail2ban, reinício de serviços, avisos de segurança e resumo da manhã no Telegram (o resumo diz
"sem dados" para internet e backup).

O que **não** funciona até existir o storage (e o painel diz "sem dados"/"não configurado", nunca um
número inventado): métricas e histórico de CPU/RAM/temperatura, alertas do Prometheus (incluindo os
avisos de alerta no Telegram), monitor de internet e o **backup fora do backend** — só existem as 7
cópias diárias do banco no próprio cartão SD (veja OPERATIONS.md → "Backup").

Alternativa (se o backup importar mais que a tela fixa): usar o 2º Pi como **storage** (Prometheus +
backup, sem Chromium) e abrir o painel pelo navegador do seu PC. Não use o mesmo Pi como Display **e**
storage: Chromium + Docker + Prometheus não cabem com folga em 1 GB.

### Windows: use o WSL

Os scripts são Bash e rodam em Linux. No Windows, use o **WSL** (Ubuntu ou Debian):
1. No PowerShell como administrador: `wsl --install -d Debian` (reinicie se pedir).
2. **Dentro do WSL**, clone no disco do Linux (não em `/mnt/c/...`, que é lento e mexe nas permissões):
   ```bash
   sudo apt install -y git python3-venv rsync
   cd ~ && git clone https://github.com/MachineXPC/charles-v1.git && cd charles-v1
   ./scripts/dev/run-demo.sh
   ```
3. Se você já clonou pelo Git do **Windows** e aparece `set: pipefail: invalid option name`, os
   arquivos estão com finais de linha CRLF. O repositório tem um `.gitattributes` que força LF;
   para consertar uma cópia antiga, dentro dela:
   ```bash
   git add --renormalize . && git status      # não deve sobrar nada modificado
   git rm -r --cached -q . && git reset --hard  # reescreve a cópia de trabalho com LF
   ```
   (`git reset --hard` descarta alterações locais não salvas: faça commit delas antes.)
   Também ajuda configurar o Git do Windows: `git config --global core.autocrlf input`.

---

## 0. O que você precisa

| Item | Observação |
|---|---|
| 2 cartões microSD de 16 GB+ (Backend e Display) | de preferência classe **A1** (mais rápidos com arquivos pequenos) |
| **Fonte oficial de 5,1 V / 2,5 A** para cada Pi | fonte de celular fraca causa *subtensão* — a causa nº 1 de travamentos. O painel avisa quando acontece |
| Cabo de rede para o Backend e o storage | Wi-Fi funciona, mas cabo é mais estável para servidor |
| Monitor HDMI + teclado (mouse opcional) para o Display | o teclado é necessário para falar com o Claude pela tela |
| **Nó de storage** + **2 discos separados**: um de dados e um de backup | escolha sua: um Raspberry Pi 3B (1 GB), um Wyse 3040 (2 GB) ou um mini PC x86. Tudo funciona em qualquer um; veja a seção "Usando um Raspberry Pi 3B (ou outro nó pequeno) como storage". (Na topologia nova, esse papel é do T110 II.) |
| Seu PC com terminal | Windows (PowerShell), Linux ou macOS |

Os discos de dados e de backup **precisam ser discos físicos diferentes** (o bootstrap confere e se
recusa a continuar se forem o mesmo): backup no mesmo disco dos dados não protege contra o disco
morrer.

## 1. Rede: IPs fixos

No painel do seu roteador, procure **"Reserva de DHCP"** (ou "IP fixo por MAC") e reserve um IP
para cada aparelho. Anote:

```
Backend  192.168.1.10
Display  192.168.1.11
Storage  192.168.1.12
```

Os números são exemplo — use a faixa da sua rede (`ipconfig` no Windows / `ip -4 addr` no Linux
mostram a sua).

## 2. Sua chave SSH (no seu PC, uma vez só)

```bash
ssh-keygen -t ed25519 -C "daniel-pc"
```
Aperte Enter para aceitar o local padrão e **defina uma senha para a chave**. Ela cria
`~/.ssh/id_ed25519` (privada — nunca compartilhe) e `~/.ssh/id_ed25519.pub` (pública — essa pode).

Mostre a pública (você vai colar no Raspberry Pi Imager):
```bash
cat ~/.ssh/id_ed25519.pub
```

## 3. Gravar o sistema

### 3.1 Raspberry Pis
Sistema dos Pis: **Raspberry Pi OS Lite 64 bits** (a versão **sem desktop**). A versão com desktop
gasta RAM e cartão com coisas que um servidor não usa, e o painel do Display sobe sozinho, sem ela.

1. Instale o **Raspberry Pi Imager** no PC.
2. Dispositivo: o modelo do seu Pi. Sistema: *Raspberry Pi OS (other) → **Raspberry Pi OS Lite (64-bit)***.
3. Em **Editar configurações**:
   - Hostname: `charles-backend` (e nos outros cartões `charles-display` / `charles-storage`)
   - Usuário: `daniel` + uma senha forte (ela serve para o `sudo`)
   - Fuso: `America/Sao_Paulo`, teclado `br`
   - Aba **Serviços**: ativar SSH → **"Permitir apenas autenticação por chave pública"** → cole sua chave
4. Grave, coloque no Pi, ligue com o cabo de rede.

### 3.2 Nó de storage
- **Se for um Raspberry Pi:** igual ao 3.1, com hostname `charles-storage`. O sistema fica no
  microSD; os dois discos vão nas portas USB (veja a seção sobre nós pequenos).
- **Se for um x86 (Wyse 3040, mini PC):**
  1. Baixe o **Debian 13 (netinst)** e grave num pendrive (Imager, Rufus ou balenaEtcher).
  2. Instale no disco de **sistema** (no Wyse 3040, a memória interna eMMC). ⚠️ Na tela de discos,
     confira o tamanho antes de confirmar — **não** instale em cima dos discos de dados e backup.
  3. **Deixe a senha de root em branco** (assim seu usuário ganha `sudo` automaticamente).
  4. Usuário: `daniel`. Hostname: `charles-storage`.
  5. Na seleção de software, marque **só** "Servidor SSH" e "utilitários padrão".
  6. Depois do primeiro boot, do seu PC:
     ```bash
     ssh-copy-id daniel@192.168.1.12      # envia sua chave pública
     ssh daniel@192.168.1.12              # teste: deve entrar sem pedir a senha do usuário
     ```

### 3.3 Relógio certo (obrigatório)
As sondas só aceitam pedidos com **até 30 s de diferença** de horário (proteção contra pedidos
repetidos), e o 2FA também depende do relógio. O Raspberry Pi **não tem bateria de relógio**: ele
acerta a hora pela internet com o `systemd-timesyncd`. Em cada nó, confira:
```bash
timedatectl          # deve dizer "System clock synchronized: yes" e "NTP service: active"
sudo timedatectl set-ntp true     # se o NTP estiver desligado
```
Se o roteador bloquear NTP, as sondas vão aparecer como "inacessíveis" no painel.

### 3.4 Teste o acesso aos três
```bash
ssh daniel@192.168.1.10   # backend
ssh daniel@192.168.1.11   # display
ssh daniel@192.168.1.12   # storage
```

## 4. Discos do nó de storage

⚠️ **Formatar APAGA tudo do disco.** Faça com calma, conferindo o tamanho de cada um.

```bash
ssh daniel@192.168.1.12
sudo apt install -y parted
lsblk -o NAME,SIZE,MODEL,MOUNTPOINT
```
Identifique os dois discos pelo **tamanho e modelo**. O disco do sistema é o que tem `/` em
MOUNTPOINT (no Pi é o `mmcblk0`, o microSD) — **não mexa nele**. Nos comandos abaixo, troque `sdX`
pelo disco de **dados** e `sdY` pelo de **backup** (use o maior para dados; o de backup precisa
caber os dados com folga):

```bash
# dados (métricas do Prometheus, drive pessoal no futuro)
sudo parted -s /dev/sdX mklabel gpt mkpart data ext4 0% 100%
sudo mkfs.ext4 -L charles-data /dev/sdX1

# backup
sudo parted -s /dev/sdY mklabel gpt mkpart backup ext4 0% 100%
sudo mkfs.ext4 -L charles-backup /dev/sdY1

# montar sempre no boot (nofail: se um disco faltar, o sistema ainda liga)
sudo mkdir -p /srv/data /srv/backup
echo 'LABEL=charles-data   /srv/data   ext4 defaults,noatime,nofail 0 2' | sudo tee -a /etc/fstab
echo 'LABEL=charles-backup /srv/backup ext4 defaults,noatime,nofail 0 2' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount -a
df -h /srv/data /srv/backup      # os dois precisam aparecer, cada um no seu disco
```

## 5. Levar o código para cada nó

Do seu PC (na pasta onde você clonou o `charles-v1`):
```bash
cp deploy/cluster.env.example deploy/cluster.env
# edite deploy/cluster.env: IPs (inclusive o do roteador), seu usuário, cidade (lat/lon)
for ip in 192.168.1.12 192.168.1.10 192.168.1.11; do
  rsync -a --exclude .venv --exclude .dev ./ daniel@$ip:~/charles-v1/
done
```
(No Windows, rode isto **dentro do WSL** — veja "Windows: use o WSL" no começo.)

O mesmo `cluster.env` vai para os três.

## 6. Storage

```bash
ssh daniel@192.168.1.12
cd ~/charles-v1
sudo ./scripts/bootstrap.sh storage
```
O que acontece: atualiza o sistema, endurece SSH/firewall/fail2ban, instala Docker, sobe Caddy +
Prometheus + blackbox (monitor de internet), cria o repositório de backup criptografado e a sonda.
Os dados do Prometheus ficam no disco de dados (`/srv/data/prometheus`), com retenção de 15 dias
ou 2 GB e tetos de memória por container pensados para 1 GB de RAM — tudo ajustável no
`cluster.env` (bloco "nó de storage"). Rodar de novo é seguro: se uma configuração mudou, os
containers afetados são reiniciados.

No fim, ele mostra os próximos passos. **Faça já o mais importante:**
```bash
sudo cat /etc/charles/credentials/restic-password
```
⚠️ Guarde essa senha **fora do nó de storage** (gerenciador de senhas, papel na gaveta). Sem ela, o
backup é ilegível — inclusive para você.

## 7. Backend (Pi)

> Os nós não têm a sua chave SSH (ela fica só no seu PC), então **arquivos entre nós são
> copiados pelo seu PC** com `scp -3` (o arquivo passa pelo PC de um nó para o outro).

1. **No seu PC**, leve a chave pública do backup (criada pelo storage) para o backend:
   ```bash
   scp -3 daniel@192.168.1.12:/opt/charles/storage/pki/backup-pubkey.pub daniel@192.168.1.10:~/
   ```
2. No backend, instale (com o Claude Code junto):
   ```bash
   ssh daniel@192.168.1.10
   cd ~/charles-v1
   sudo ./scripts/bootstrap.sh backend --backup-pubkey ~/backup-pubkey.pub --install-claude
   ```
3. Seu login do painel, PIN e 2FA:
   ```bash
   sudo -u charles-core charles-admin --config /etc/charles/core.toml user-create daniel
   sudo -u charles-core charles-admin --config /etc/charles/core.toml pin-set daniel
   sudo apt install -y qrencode   # mostra o QR code no terminal
   sudo -u charles-core charles-admin --config /etc/charles/core.toml totp-enable daniel
   ```
   Use um app autenticador (Aegis, 2FAS, Google Authenticator) para ler o QR code.
4. Segredos do storage → backend. Em **outra janela**, no storage:
   ```bash
   sudo cat /etc/charles/credentials/prometheus-password
   sudo cat /etc/charles/credentials/sonda-key
   ```
   No backend, cole cada um quando pedir (não aparece na tela):
   ```bash
   sudo charles-secret prometheus-password
   sudo charles-secret sonda-key-storage
   ```
   O certificado do storage: **no seu PC**
   ```bash
   scp -3 daniel@192.168.1.12:/opt/charles/storage/pki/storage-root.crt daniel@192.168.1.10:~/
   ```
   e no backend:
   ```bash
   sudo ./scripts/install-ca.sh ~/storage-root.crt /etc/charles/pki/storage-root.crt
   sudo systemctl restart charles-core
   ```
   O `install-ca.sh` mostra a impressão digital: confira com a que o bootstrap do storage mostrou.
5. Login do Claude Code (uma vez):
   ```bash
   sudo -iu charles
   claude          # siga o login: abra o link no PC, cole o código de volta
   exit
   sudo systemctl restart charles-claude charles-ttyd
   ```
6. Confira:
   ```bash
   sudo -u charles-core charles-admin --config /etc/charles/core.toml check
   sudo -iu charles /opt/charles/mcp/venv/bin/python /opt/charles/bin/charles-mcp-check.py
   ```
   O `check` vai acusar o display como inacessível até o passo 8 — normal.

> No fim do bootstrap do backend aparece **"REINICIE este nó"**: o backend passa a reservar só
> 16 MB de RAM para a GPU (`gpu_mem=16`, ele não tem monitor), e isso só vale depois de
> `sudo reboot`. O bootstrap nunca reinicia sozinho.

## 8. Display (Pi)

No seu PC, leve o certificado do backend para o display:
```bash
scp -3 daniel@192.168.1.10:/etc/charles/pki/backend-root.crt daniel@192.168.1.11:~/
```
No display:
```bash
ssh daniel@192.168.1.11
cd ~/charles-v1
sudo ./scripts/bootstrap.sh display --backend-ca ~/backend-root.crt
```
Ele pede para você confirmar a impressão digital do certificado — compare com a que o bootstrap do
backend mostrou.

Leve a chave da sonda deste Pi para o backend:
```bash
sudo cat /etc/charles/credentials/sonda-key            # (no display)
sudo charles-secret sonda-key-display && sudo systemctl restart charles-core   # (no backend)
```
Reinicie o display: `sudo reboot`. Ele liga direto no painel. Na primeira vez, entre com usuário,
senha (e código 2FA) e marque **"Este é o painel fixo"**.

## 9. Avisos no Telegram (opcional, recomendado)

O Charles manda para o seu celular: alerta que começou e que resolveu, eventos de segurança e um
resumo às 8 h (se o resumo não chegar, o backend caiu). De madrugada (23h–7h) só o que é crítico
toca. O bot **só envia** — ninguém controla o Charles pelo Telegram.

1. No celular, abra o Telegram, procure **@BotFather**, mande `/newbot` e escolha um nome (ex.:
   "Charles do Daniel") e um usuário terminado em `bot`. Ele responde com um **token**
   (`123456789:AAH...`). Trate-o como senha.
2. No backend, grave o token (não aparece na tela):
   ```bash
   sudo charles-secret telegram-bot-token
   ```
3. No Telegram, abra o seu bot e mande `/start`. Depois, no backend:
   ```bash
   sudo -u charles-core charles-admin --config /etc/charles/core.toml telegram-chat-id
   ```
   Ele mostra `chat_id = 123456789 (Daniel; ...)`.
4. Ative no `core.toml` (descomente o bloco `[telegram]` no fim e ponha o seu `chat_id`):
   ```bash
   sudo nano /etc/charles/core.toml
   sudo systemctl restart charles-core
   sudo -u charles-core charles-admin --config /etc/charles/core.toml telegram-test
   ```
   A mensagem de teste deve chegar em segundos. Se der `HTTP 401`, o token está errado; `HTTP 400`,
   o `chat_id` está errado ou faltou o `/start`.

> Rodar o bootstrap de novo **não** apaga suas edições no `core.toml`: se o modelo mudou, a versão
> nova fica ao lado, em `core.toml.new`, para você comparar.

## 10. Seu PC

1. **Nomes:** adicione ao arquivo hosts
   (Windows: abra o Bloco de Notas como administrador → `C:\Windows\System32\drivers\etc\hosts`;
   Linux/macOS: `sudo nano /etc/hosts`):
   ```
   192.168.1.10 charles.home.arpa
   192.168.1.12 storage.charles.home.arpa
   ```
2. **Certificados:** copie `backend-root.crt` e `storage-root.crt` e confie neles:
   - Windows (PowerShell como administrador): `certutil -addstore -f ROOT backend-root.crt`
   - Linux: `sudo cp *.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates`
   - Firefox usa o próprio repositório: Configurações → Certificados → Importar.
3. Abra https://charles.home.arpa.

## 11. Checklist final

- [ ] `charles-admin check` no backend termina com "Tudo certo."
- [ ] O painel mostra os 3 nós **online** (visão Infra) e o status geral verde (ou com motivos que você entende)
- [ ] O terminal do painel abre o Claude; feche a aba e abra de novo — a conversa continua
- [ ] Botão **Bloquear** esconde o terminal; o PIN desbloqueia
- [ ] Painel **Internet** mostra "Internet OK" e o roteador respondendo
- [ ] Clique em **Pi Backend** → "Terminal web" → **Reiniciar** (duas vezes, para confirmar):
      o terminal volta em segundos
- [ ] (Se configurou o Telegram) `charles-admin telegram-test` chega no celular
- [ ] Peça ao Claude: *"crie uma tarefa para revisar o backup amanhã"* — ela aparece no kanban
- [ ] No storage: `sudo systemctl start charles-backup` e depois `journalctl -u charles-backup -n 20`
      → "backup concluído"; o painel mostra **Backup em dia**
- [ ] Do seu PC: `ssh root@192.168.1.10` é **recusado** (root bloqueado) e
      `ssh -o PubkeyAuthentication=no daniel@192.168.1.10` é **recusado** (senha desligada)

## Usando um Raspberry Pi 3B (ou outro nó pequeno) como storage

**Só na topologia de 3 aparelhos** (na topologia nova, o storage é o T110 II). O nó de storage pode
ser um Raspberry Pi 3B de 1 GB, um Wyse 3040 de 2 GB ou um mini PC x86: o Charles funciona em qualquer
um deles, e os padrões foram escolhidos para o caso mais apertado, 1 GB de RAM. O que muda num nó
pequeno:

- **1 GB de RAM.** O storage roda Prometheus, Caddy e blackbox em containers, com tetos de memória
  configuráveis no `cluster.env`: Prometheus `320m`, Caddy `96m`, blackbox `64m` (cada um com
  `GOMEMLIMIT` em ~80% do teto) e o backup (restic) com `MemoryMax=300M`. São **pontos de partida,
  ainda não validados no hardware real**: depois de alguns dias, confira com
  `sudo docker stats --no-stream` e ajuste. Num nó com mais memória, pode subir os valores.
- **Retenção do Prometheus:** 15 dias ou 2 GB (o que vier primeiro). Menos histórico = menos RAM e
  menos disco. Ajuste em `CHARLES_PROM_RETENTION_TIME` / `CHARLES_PROM_RETENTION_SIZE`.
- **USB 2.0 compartilhado com a rede.** No Pi 3B, as 4 portas USB **e** a porta de rede dividem o
  mesmo barramento USB 2.0 (~35 MB/s na prática, somando tudo). Funciona para métricas e backup
  diário, mas o backup e a rede disputam a mesma via — por isso o backup roda de madrugada, com
  prioridade baixa.
- **SSD por adaptador USB de boa qualidade**, com chip conhecido por funcionar bem no Linux
  (ex.: ASMedia ASM1153E/ASM235CM). Adaptador ruim é a causa nº 1 de disco que "some" e volta;
  se `dmesg` mostrar o disco desconectando, troque o adaptador antes de culpar o disco.
- **HD de 3,5" precisa de hub USB com fonte própria**: o Pi não alimenta um HD grande. SSD de 2,5"
  costuma funcionar direto, mas dois discos ao mesmo tempo podem passar do que o Pi aguenta —
  na dúvida, hub com fonte.
- **Fonte oficial de 5,1 V / 2,5 A.** Com discos pendurados no USB, fonte fraca derruba o Pi
  (o painel mostra "subtensão").
- **O sistema fica no microSD**; o Pi 3B não dá boot de forma confiável por USB. Os dados que
  escrevem o tempo todo (Prometheus) já vão para o disco de dados, não para o cartão.
- **Cgroup de memória:** os tetos só valem se o kernel tiver o controle de memória ativo. O
  bootstrap confere e, se faltar, avisa no resumo final o que acrescentar no
  `/boot/firmware/cmdline.txt` (e que é preciso reiniciar).

## Problemas comuns na instalação

| Sintoma | Causa provável | Solução |
|---|---|---|
| bootstrap para em "nenhuma chave SSH" | a chave não foi para o `authorized_keys` | `ssh-copy-id daniel@IP` do seu PC e rode de novo |
| bootstrap recusa o firewall | você está conectado de fora do `CHARLES_LAN_CIDR` | corrija o CIDR no `cluster.env` |
| storage para em "Discos de dados e backup montados" | passo 4 não feito / `mount -a` falhou | `lsblk`, `cat /etc/fstab`, `sudo mount -a` |
| storage diz que dados e backup estão no MESMO disco | as duas partições estão no mesmo disco físico | use dois discos diferentes (passo 4) |
| Display mostra erro de certificado | CA do backend não instalada | rode o bootstrap do display com `--backend-ca` |
| Painel diz "Prometheus inacessível" | faltou a senha ou o certificado do storage no backend | passo 7.4 |
| Nó aparece "fora do ar" | firewall do nó ou node_exporter parado | `systemctl status prometheus-node-exporter`; `sudo ufw status` |
| Internet diz "Rede de casa fora", mas a internet funciona | `CHARLES_ROUTER_IP` errado (ou o roteador não responde a ping) | `ip route \| grep default` no storage; corrija o `cluster.env` e rode o bootstrap do storage de novo |
| Painel de internet "Sem medições" | blackbox parado | no storage: `sudo docker compose --project-directory /opt/charles/storage logs blackbox` |
| Reiniciar serviço dá "polkit"/"não autorizado" | regra do polkit ausente | `ls /etc/polkit-1/rules.d/50-charles.rules`; rode o bootstrap do backend de novo |
| Telegram: `HTTP 400 chat not found` | faltou mandar `/start` para o bot, ou `chat_id` errado | passo 9.3 |
