# Operação do Charles V2 (guia do dia a dia)

Atalho usado abaixo: `ADMIN="sudo -u charles-core charles-admin --config /etc/charles/core.toml"`
(cole essa linha no terminal do backend uma vez por sessão).

> **"Backend" e "storage" neste guia** são as funções de quem roda o Core e de quem guarda métricas e
> backup. Na topologia de hoje, as duas são a **máquina principal (o T110 II, `192.168.1.10`)**: onde
> o texto diz "no backend" ou "no storage", é nela, e o bootstrap é `bootstrap.sh principal` (não
> `backend` nem `storage`). A **sentinela** (outro Pi) só vigia o T110. Detalhes: [PRINCIPAL.md](PRINCIPAL.md).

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
- "O terminal travou, reinicie" (o Claude pode reiniciar terminal, sonda e Core — nunca a própria
  sessão; tudo fica na auditoria e, com Telegram, chega aviso no celular)

Projetos (Workspace) — funciona para qualquer assunto:
- "Charles, quero desenvolver um computador ternário" → o Claude confere se o projeto existe,
  propõe criar com objetivos e contexto, e registra as primeiras tarefas e etapas.
- "Vamos continuar o projeto MicroAI" → ele lê o resumo do projeto (`charles_project_resume`):
  contexto, o que está em andamento, problemas abertos, decisões e próximas etapas — só daquele
  projeto.
- "Registre a decisão de usar SQLite e o porquê" · "Anote como problema: o ESP32 reinicia sozinho" ·
  "Hipótese: base 3 economiza transistores; crie um experimento ligado a ela" ·
  "Quebre a tarefa 12 em subtarefas".
- O Claude **não apaga** nada do Workspace (nem tarefas, nem registros, nem projetos) e pergunta
  antes de arquivar. Apagar um registro é só pelo painel.

## Usar o painel

- **Histórico de um nó:** clique no nome do nó (ex.: "Pi Display ›"). Gráficos de CPU, RAM,
  temperatura e rede em 6 h, 24 h ou 7 dias; passe o mouse (ou use as setas) para ver os valores;
  "Ver tabela" mostra médias por hora/dia.
- **Internet:** "Roteador · Lá fora · DNS" — um ponto por teste (cheio = ok, anel vermelho = falhou).
  "Detalhes" mostra as quedas numa linha do tempo e a latência. Como ler:
  roteador falhando → problema **em casa** (roteador, cabo, energia); só "lá fora" falhando →
  **operadora** (reinicie o modem/ONT e, se continuar, ligue para ela); só DNS falhando → troque o
  DNS do roteador para `1.1.1.1` e `8.8.8.8`.
- **Reiniciar um serviço do Charles:** clique no nome da máquina principal ("T110 (principal) ›"; no backend antigo, "Pi Backend ›") → lista no fim da janela →
  **Reiniciar** e depois **Confirmar?**. Só 4 serviços (Claude, terminal, sonda, Core).
  - "Reiniciando: X (pedido aceito)" = o systemd aceitou; o mesmo serviço só pode ser reiniciado
    de novo depois de 1 minuto.
  - Reiniciar o **Core** é "agendado": ele responde primeiro e reinicia logo depois (o painel some
    por alguns segundos e volta sozinho).
  - Se o sistema **recusar** (polkit) ou o systemd não responder, aparece o motivo; nada fica
    registrado como "reiniciado" e dá para tentar de novo depois de ~10 s.
  - Na auditoria (`$ADMIN audit`): `service_restart` (aceito), `service_restart_scheduled` (Core,
    agendado) e `service_restart_failed` (recusado/sem resposta, com o motivo).
- **Tarefas:** projeto e prazo são opcionais; os chips filtram por projeto; ✎ edita. "Vence hoje"
  fica âmbar e "Atrasada", vermelha.
- **Projetos (Workspace):** botão **Projetos** no topo. À esquerda, os projetos (ativos primeiro;
  "Mostrar arquivados" traz os arquivados); à direita, o projeto escolhido:
  - **Sobre o projeto:** descrição, objetivos, contexto (o que o Charles precisa saber antes de
    trabalhar ali) e link do repositório. A situação (ativo, pausado, concluído, arquivado) fica no
    seletor ao lado do nome. **Arquivado** congela o projeto: nada novo entra até reativar.
  - **Tarefas:** as do projeto, com **subtarefas** (escolha "subtarefa de: …" ao adicionar). Marcar
    a caixa conclui. Subtarefas não contam no limite de "Fazendo"; no kanban aparecem como "☑ 1/3".
  - **Cronograma:** etapas com data + prazos das tarefas, em ordem; datas passadas e não
    concluídas ficam em destaque.
  - **Registros:** anotação, decisão, pesquisa, referência (link https ou caminho de arquivo),
    hipótese, experimento, resultado, problema, etapa e ideia. Cada tipo tem situações com nome
    próprio (problema: aberto/investigando/resolvido; hipótese: a testar/confirmada/refutada…).
    ✕ apaga (pede confirmação).
  - **Atividade recente:** quem fez o quê (você ou `token:claude-mcp`).
  - Um rótulo de projeto digitado numa tarefa (no kanban) cria o projeto, se ele não existir.
- **Bloquear (modo vitrine):** a tela continua mostrando status, nós, alertas, internet e
  armazenamento; terminal, tarefas, rede e projetos somem até o PIN.

## Avisos no celular (Telegram)

Configuração inicial: DEPLOY.md, seção 10. No dia a dia:

| Você recebe | Quando |
|---|---|
| 🔴 Crítico / 🟠 Atenção | um alerta começou (uma mensagem por ciclo, mesmo que sejam vários) |
| ✅ Resolvido … (durou X) | o alerta sumiu e ficou 2 min sem voltar |
| 🔑 / ⚠️ Segurança | login novo pelo navegador, 3+ falhas de acesso em 15 min, token/2FA/senha alterados, serviço reiniciado |
| ☀️ Bom dia | resumo às 8 h: status, internet de ontem, backup, tarefas vencendo — **se não chegar, a máquina do Core caiu** (com a sentinela ligada, você já terá sido avisado) |

- De madrugada (`quiet_hours`, padrão 23:00–07:00) só o crítico toca; os avisos de "Atenção" que
  continuarem ativos chegam ao fim do silêncio.
- Sem internet, os avisos ficam na fila e chegam quando ela volta, com "(aconteceu às HH:MM…)".
- Ajustes em `/etc/charles/core.toml`, bloco `[telegram]` (horários, `min_severity = "critical"`
  para receber menos, `enabled = false` para pausar); depois `sudo systemctl restart charles-core`.
- Teste a qualquer hora: `$ADMIN telegram-test`.

## Ver se está tudo bem

```bash
$ADMIN check                                   # diagnóstico completo
systemctl status charles-core charles-claude charles-ttyd caddy charles-sonda
journalctl -u charles-core -n 50 --no-pager    # logs do Core (JSON, um evento por linha)
$ADMIN audit --limit 30                        # logins, bloqueios, tokens
sudo fail2ban-client status sshd               # IPs bloqueados
```
Pelo painel (V3), com a sessão desbloqueada: `/api/v1/auditoria?evento=agente&texto=web` filtra por
prefixo de evento e texto (também `desde`/`ate` com fuso e `antes_de=<id>` para a próxima página). A
auditoria guarda as **5000** linhas mais recentes; a caixa-preta dos agentes tem retenção própria.

Na sentinela: `sudo systemctl status charles-sentinela` e `sudo journalctl -u charles-sentinela -n 20`
(ela só escreve quando algo muda: queda, lembrete e volta).
No storage (na topologia nova, a própria máquina principal): `cd /opt/charles/storage && sudo docker compose ps`, `sudo docker compose logs --tail 50 prometheus`
e `sudo docker stats --no-stream` (uso de memória de cada container contra o teto).

## Atualizar

**Sistema:** as atualizações de segurança já são automáticas. Quando o painel mostrar
"reinício pendente", escolha um horário e rode `sudo reboot`.

**Charles:** do seu PC, envie o código novo e rode o bootstrap de novo (é idempotente):
```bash
rsync -a --exclude .venv --exclude .dev ./ daniel@192.168.1.10:~/charles-v1/
ssh daniel@192.168.1.10 'cd ~/charles-v1 && sudo ./scripts/bootstrap.sh principal'     # (topologia antiga: backend)
```
(A sentinela e o Display se atualizam do mesmo jeito, com o papel `sentinela` ou `display` no Pi.)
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

**Ordem de atualização (importante a partir desta versão):** as sondas agora **assinam as
respostas** e o Core passa a **exigir** essa assinatura. Sonda nova + Core antigo funciona (o Core
antigo ignora a assinatura); sonda antiga + Core novo **não** (o nó aparece "inacessível: resposta
sem assinatura (sonda desatualizada?)"). Por isso:
1. atualize primeiro os nós que só têm sonda: **display** (e o **storage**, se existir);
2. por último o **backend** (o bootstrap dele atualiza a sonda do backend e o Core juntos).
O banco é migrado sozinho quando o Core sobe (migração `004_totp_challenges.sql`: só **cria** uma
tabela; nenhum dado existente é alterado). Mesmo assim, faça uma cópia antes:
`sudo -u charles-core charles-admin --config /etc/charles/core.toml backup-db /var/backups/charles --keep 7 --group-readable`.

**Versão com Projetos (Workspace):** o banco é migrado sozinho (`006_workspace.sql`: só
**acrescenta** tabelas e colunas). Cada rótulo de projeto que já existia nas tarefas vira um projeto
(rótulos que só diferem em maiúsculas, como "ADS" e "ads", viram um só). Faça a cópia do banco antes,
como acima. O bootstrap do backend **reemite o token do MCP** se faltarem os escopos novos
(`projects:read`, `projects:write`); até lá, as ferramentas de projeto respondem "403". Para
conferir: `$ADMIN token-has claude-mcp --scopes projects:read,projects:write && echo ok`.

**Versão com as ferramentas dos agentes no MCP:** nenhuma migração. O bootstrap do backend
reemite o token do MCP para acrescentar `agentes:read`; até lá, `charles_agentes`,
`charles_decisoes` e `charles_agentes_atividade` respondem "403". Para conferir:
`$ADMIN token-has claude-mcp --scopes agentes:read && echo ok`.

**Token do MCP:** o bootstrap do backend recria o token sozinho quando faltam escopos
(`MCP_SCOPES` em `scripts/roles/backend.sh`). Para forçar: `$ADMIN token-revoke claude-mcp`,
`sudo rm /home/charles/.config/charles/mcp.token` e rode o bootstrap do backend.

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

Roda todo dia às 03:30 no storage (o backend copia o banco às 03:00; na **máquina principal** os dois
são a mesma máquina e o banco é lido do próprio disco, sem rsync nem SSH). Cada execução termina em
**um de três resultados**, e o painel mostra qual:

| Resultado | O que significa | Painel | Alerta |
|---|---|---|---|
| **COMPLETO** | banco do Core (cópia de até 26 h, íntegra) + configurações entraram; restic verificado | "Backup em dia" | — |
| **PARCIAL** | o snapshot foi gravado, mas faltou algo obrigatório (quase sempre o banco do Core) | "Backup parcial" | `BackupPartial` (atenção) |
| **FALHOU** | o restic não gravou ou não verificou: nada novo foi guardado | "Último backup falhou" | `BackupFailed` (crítico) |

Regras que impedem um "sucesso" falso:
- o banco do Core é **obrigatório**: sem `BACKEND_HOST`, sem a chave SSH, com rsync falhando, sem
  cópia no backend, com cópia de mais de 26 h ou com banco corrompido (`PRAGMA integrity_check`),
  o resultado é PARCIAL — nunca COMPLETO;
- num PARCIAL, a cópia **antiga** do banco que ficou no staging **não entra** no snapshot (não pode se
  passar por atual) e a **retenção não roda**: os snapshots completos antigos ficam todos guardados;
- nenhuma execução que falhe apaga snapshot algum;
- "último sucesso" no painel é o último backup **COMPLETO** (parcial não atualiza).

Comandos:
- Rodar agora: `sudo systemctl start charles-backup; journalctl -u charles-backup -n 30`
  (a última linha diz `BACKUP COMPLETO`, `BACKUP PARCIAL ... faltou: <motivo>` ou `BACKUP FALHOU: <motivo>`)
- Listar cópias (a etiqueta `complete` ou `partial` diz qual é qual):
  ```bash
  sudo RESTIC_REPOSITORY=/srv/backup/restic RESTIC_PASSWORD_FILE=/etc/charles/credentials/restic-password restic snapshots
  ```
- Ver as métricas que o painel lê: `cat /var/lib/prometheus/node-exporter/charles_backup.prom`

### Restaurar o banco do Core (passo a passo)
Este é o procedimento que o teste automático `scripts/tests/test_backup.py` executa com restic e
sqlite3 reais (restaura, confere a integridade e abre o banco com o Core). **Não foi feito num Pi
de verdade.** Sempre restaure primeiro numa pasta separada.

1. **No storage**, restaure o snapshot completo mais recente numa pasta temporária:
   ```bash
   sudo -i
   export RESTIC_REPOSITORY=/srv/backup/restic RESTIC_PASSWORD_FILE=/etc/charles/credentials/restic-password
   restic snapshots --tag charles,complete                 # escolha o ID (ou use "latest")
   restic restore latest --tag charles,complete --target /tmp/restauracao
   ls -l /tmp/restauracao/srv/backup/staging/charles-core/   # charles-AAAAMMDDTHHMMSSZ.db
   sqlite3 -readonly /tmp/restauracao/srv/backup/staging/charles-core/charles-*.db 'PRAGMA integrity_check;'   # deve dizer: ok
   ```
2. **No seu PC**, leve o arquivo escolhido para o backend (os nós não têm a chave um do outro):
   ```bash
   scp -3 daniel@192.168.1.12:/tmp/restauracao/srv/backup/staging/charles-core/charles-NOME.db daniel@192.168.1.10:~/restaurar.db
   ```
   (se o `scp` reclamar de permissão, no storage rode antes `sudo chmod 644 /tmp/restauracao/.../charles-NOME.db`)
3. **No backend**, pare o Core, guarde o banco atual e troque:
   ```bash
   sudo systemctl stop charles-core
   sudo mkdir -p /var/backups/charles/antes-da-restauracao
   sudo cp -a /var/lib/charles/charles.db* /var/backups/charles/antes-da-restauracao/   # inclui -wal e -shm
   # IMPORTANTE: apague o diário WAL antigo; senão o SQLite pode aplicá-lo POR CIMA do banco restaurado.
   sudo rm -f /var/lib/charles/charles.db-wal /var/lib/charles/charles.db-shm
   sudo install -m 600 -o charles-core -g charles-core ~/restaurar.db /var/lib/charles/charles.db
   sudo -u charles-core sqlite3 -readonly /var/lib/charles/charles.db 'PRAGMA integrity_check;'      # ok
   sudo systemctl start charles-core
   sudo -u charles-core charles-admin --config /etc/charles/core.toml check
   ```
4. Entre no painel. Sessões abertas depois da data do backup deixam de existir (faça login de novo).
   Se algo der errado, o banco anterior está em `/var/backups/charles/antes-da-restauracao/`.
5. No storage, apague a pasta temporária: `sudo rm -rf /tmp/restauracao`.

As configurações (`/etc/charles` do storage e `/opt/charles/storage`) também estão no snapshot,
em `/tmp/restauracao/etc/charles` e `/tmp/restauracao/opt/charles/storage`.

⚠️ Os discos de dados e de backup estão na mesma máquina (o T110, ou o nó de storage): o backup protege de disco que morre
e de erro humano, não de roubo, incêndio ou raio. Considere uma cópia externa periódica (veja SECURITY.md, riscos).

⚠️ **Sem nó de storage (só os 2 Pis)** não existe backup fora do backend: só as 7 cópias diárias do
banco em `/var/backups/charles` no próprio cartão SD. Se o cartão morrer, elas morrem junto. Até ter
o storage, copie de vez em quando para o seu PC:
`scp daniel@192.168.1.10:/var/backups/charles/charles-*.db .` (precisa estar no grupo `charles-backup`:
`sudo usermod -aG charles-backup daniel`, sair e entrar de novo).

## Caixa-preta dos agentes (Charles 3.0)

Tudo que aparece na atividade dos agentes (o que cada um fez, mensagens, PARAR, pânico, troca de
modo) também vai para a **caixa-preta**: uma tabela no banco do Core, encadeada por hash, com os
segredos já escondidos. Diferente da atividade (só na memória), ela sobrevive a reinício.

- **Ler**: `GET /api/v1/caixa-preta?limite=100&agente=<nome>` (mais recentes primeiro;
  `antes_de=<id>` pagina).
- **Conferir**: `GET /api/v1/caixa-preta/verificar` → `{"ok": true, "conferidos": N}`. Se uma linha
  foi alterada ou apagada do meio, vem `ok: false` e `quebra_em` com o id onde a cadeia não fecha.
  Limite: isso pega adulteração por engano; quem tem o arquivo do banco pode recalcular tudo.
- **Exportar**: `GET /api/v1/caixa-preta/exportar` baixa um `.jsonl` (uma linha JSON por registro,
  com `hash_anterior` e `hash`). Ex.: `jq -r '.texto' charles-caixa-preta.jsonl | less`.
- **Retenção**: guarda o menor entre `caixa_preta_dias` (padrão 30) e `caixa_preta_linhas`
  (padrão 50 000) da seção `[agentes]` do `core.toml`. A limpeza roda na partida do Core e a cada
  500 registros (nada de laço de fundo). A poda tira só os mais antigos, então a cadeia continua
  conferindo.

## Resolver problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Painel: "Subtensão agora" | fonte fraca ou cabo USB ruim | troque pela fonte oficial 5,1 V/2,5 A; cabo curto e grosso |
| Painel: temperatura alta | Pi sem ventilação | dissipador/ventoinha; não deixe em caixa fechada |
| Terminal: "Terminal sem resposta" | ttyd ou sessão do Claude parados | `sudo systemctl restart charles-claude charles-ttyd` |
| Terminal: "Terminal bloqueado" | sessão expirou / tela bloqueada | entre de novo ou desbloqueie com o PIN |
| Código do 2FA sempre "inválido" | relógio do Pi ou do celular errado | `timedatectl` (deve dizer *synchronized: yes*); o painel alerta "relógio sem sincronizar" |
| Nó "fora do ar" | desligado, sem rede, ou node_exporter parado | `ping`, `systemctl status prometheus-node-exporter`, `sudo ufw status` |
| "Sonda do nó X inacessível" | sonda parada ou chave diferente | `systemctl status charles-sonda`; compare `sonda-key` do nó com `sonda-key-X` no backend |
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
| Internet: "Rede de casa fora" | roteador desligado/travado, cabo do servidor (T110 ou nó de storage) solto | veja as luzes do roteador e o cabo; se a internet funciona no celular, o IP do roteador no `cluster.env` pode estar errado |
| Internet: "Sem internet" | operadora | reinicie o modem/ONT; anote os horários (linha do tempo) para reclamar |
| "Reiniciado há pouco. Aguarde um minuto." | intervalo mínimo entre reinícios | espere 1 min |
| Avisos do Telegram pararam | máquina do Core fora, sem internet, ou token revogado (e a sentinela? veja `journalctl -u charles-sentinela`) | `journalctl -u charles-core \| grep aviso`; `$ADMIN telegram-test` mostra o erro exato |

## Onde fica cada coisa

| Caminho | O quê |
|---|---|
| `/etc/charles/` | configuração (`core.toml`, `sonda.env`, `caddy.env`) |
| `/etc/charles/credentials/` | segredos (nunca copie para fora sem criptografia) |
| `/etc/charles/pki/` | certificados raiz para distribuir |
| `/opt/charles/` | código instalado (Core, MCP, painel, sonda, scripts) |
| `/var/lib/charles/` | banco do Core e bases de geolocalização |
| `/var/backups/charles/` | cópias diárias do banco (o storage puxa daqui; na máquina principal o backup lê daqui, no mesmo disco) |
| `/home/agentes/` | (principal) worktrees dos agentes (`wt/`), hook (`.config/charles/`), code-server |
| `/opt/charles/storage/` | (storage) compose, Caddyfile, Prometheus (+ regras), blackbox, senha do Prometheus |
| `/etc/polkit-1/rules.d/50-charles.rules` | (backend) o que o Core pode reiniciar |
| `/srv/data/prometheus/` | (storage) dados do Prometheus (no disco de dados, não no cartão SD) |
| `/srv/backup/restic/` | (storage) repositório de backup criptografado |
