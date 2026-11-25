# Operação do Charles V1 (guia do dia a dia)

Atalho usado abaixo: `ADMIN="sudo -u charles-core charles-admin --config /etc/charles/core.toml"`
(cole essa linha no terminal do backend uma vez por sessão).

## Usar o Claude

| De onde | Como |
|---|---|
| Painel (Display ou navegador) | painel **Claude · Terminal**; "Expandir" ocupa a tela |
| SSH do seu PC | `ssh daniel@192.168.1.10` → `sudo -iu charles tmux -L charles attach -t charles` |

Para sair do tmux **sem fechar o Claude**: `Ctrl+B` e depois `D`. A conversa continua lá.
Se o Claude fechar, ele reabre sozinho em 5 s continuando a última conversa.

Pedidos que usam as ferramentas do Charles (MCP):
- "Como estão os servidores?" · "Tem algum alerta?" · "Para onde o backend está se conectando?"
- "Crie uma tarefa urgente: trocar a fonte do Pi Display" · "Conclua a tarefa 7" · "O backup está em dia?"

## Ver se está tudo bem

```bash
$ADMIN check                                   # diagnóstico completo
systemctl status charles-core charles-claude charles-ttyd caddy charles-agent
journalctl -u charles-core -n 50 --no-pager    # logs do Core (JSON, um evento por linha)
$ADMIN audit --limit 30                        # logins, bloqueios, tokens
sudo fail2ban-client status sshd               # IPs bloqueados
```
No storage: `cd /opt/charles/storage && sudo docker compose ps` e `sudo docker compose logs --tail 50 gitea`.

## Atualizar

**Sistema:** as atualizações de segurança já são automáticas. Quando o painel mostrar
"reinício pendente", escolha um horário e rode `sudo reboot`.

**Charles:** do seu PC, envie o código novo e rode o bootstrap de novo (é idempotente):
```bash
rsync -a --exclude .venv --exclude .dev ./ daniel@192.168.1.10:~/charles-v1/
ssh daniel@192.168.1.10 'cd ~/charles-v1 && sudo ./scripts/bootstrap.sh backend'
```
Arquivos de configuração que você editou nunca são sobrescritos: a versão nova vira `*.new`.

**Imagens do storage** (Gitea/Prometheus/Caddy): mude a versão em `deploy/storage/compose.yaml`
depois de ler as notas da versão, envie e rode o bootstrap do storage.

## Senhas, PIN, 2FA e tokens

```bash
$ADMIN user-password daniel        # troca a senha (encerra todas as sessões)
$ADMIN pin-set daniel              # troca o PIN
$ADMIN totp-disable daniel && $ADMIN totp-enable daniel   # celular novo
$ADMIN session-list                # quem está conectado
$ADMIN session-revoke daniel       # derruba todas as sessões
$ADMIN token-list
```
**Perdeu o celular do 2FA?** No backend (por SSH): `$ADMIN totp-disable daniel`, entre no painel
só com a senha e ative de novo.

**Errou o PIN 5 vezes?** A sessão do painel é encerrada; entre de novo com senha (+ 2FA).

Trocar os outros segredos: veja a tabela em [SECURITY.md](SECURITY.md#4-inventário-de-segredos).

## Desbloquear um IP banido pelo fail2ban
```bash
sudo fail2ban-client set sshd unbanip 192.168.1.50
```

## Backup

- Roda todo dia às 03:30 no storage. O painel mostra **em dia / atrasado / falhou**.
- Rodar agora: `sudo systemctl start charles-backup && journalctl -u charles-backup -n 30`
- Listar cópias:
  ```bash
  sudo RESTIC_REPOSITORY=/srv/backup/restic RESTIC_PASSWORD_FILE=/etc/charles/credentials/restic-password restic snapshots
  ```

### Restaurar
Sempre restaure primeiro para uma pasta separada e confira antes de substituir algo.

```bash
export RESTIC_REPOSITORY=/srv/backup/restic RESTIC_PASSWORD_FILE=/etc/charles/credentials/restic-password
sudo -E restic restore latest --target /tmp/restauracao
ls /tmp/restauracao/srv/backup/staging     # gitea/gitea-dump.tar.gz e charles-core/charles-*.db
```
- **Banco do Core** (no backend): `sudo systemctl stop charles-core`, copie o `.db` escolhido para
  `/var/lib/charles/charles.db` (dono `charles-core`, permissão `600`), `sudo systemctl start charles-core`.
- **Gitea**: o `gitea-dump.tar.gz` contém banco, repositórios e configuração; siga a
  documentação oficial "Backup and Restore" do Gitea para a versão em uso.

⚠️ Os três SSDs estão no mesmo mini PC: o backup protege de disco que morre e de erro humano, não
de roubo, incêndio ou raio. Considere uma cópia externa periódica (veja SECURITY.md, riscos).

## Resolver problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Painel: "Subtensão agora" | fonte fraca ou cabo USB ruim | troque pela fonte oficial 5,1 V/2,5 A; cabo curto e grosso |
| Painel: temperatura alta | Pi sem ventilação | dissipador/ventoinha; não deixe em caixa fechada |
| Terminal: "Terminal sem resposta" | ttyd ou sessão do Claude parados | `sudo systemctl restart charles-claude charles-ttyd` |
| Terminal: "Terminal bloqueado" | sessão expirou / tela bloqueada | entre de novo ou desbloqueie com o PIN |
| Código do 2FA sempre "inválido" | relógio do Pi ou do celular errado | `timedatectl` (deve dizer *synchronized: yes*); o painel alerta "relógio sem sincronizar" |
| Nó "fora do ar" | desligado, sem rede, ou node_exporter parado | `ping`, `systemctl status prometheus-node-exporter`, `sudo ufw status` |
| "Agente do nó X inacessível" | agente parado ou chave diferente | `systemctl status charles-agent`; compare `agent-key` do nó com `agent-key-X` no backend |
| "Fonte indisponível: prometheus" | storage desligado, senha ou certificado errados | `$ADMIN check` mostra o motivo exato |
| Display com tela preta | X ou Chromium caíram | ele reabre sozinho; se não: `sudo systemctl restart getty@tty1` |
| Display mostra erro de certificado | certificado do backend não instalado/mudou | rode o bootstrap do display com `--backend-ca` |
| Esqueci a senha do painel | — | `$ADMIN user-password daniel` (pelo SSH) |
| Pi lento, memória alta | Claude Code usando muita RAM | `sudo systemctl restart charles-claude` (a conversa continua com `--continue`) |
| Disco do SD enchendo | logs / pacotes antigos | `sudo journalctl --vacuum-size=50M`, `sudo apt autoremove --purge` |

## Onde fica cada coisa

| Caminho | O quê |
|---|---|
| `/etc/charles/` | configuração (`core.toml`, `agent.env`, `caddy.env`) |
| `/etc/charles/credentials/` | segredos (nunca copie para fora sem criptografia) |
| `/etc/charles/pki/` | certificados raiz para distribuir |
| `/opt/charles/` | código instalado (Core, MCP, HUD, agente, scripts) |
| `/var/lib/charles/` | banco do Core e bases de geolocalização |
| `/var/backups/charles/` | cópias diárias do banco (o storage puxa daqui) |
| `/opt/charles/storage/` | (storage) compose, Caddyfile, Prometheus, segredos do Gitea |
| `/srv/data/gitea/` | (storage) dados do Gitea |
| `/srv/backup/restic/` | (storage) repositório de backup criptografado |
