# Charles V2

Assistente e central de comando do homelab e **ambiente central de trabalho** do Daniel. A
**bancada** (novo na V2) é onde você trabalha junto com vários **agentes** (sessões do Claude Code,
cada uma no seu worktree): a IA faz o trabalho, você acompanha, decide e também programa na mão. O
**Workspace** guarda seus **projetos** (contexto, decisões, pesquisas, tarefas). E, como sempre, a
saúde dos servidores, para onde eles se conectam, suas tarefas e o backup, com uma sessão do
**Claude Code** sempre aberta para conversar e agir.

O plano por etapas, com o que já está pronto separado do que é futuro, está em
**[docs/ROADMAP.md](docs/ROADMAP.md)**.

![Bancada do Charles V2 em modo demonstração (dados sintéticos)](docs/img/bancada.png)

O que mudou desde a V1: [CHANGELOG.md](CHANGELOG.md).

## O que ele faz

- **Claude sempre disponível**: sessão persistente (tmux) no Pi Backend, acessível pelo painel ou por
  SSH, que reabre sozinha e continua a última conversa.
- **O Claude age, não só conversa**: ferramentas MCP para consultar status, histórico, internet,
  alertas, rede e backup, gerenciar suas tarefas e seus projetos e reiniciar serviços do Charles —
  com permissões mínimas.
- **Bancada com agentes** (nova na V2): veja o que cada agente está fazendo e o que espera por você
  (detalhes logo abaixo).
- **Monitoramento dos 3 nós**: CPU, RAM, temperatura, disco, rede, subtensão do Raspberry Pi,
  atualizações pendentes, reinício pendente; 19 regras de alerta. Clique num nó para ver o
  **histórico** de 6 h, 24 h ou 7 dias (gráficos + tabela).
- **Monitor de internet com diagnóstico**: testa a cada 30 s o roteador, a internet (ping e HTTPS)
  e o DNS, e diz **onde** está o problema — rede de casa, operadora ou só DNS —, com as quedas do
  dia/semana numa linha do tempo.
- **Avisos no celular (Telegram)**: alerta que começa e que resolve, silêncio de madrugada (só o
  crítico toca), eventos de segurança e um resumo toda manhã. Sem internet, os avisos esperam na
  fila e chegam depois, com o horário.
- **Reator de status** (HUD clássico): verde/âmbar/vermelho com os motivos em português.
- **Globo de conexões**: para onde cada nó está falando (geolocalização offline) e quem foi
  bloqueado pelo fail2ban.
- **Projetos (Workspace)**: qualquer assunto, sem estrutura fixa. Cada projeto tem descrição,
  objetivos, contexto, tarefas e **subtarefas**, cronograma, indicadores de progresso, histórico de
  atividade e **registros** tipados (documentação, decisões, pesquisas, referências, hipóteses,
  experimentos, resultados, problemas, etapas, ideias). O Claude lê um **resumo** curto do projeto
  antes de trabalhar ("continuar de onde parei") e registra o que importa — sem misturar projetos e
  sem poder apagar nada.
- **Kanban com projetos e prazos**: filtro por projeto, "vence hoje"/"atrasada", e no máximo 3
  tarefas em "Fazendo" (limite de foco; subtarefas não contam).
- **Reiniciar serviços pelo painel**: lista fechada de 4 serviços do Charles, com confirmação,
  intervalo mínimo e auditoria; o Core continua sem root (regra do polkit).
- **Modo vitrine**: bloqueada, a tela continua mostrando status, internet e armazenamento; terminal,
  tarefas, projetos, rede e os detalhes dos agentes pedem o PIN (a bancada mostra só quantos esperam
  você).
- **Backup diário criptografado (restic)** no nó de storage, em disco separado dos dados; drive
  pessoal previsto para depois. O git fica no GitHub.
- **Segurança em camadas**: HTTPS, 2FA, PIN na tela, firewall, fail2ban, sandbox do systemd,
  containers sem root, CSP estrita… detalhes em [docs/SECURITY.md](docs/SECURITY.md).

## Bancada (nova na V2, em construção)

A **bancada** é a nova tela do Charles para trabalhar *junto* com vários **agentes** (sessões do
Claude Code, cada uma no seu worktree/branch): grafite quente, verde como cor principal, cluster 3D
dos Pis e globo de conexões. Abra em `/bancada/` (o HUD clássico continua em `/`).

- **Etapa 1 (pronta): somente leitura.** Quem está trabalhando, no quê, o plano de cada agente, a
  fila **"Esperando você"** (pedidos de permissão e perguntas, com o risco do comando) e a atividade
  ao vivo. Aprovar/negar continua no terminal do agente. Avisa no Telegram quando alguém espera você.
- **Vários monitores:** cada painel abre sozinho numa janela (`/bancada/painel.html?p=decisoes`,
  `agentes`, `atividade`, `cluster`, `globo`); todas ficam em sincronia pelo servidor (SSE).
  Bloquear numa janela põe todas em modo vitrine.
- **Próximas etapas:** 2) chat e Aprovar/Negar atrás de PIN/2FA; 3) app em tela cheia (Electron)
  com hub e satélites; 4) editor (code-server) e terminais.

O **HUD clássico** continua em `/` (terminal do Claude, tarefas, internet, armazenamento) e é o que
o Pi Display mostra em tela cheia:

![HUD clássico em modo demonstração](docs/img/hud.png)

Como ligar os agentes: [docs/AGENTES.md](docs/AGENTES.md). Mockup de referência (com as etapas
futuras): [docs/design/bancada/](docs/design/bancada/). Experimente com `make demo` e abra
http://127.0.0.1:8700/bancada/.

## Como é montado

| Nó | Hardware | Papel |
|---|---|---|
| Pi Backend | Raspberry Pi (1 GB basta) | API + painel (Charles Core), Caddy, Claude Code, MCP |
| Pi Display | Raspberry Pi (1 GB basta) + monitor | painel em tela cheia (Chromium kiosk) |
| Nó de storage | em aberto (Pi 3B, Wyse 3040 ou mini PC) + 2 discos separados (dados e backup) | Prometheus, monitor de internet (blackbox), backup |

Tudo roda com padrões seguros para 1 GB de RAM; retenção de métricas e tetos de memória são
configuráveis no `cluster.env`.

**Hardware de hoje: só os 2 Raspberry Pi 3B** (Backend e Display). O Charles funciona sem o nó de
storage — métricas, monitor de internet e backup externo aparecem como "não configurado" até ele
existir. Veja [docs/DEPLOY.md](docs/DEPLOY.md), "Hoje: só 2 Raspberry Pi 3B". No **Windows**, use o
WSL (mesma página, "Windows: use o WSL").

Arquitetura completa, diagramas e o porquê de cada decisão: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Experimente agora (sem nenhum Pi)

Modo demonstração com dados sintéticos, no seu PC (Linux, macOS ou WSL, com Python 3.11+):

```bash
./scripts/dev/run-demo.sh
```
Abra http://127.0.0.1:8700 (HUD clássico) ou http://127.0.0.1:8700/bancada/ (bancada) e entre com o
usuário que o script pedir para criar. Na demo, os agentes se mexem sozinhos.

## Instalar nos aparelhos

Guia passo a passo, com cada comando explicado: **[docs/DEPLOY.md](docs/DEPLOY.md)**.
Resumo: `sudo ./scripts/bootstrap.sh storage`, depois `backend`, depois `display`.

Dia a dia, atualizações, backup/restauração e solução de problemas: [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Estrutura

```
core/        Charles Core — API, autenticação, regras (Python/FastAPI, arquitetura em camadas)
sonda/       sonda de monitoramento de cada nó (Python, só biblioteca padrão)
mcp/         servidor MCP: as ferramentas do Claude
web/         HUD clássico e a bancada (web/bancada/) — HTML/CSS/JS puro, sem build
deploy/      configurações: systemd, Caddy, Prometheus, Compose, kiosk, hardening
scripts/     bootstrap dos nós, hook dos agentes (scripts/agentes/) e ferramentas de desenvolvimento
docs/        arquitetura, segurança, instalação, operação, agentes (AGENTES.md) e plano (ROADMAP.md)
```

## Desenvolvimento

```bash
make dev        # cria .venv com tudo
make check      # lint + tipos + testes + shellcheck (o mesmo que o CI roda)
make deploy-check  # valida prometheus/regras/blackbox/compose e o Caddyfile do backend (Docker)
make demo       # sobe o modo demo
make hud-smoke  # testa o painel no Chromium (precisa do Playwright e do demo rodando)
make bancada-smoke  # testa a bancada no Chromium (idem)
```

## Estado do projeto

Testado neste repositório: 380 testes automatizados (Python 3.11 e 3.13), incluindo testes de
concorrência (2FA, limite de tarefas, reinícios, criação simultânea de projetos, decisões resolvidas
ao mesmo tempo) e do script de backup real com restic e sqlite3, migração de bancos antigos,
isolamento entre projetos, 10 cenários de teste das regras de alerta (`promtool test rules`: internet
e backup), roteiros no Chromium para o HUD (19 passos, `make hud-smoke`) e a bancada (10 passos,
`make bancada-smoke`), validação das configurações com as ferramentas oficiais (`caddy validate`,
`promtool`, blackbox `--config.check`, `docker compose config`, `systemd-analyze`, ShellCheck) e
testes de ponta a ponta com Prometheus, blackbox e Caddy reais em Docker, sonda real e backup real.

**Ainda não validado no hardware de verdade**: a execução completa dos scripts de bootstrap nos
Pis e no nó de storage, o kiosk na tela física, o desempenho do Claude Code num Pi de 1 GB e os
limites de memória (1 GB de RAM é o ponto mais apertado do projeto — veja ARCHITECTURE.md, seção 4).

**Ainda não validado na V2**: o hook dos agentes ligado a um Claude Code de verdade (testado com
eventos simulados e um envio real ao Core) e o `Caddyfile` do backend com a rota nova do fluxo ao
vivo (validado pela CI com `caddy validate` via `make deploy-check`, mas ainda não num Pi).

## Créditos

- Contornos dos continentes: [Natural Earth](https://www.naturalearthdata.com/) (domínio público),
  via [world-atlas](https://github.com/topojson/world-atlas) (ISC).
- Geolocalização de IPs: [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).
