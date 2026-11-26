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
- "A internet caiu hoje?" · "Como esteve a temperatura do Pi Display nas últimas 24 h?"
- "Crie uma tarefa urgente do projeto Homelab para sexta: trocar a fonte do Pi Display" ·
  "O que vence esta semana no projeto ADS?" · "Conclua a tarefa 7" · "O backup está em dia?"
- "O terminal travou, reinicie" (o Claude pode reiniciar terminal, agente e Core — nunca a própria
  sessão; tudo fica na auditoria e, com Telegram, chega aviso no celular)

## Usar o painel

- **Histórico de um nó:** clique no nome do nó (ex.: "Pi Display ›"). Gráficos de CPU, RAM,
  temperatura e rede em 6 h, 24 h ou 7 dias; passe o mouse (ou use as setas) para ver os valores;
  "Ver tabela" mostra médias por hora/dia.
- **Internet:** "Roteador · Lá fora · DNS" — um ponto por teste (cheio = ok, anel vermelho = falhou).
  "Detalhes" mostra as quedas numa linha do tempo e a latência. Como ler:
  roteador falhando → problema **em casa** (roteador, cabo, energia); só "lá fora" falhando →
  **operadora** (reinicie o modem/ONT e, se continuar, ligue para ela); só DNS falhando → troque o
  DNS do roteador para `1.1.1.1` e `8.8.8.8`.
- **Reiniciar um serviço do Charles:** clique em "Pi Backend ›" → lista no fim da janela →
  **Reiniciar** e depois **Confirmar?**. Só 4 serviços (Claude, terminal, agente, Core), no máximo
  1 vez por minuto cada. Reiniciar o Core derruba o painel por alguns segundos (ele volta sozinho).
- **Tarefas:** projeto e prazo são opcionais; os chips filtram por projeto; ✎ edita. "Vence hoje"
  fica âmbar e "Atrasada", vermelha.
- **Bloquear (modo vitrine):** a tela continua mostrando status, nós, alertas, internet e
  armazenamento; terminal, tarefas e rede somem até o PIN.

## Avisos no celular (Telegram)

Configuração inicial: DEPLOY.md, seção 10. No dia a dia:

| Você recebe | Quando |
|---|---|
| 🔴 Crítico / 🟠 Atenção | um alerta começou (uma mensagem por ciclo, mesmo que sejam vários) |
| ✅ Resolvido … (durou X) | o alerta sumiu e ficou 2 min sem voltar |
| 🔑 / ⚠️ Segurança | login novo pelo navegador, 3+ falhas de acesso em 15 min, token/2FA/senha alterados, serviço reiniciado |
| ☀️ Bom dia | resumo às 8 h: status, internet de ontem, backup, tarefas vencendo — **se não chegar, o backend caiu** |

- De madrugada (`quiet_hours`, padrão 23:00–07:00) só o crítico toca; os avisos de "Atenção" que
  continuarem ativos chegam ao fim do silêncio.
- Sem internet, os avisos ficam na fila e chegam quando ela volta, com "(aconteceu às HH:MM…)".
- Ajustes em `/etc/charles/core.toml`, bloco `[telegram]` (horários, `min_severity = "critical"`
  para receber menos, `enabled = false` para pausar); depois `sudo systemctl restart charles-core`.
- Teste a qualquer hora: `$ADMIN telegram-test`.

## Ver se está tudo bem

```bash
$ADMIN check                                   # diagnóstico completo
systemctl status charles-core charles-claude charles-ttyd caddy charles-agent
journalctl -u charles-core -n 50 --no-pager    # logs do Core (JSON, um evento por linha)
$ADMIN audit --limit 30                        # logins, bloqueios, tokens
sudo fail2ban-client status sshd               # IPs bloqueados
```
No storage: `cd /opt/charles/storage && sudo docker compose ps`, `sudo docker compose logs --tail 50 prometheus`
e `sudo docker stats --no-stream` (uso de memória de cada container contra o teto).

## Atualizar

**Sistema:** as atualizações de segurança já são automáticas. Quando o painel mostrar
"reinício pendente", escolha um horário e rode `sudo reboot`.

**Charles:** do seu PC, envie o código novo e rode o bootstrap de novo (é idempotente):
```bash
rsync -a --exclude .venv --exclude .dev ./ daniel@192.168.1.10:~/charles-v1/
ssh daniel@192.168.1.10 'cd ~/charles-v1 && sudo ./scripts/bootstrap.sh backend'
```
Arquivos de configuração que você editou nunca são sobrescritos: a versão nova vira `*.new`.

**Imagens do storage** (Prometheus/Caddy/blackbox): mude a versão em
`deploy/storage/compose.yaml` depois de ler as notas da versão, rode `make deploy-check` no seu PC
(valida com os binários oficiais), envie e rode o bootstrap do storage.

**Vindo de uma versão com Gitea?** O Gitea saiu do projeto (o git fica no GitHub). Antes de
atualizar o backend, **remova a seção `[gitea]` do `/etc/charles/core.toml`** (o bloco inteiro,
com `url`, `token_secret` etc.): a configuração recusa chaves desconhecidas (`extra="forbid"`) e o
Core **não sobe** enquanto ela existir — o erro no `journalctl -u charles-core` cita `gitea`. Apague
também a linha `CHARLES_GIT_DOMAIN` do `deploy/cluster.env` (o bootstrap avisa se ela ainda estiver
lá) e o segredo antigo: `sudo rm /etc/charles/credentials/gitea-token`. No storage, o próprio
bootstrap remove o container antigo (`up --remove-orphans`); os dados em `/srv/data/gitea` podem
ser apagados quando você tiver certeza de que tem tudo no GitHub. Os dados do Prometheus passam para `/srv/data/prometheus`
(o histórico antigo, em `/var/lib/charles-storage/prometheus`, não é migrado).

**Token do MCP:** se uma versão nova der ferramentas novas ao Claude que precisem de outro escopo,
recrie o token: `$ADMIN token-revoke claude-mcp`, `sudo rm /home/charles/.config/charles/mcp.token`
e rode o bootstrap do backend (ele cria um novo com os escopos atuais).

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
ls /tmp/restauracao/srv/backup/staging     # charles-core/charles-*.db
```
- **Banco do Core** (no backend): `sudo systemctl stop charles-core`, copie o `.db` escolhido para
  `/var/lib/charles/charles.db` (dono `charles-core`, permissão `600`), `sudo systemctl start charles-core`.
- **Configurações**: `/etc/charles` e `/opt/charles/storage` também estão no backup.

⚠️ Os discos de dados e de backup estão no mesmo nó de storage: o backup protege de disco que morre
e de erro humano, não de roubo, incêndio ou raio. Considere uma cópia externa periódica (veja SECURITY.md, riscos).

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
| Claude fecha com "JavaScript heap out of memory" | teto do heap (`NODE_OPTIONS`) baixo demais | suba o `--max-old-space-size` em `/opt/charles/bin/charles-session` (ex.: 448) e reinicie `charles-claude` |
| Painel do Display recarregou sozinho de madrugada | normal: o Chromium é renovado todo dia ~04:20 | nada; para mudar o horário: `sudo systemctl edit charles-kiosk-restart.timer` |
| Container do storage reiniciando (`docker compose ps` mostra "Restarting") | passou do teto de memória | `sudo docker stats --no-stream`; aumente o `CHARLES_MEM_*` no `cluster.env` e rode o bootstrap do storage |
| Backup "falhou" e o log fala em memória | `MemoryMax=300M` do backup baixo para o tamanho do repositório | aumente em `/etc/systemd/system/charles-backup.service` e `sudo systemctl daemon-reload` |
| Disco do SD enchendo | logs / pacotes antigos | `sudo journalctl --vacuum-size=50M`, `sudo apt autoremove --purge` |
| Internet: "Rede de casa fora" | roteador desligado/travado, cabo do nó de storage solto | veja as luzes do roteador e o cabo; se a internet funciona no celular, o IP do roteador no `cluster.env` pode estar errado |
| Internet: "Sem internet" | operadora | reinicie o modem/ONT; anote os horários (linha do tempo) para reclamar |
| "Reiniciado há pouco. Aguarde um minuto." | intervalo mínimo entre reinícios | espere 1 min |
| Avisos do Telegram pararam | backend fora, sem internet, ou token revogado | `journalctl -u charles-core \| grep aviso`; `$ADMIN telegram-test` mostra o erro exato |

## Onde fica cada coisa

| Caminho | O quê |
|---|---|
| `/etc/charles/` | configuração (`core.toml`, `agent.env`, `caddy.env`) |
| `/etc/charles/credentials/` | segredos (nunca copie para fora sem criptografia) |
| `/etc/charles/pki/` | certificados raiz para distribuir |
| `/opt/charles/` | código instalado (Core, MCP, HUD, agente, scripts) |
| `/var/lib/charles/` | banco do Core e bases de geolocalização |
| `/var/backups/charles/` | cópias diárias do banco (o storage puxa daqui) |
| `/opt/charles/storage/` | (storage) compose, Caddyfile, Prometheus (+ regras), blackbox, senha do Prometheus |
| `/etc/polkit-1/rules.d/50-charles.rules` | (backend) o que o Core pode reiniciar |
| `/srv/data/prometheus/` | (storage) dados do Prometheus (no disco de dados, não no cartão SD) |
| `/srv/backup/restic/` | (storage) repositório de backup criptografado |
