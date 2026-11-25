# Instalação do Charles V1 — passo a passo

Ordem: **mini PC (storage) → Pi Backend → Pi Display**. Cada nó leva de 15 a 40 minutos (o Pi 3B é
lento para instalar pacotes). Avisos de risco aparecem como ⚠️.

> Quer só ver o painel antes de ter o hardware? Rode o modo demo no seu PC:
> `./scripts/dev/run-demo.sh` e abra http://127.0.0.1:8700.

---

## 0. O que você precisa

| Item | Observação |
|---|---|
| 2 cartões microSD de 16 GB+ | de preferência classe **A1** (mais rápidos com arquivos pequenos) |
| **Fonte oficial de 5,1 V / 2,5 A** para cada Pi | fonte de celular fraca causa *subtensão* — a causa nº 1 de travamentos. O painel avisa quando acontece |
| Cabo de rede para o Backend e o mini PC | Wi-Fi funciona, mas cabo é mais estável para servidor |
| Monitor HDMI + teclado (mouse opcional) para o Display | o teclado é necessário para falar com o Claude pela tela |
| Mini PC usado (x86, ideal 8 GB de RAM) + os 3 SSDs | ex.: Lenovo ThinkCentre Tiny, Dell OptiPlex Micro, HP EliteDesk Mini |
| Seu PC com terminal | Windows (PowerShell), Linux ou macOS |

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

### 3.1 Raspberry Pis (os dois)
1. Instale o **Raspberry Pi Imager** no PC.
2. Dispositivo: *Raspberry Pi 3*. Sistema: *Raspberry Pi OS (other) → **Raspberry Pi OS Lite (64-bit)***.
3. Em **Editar configurações**:
   - Hostname: `charles-backend` (e no outro cartão `charles-display`)
   - Usuário: `daniel` + uma senha forte (ela serve para o `sudo`)
   - Fuso: `America/Sao_Paulo`, teclado `br`
   - Aba **Serviços**: ativar SSH → **"Permitir apenas autenticação por chave pública"** → cole sua chave
4. Grave, coloque no Pi, ligue com o cabo de rede.

### 3.2 Mini PC
1. Baixe o **Debian 13 (netinst)** e grave num pendrive (Imager, Rufus ou balenaEtcher).
2. Instale no **SSD de 120 GB**. ⚠️ Na tela de discos, confira o tamanho antes de confirmar.
3. **Deixe a senha de root em branco** (assim seu usuário ganha `sudo` automaticamente).
4. Usuário: `daniel`. Hostname: `charles-storage`.
5. Na seleção de software, marque **só** "Servidor SSH" e "utilitários padrão".
6. Depois do primeiro boot, do seu PC:
   ```bash
   ssh-copy-id daniel@192.168.1.12      # envia sua chave pública
   ssh daniel@192.168.1.12              # teste: deve entrar sem pedir a senha do usuário
   ```

### 3.3 Teste o acesso aos três
```bash
ssh daniel@192.168.1.10   # backend
ssh daniel@192.168.1.11   # display
ssh daniel@192.168.1.12   # storage
```

## 4. Discos do mini PC

⚠️ **Formatar APAGA tudo do disco.** Faça com calma, conferindo o tamanho de cada um.

```bash
ssh daniel@192.168.1.12
sudo apt install -y parted
lsblk -o NAME,SIZE,MODEL,MOUNTPOINT
```
Identifique pelo tamanho: o de ~447 G é o de **480 GB**; o de ~223 G é o de **240 GB**. O de 120 GB
é o que já tem o sistema (tem `/` em MOUNTPOINT) — **não mexa nele**. Nos comandos abaixo,
troque `sdX` pelo de 480 GB e `sdY` pelo de 240 GB:

```bash
# 480 GB → dados (Gitea, drive)
sudo parted -s /dev/sdX mklabel gpt mkpart data ext4 0% 100%
sudo mkfs.ext4 -L charles-data /dev/sdX1

# 240 GB → backup
sudo parted -s /dev/sdY mklabel gpt mkpart backup ext4 0% 100%
sudo mkfs.ext4 -L charles-backup /dev/sdY1

# montar sempre no boot (nofail: se um disco faltar, o sistema ainda liga)
sudo mkdir -p /srv/data /srv/backup
echo 'LABEL=charles-data   /srv/data   ext4 defaults,noatime,nofail 0 2' | sudo tee -a /etc/fstab
echo 'LABEL=charles-backup /srv/backup ext4 defaults,noatime,nofail 0 2' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount -a
df -h /srv/data /srv/backup      # deve mostrar ~440G e ~220G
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
(No Windows sem rsync: `scp -r charles-v1 daniel@IP:~/` — mas apague a pasta `.venv` antes.)

O mesmo `cluster.env` vai para os três.

## 6. Storage (mini PC)

```bash
ssh daniel@192.168.1.12
cd ~/charles-v1
sudo ./scripts/bootstrap.sh storage
```
O que acontece: atualiza o sistema, endurece SSH/firewall/fail2ban, instala Docker, sobe Caddy +
Prometheus + blackbox (monitor de internet) + Gitea, cria o repositório de backup criptografado e o
agente. Rodar de novo é seguro: se uma configuração mudou, os containers afetados são reiniciados.

No fim, ele mostra os próximos passos. **Faça já o mais importante:**
```bash
sudo cat /etc/charles/credentials/restic-password
```
⚠️ Guarde essa senha **fora do mini PC** (gerenciador de senhas, papel na gaveta). Sem ela, o
backup é ilegível — inclusive para você.

Crie seu usuário no Gitea (o comando está no resumo do bootstrap).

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
   sudo cat /etc/charles/credentials/agent-key
   ```
   No backend, cole cada um quando pedir (não aparece na tela):
   ```bash
   sudo charles-secret prometheus-password
   sudo charles-secret agent-key-storage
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

Leve a chave do agente deste Pi para o backend:
```bash
sudo cat /etc/charles/credentials/agent-key            # (no display)
sudo charles-secret agent-key-display && sudo systemctl restart charles-core   # (no backend)
```
Reinicie o display: `sudo reboot`. Ele liga direto no painel. Na primeira vez, entre com usuário,
senha (e código 2FA) e marque **"Este é o painel fixo"**.

## 9. Gitea no painel (opcional)

No storage, gere o token de leitura (comando no resumo do bootstrap do storage). No backend:
```bash
sudo charles-secret gitea-token
sudo nano /etc/charles/core.toml      # descomente o bloco [gitea]
sudo systemctl restart charles-core
```

## 10. Avisos no Telegram (opcional, recomendado)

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

## 11. Seu PC

1. **Nomes:** adicione ao arquivo hosts
   (Windows: abra o Bloco de Notas como administrador → `C:\Windows\System32\drivers\etc\hosts`;
   Linux/macOS: `sudo nano /etc/hosts`):
   ```
   192.168.1.10 charles.home.arpa
   192.168.1.12 storage.charles.home.arpa git.charles.home.arpa
   ```
2. **Certificados:** copie `backend-root.crt` e `storage-root.crt` e confie neles:
   - Windows (PowerShell como administrador): `certutil -addstore -f ROOT backend-root.crt`
   - Linux: `sudo cp *.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates`
   - Firefox usa o próprio repositório: Configurações → Certificados → Importar.
3. Abra https://charles.home.arpa e https://git.charles.home.arpa.

## 12. Checklist final

- [ ] `charles-admin check` no backend termina com "Tudo certo."
- [ ] O painel mostra os 3 nós **online** e o reator verde (ou com motivos que você entende)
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

## Problemas comuns na instalação

| Sintoma | Causa provável | Solução |
|---|---|---|
| bootstrap para em "nenhuma chave SSH" | a chave não foi para o `authorized_keys` | `ssh-copy-id daniel@IP` do seu PC e rode de novo |
| bootstrap recusa o firewall | você está conectado de fora do `CHARLES_LAN_CIDR` | corrija o CIDR no `cluster.env` |
| storage para em "SSDs montados" | passo 4 não feito / `mount -a` falhou | `lsblk`, `cat /etc/fstab`, `sudo mount -a` |
| Display mostra erro de certificado | CA do backend não instalada | rode o bootstrap do display com `--backend-ca` |
| Painel diz "Prometheus inacessível" | faltou a senha ou o certificado do storage no backend | passo 7.4 |
| Nó aparece "fora do ar" | firewall do nó ou node_exporter parado | `systemctl status prometheus-node-exporter`; `sudo ufw status` |
| Internet diz "Rede de casa fora", mas a internet funciona | `CHARLES_ROUTER_IP` errado (ou o roteador não responde a ping) | `ip route \| grep default` no storage; corrija o `cluster.env` e rode o bootstrap do storage de novo |
| Painel de internet "Sem medições" | blackbox parado | no storage: `sudo docker compose --project-directory /opt/charles/storage logs blackbox` |
| Reiniciar serviço dá "polkit"/"não autorizado" | regra do polkit ausente | `ls /etc/polkit-1/rules.d/50-charles.rules`; rode o bootstrap do backend de novo |
| Telegram: `HTTP 400 chat not found` | faltou mandar `/start` para o bot, ou `chat_id` errado | passo 10.3 |
