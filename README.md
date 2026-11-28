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

> **Charles 3.0 (em andamento, branch `danieli/charles-v3`):** cada modo vira um sistema inteiro —
> **Missão** (autônomo), **Cabine** (co-piloto), **Oficina** (manual) —, cada um com edição de 1 tela
> e de 3 telas, e a regra de que **a IA nunca decide risco** em modo nenhum. Ligue com `/?ui=v3`.
> Guia: [docs/V3.md](docs/V3.md). A V2 continua sendo o padrão até a V3 rodar no navegador.

## O que ele faz

- **Claude sempre disponível**: sessão persistente (tmux) na máquina principal (ou no Pi Backend), acessível pelo painel ou por
  SSH, que reabre sozinha e continua a última conversa.
- **O Claude age, não só conversa**: ferramentas MCP para consultar status, histórico, internet,
  alertas, rede e backup, gerenciar suas tarefas e seus projetos, reiniciar serviços do Charles e
  ver o que os agentes fazem e o que espera por você (só leitura: decidir é com você, com PIN) —
  com permissões mínimas.
- **Bancada com agentes** (nova na V2): veja o que cada agente está fazendo e o que espera por você
  (detalhes logo abaixo).
- **Monitoramento dos nós**: CPU, RAM, temperatura, disco, rede, saúde dos discos (SMART), subtensão do Raspberry Pi,
  atualizações pendentes, reinício pendente; 22 regras de alerta. Clique num nó para ver o
  **histórico** de 6 h, 24 h ou 7 dias (gráficos + tabela).
- **Monitor de internet com diagnóstico**: testa a cada 30 s o roteador, a internet (ping e HTTPS)
  e o DNS, e diz **onde** está o problema — rede de casa, operadora ou só DNS —, com as quedas do
  dia/semana numa linha do tempo.
- **Avisos no celular (Telegram)**: alerta que começa e que resolve, silêncio de madrugada (só o
  crítico toca), eventos de segurança e um resumo toda manhã. Sem internet, os avisos esperam na
  fila e chegam depois, com o horário.
- **Status geral**: verde/âmbar/vermelho com os motivos em português.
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
- **Backup diário criptografado (restic)** no HDD da máquina principal, em disco separado dos dados;
  drive pessoal previsto para depois. O git fica no GitHub.
- **Sentinela**: um Pi à parte avisa no Telegram se a máquina principal parar de responder (e diz se
  o problema parece ser a rede de casa), e avisa de novo quando ela volta.
- **Segurança em camadas**: HTTPS, 2FA, PIN na tela, firewall, fail2ban, sandbox do systemd,
  containers sem root, CSP estrita… detalhes em [docs/SECURITY.md](docs/SECURITY.md).

## A tela da V2: a bancada

Uma página só, em `/`, com uma barra de ícones que troca o centro entre seis visões. A fila
**"Esperando você"**, o **status**, o **cluster 3D** e o **globo** ficam sempre à vista.

| Visão | O que tem |
|---|---|
| **Bancada** | os agentes (quem trabalha, no quê, em qual worktree, o plano de cada um) e a atividade ao vivo |
| **Terminal** | a sessão persistente do Claude Code (tmux + ttyd) |
| **Editor** | o code-server (VS Code com terminais) da máquina principal, aberto no worktree de cada agente — [docs/EDITOR.md](docs/EDITOR.md) |
| **Tarefas** | o kanban (Algum dia → Próximo → Fazendo → Feito), com projetos, prazos e limite de foco |
| **Projetos** | o Workspace: contexto, objetivos, tarefas e subtarefas, registros e cronograma |
| **Infra** | os nós (com histórico e reinício dos serviços), internet, armazenamento e backup, alertas e conexões |

- **Você decide pela bancada:** a fila mostra pedidos de permissão e perguntas dos agentes, com o
  risco do comando; você aprova, nega ou responde ali, **com o PIN a cada decisão** (ou no terminal
  do agente — o primeiro vence). O seletor **Autônomo / Co-piloto / Manual** muda o que os agentes
  fazem sozinhos (irreversível nunca). E um **chat** manda instruções para cada agente. Avisa no
  Telegram quando alguém espera você. Guia: [docs/AGENTES.md](docs/AGENTES.md).
- **Vários monitores:** cada painel da bancada abre sozinho numa janela (`/painel.html?p=decisoes`,
  `chat`, `agentes`, `atividade`, `cluster`, `globo`) e cada visão tem endereço próprio (`/#tarefas`,
  `/#infra`...). Todas as janelas ficam em sincronia pelo servidor (SSE).
- **Modo vitrine (bloqueado):** o teclado do PIN aparece no lugar das visões e só a Infra fica
  visível; o que é sensível (agentes, terminal, tarefas, projetos, conexões) sai da página — em
  todas as janelas abertas. É o que o Pi Display mostra em tela cheia.
- **App em tela cheia** (`app/`, Electron): hub no monitor principal e satélites nos outros, como
  o Steam Big Picture — [docs/APP.md](docs/APP.md). Cliente leve: o Charles roda no servidor.
- Plano por etapas: [docs/ROADMAP.md](docs/ROADMAP.md). Falta só a etapa 5 (sessão dedicada no
  Linux), de propósito para depois.

![Visão Infra da V2 em modo demonstração](docs/img/infra.png)

Mockup de referência: [docs/design/bancada/](docs/design/bancada/). Endereços antigos
(`/bancada/...`) redirecionam para a V2.

## Como é montado

**Três máquinas, cada uma com um papel** (`CHARLES_TOPOLOGY=principal`):

| Máquina | Hardware | Papel |
|---|---|---|
| **Principal** | Dell T110 II (8 GB, até 32 GB) + SSD de 240 GB (sistema e dados) + HDD de 4 TB (backup) | o servidor: Core e painel, sessão do Claude, Prometheus, monitor de internet, backup, **agentes** e **editor** |
| **Pi Display** | Raspberry Pi 3B + monitor | só mostra o painel em tela cheia (Chromium kiosk) |
| **Pi Sentinela** (opcional, recomendada) | Raspberry Pi 3B (o antigo Pi Backend) | vigia a máquina principal e avisa no Telegram se ela parar de responder; também aparece no painel e no 3D |

Guia completo: **[docs/PRINCIPAL.md](docs/PRINCIPAL.md)**. No cluster 3D da bancada, a máquina
principal é uma torre, e as placas dos Pis ficam empilhadas em cima dela.

**Topologia antiga, de 3 aparelhos** (`CHARLES_TOPOLOGY=tres-nos`, o padrão do
`cluster.env.example`): continua funcionando, para quem prefere o servidor dividido.

| Nó | Hardware | Papel |
|---|---|---|
| Pi Backend | Raspberry Pi (1 GB basta) | API + painel (Charles Core), Caddy, Claude Code, MCP |
| Pi Display | Raspberry Pi (1 GB basta) + monitor | painel em tela cheia (Chromium kiosk) |
| Nó de storage | qualquer Pi 3B, Wyse 3040 ou mini PC x86, com 2 discos separados (dados e backup) | Prometheus, monitor de internet (blackbox), backup |

Nos 3 aparelhos tudo roda com padrões seguros para 1 GB de RAM; retenção de métricas e tetos de
memória são configuráveis no `cluster.env` (o modelo da máquina principal já vem com valores de 8 GB).
Sem nó de storage (só os 2 Pis), o Charles sobe e mostra métricas, monitor de internet e backup
externo como "não configurado": veja [docs/DEPLOY.md](docs/DEPLOY.md). No **Windows**, use o WSL
(mesma página, "Windows: use o WSL").

Arquitetura completa, diagramas e o porquê de cada decisão: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Experimente agora (sem nenhum Pi)

Modo demonstração com dados sintéticos, no seu PC (Linux, macOS ou WSL, com Python 3.11+):

```bash
./scripts/dev/run-demo.sh
```
Abra http://127.0.0.1:8700 e entre com o usuário que o script pedir para criar. Na demo, os agentes
se mexem sozinhos.

## Instalar nos aparelhos

Máquina principal (T110 II): **[docs/PRINCIPAL.md](docs/PRINCIPAL.md)**. Resumo:
`sudo ./scripts/bootstrap.sh principal --install-claude --install-editor`, depois `display` e
`sentinela` (cada um no seu Pi).

Três aparelhos: **[docs/DEPLOY.md](docs/DEPLOY.md)**, com cada comando explicado. Resumo:
`sudo ./scripts/bootstrap.sh storage`, depois `backend`, depois `display`.

Dia a dia, atualizações, backup/restauração e solução de problemas: [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Estrutura

```
core/        Charles Core — API, autenticação, regras (Python/FastAPI, arquitetura em camadas)
sonda/       sonda de monitoramento de cada nó (Python, só biblioteca padrão)
sentinela/   vigia a máquina principal e avisa no Telegram se ela cair (Python, só biblioteca padrão)
mcp/         servidor MCP: as ferramentas do Claude
web/         a bancada (V2) — HTML/CSS/JS puro, sem build e sem nada de terceiros
app/         app em tela cheia (Electron): hub + satélites, um por monitor
deploy/      configurações: systemd, Caddy, Prometheus, Compose, kiosk, hardening
scripts/     bootstrap dos nós, hook dos agentes (scripts/agentes/) e ferramentas de desenvolvimento
docs/        arquitetura, segurança, instalação, operação, agentes, app, editor e o plano (ROADMAP.md)
```

## Desenvolvimento

```bash
make dev        # cria .venv com tudo
make check      # lint + tipos + testes (Python e do app) + shellcheck (o mesmo que o CI roda)
make deploy-check  # valida prometheus/regras/blackbox/compose e o Caddyfile do backend (Docker)
make demo       # sobe o modo demo
make smoke      # testa a V2 inteira no Chromium (precisa do Playwright e do demo rodando)
```

## Estado do projeto

Testado neste repositório: 474 testes automatizados (Python 3.11 e 3.13, mais os do app), incluindo testes de
concorrência (2FA, limite de tarefas, reinícios, criação simultânea de projetos, decisões resolvidas
ao mesmo tempo) e do script de backup real com restic e sqlite3, migração de bancos antigos,
isolamento entre projetos, 10 cenários de teste das regras de alerta (`promtool test rules`: internet
e backup), um roteiro de 28 passos no Chromium cobrindo todas as funções (`make smoke`), validação
das configurações com as ferramentas oficiais (`caddy validate`,
`promtool`, blackbox `--config.check`, `docker compose config`, `systemd-analyze`, ShellCheck) e
testes de ponta a ponta com Prometheus, blackbox e Caddy reais em Docker, sonda real e backup real.

**Ainda não validado no hardware de verdade**: a execução completa dos scripts de bootstrap no T110
e nos Pis (inclusive a sentinela e o coletor de SMART), o kiosk na tela física, os limites de memória
e o desempenho dos agentes no T110 (veja ARCHITECTURE.md, seção 4).

**Ainda não validado na V2** (depende do seu hardware): o hook dos agentes ligado a um Claude Code
de verdade (testado com o script real contra um Core simulado, inclusive esperar e aprovar), o app
Electron numa tela de verdade (as regras dele têm testes; a janela não), o code-server atrás do
Caddy e o `Caddyfile` num Pi (a CI valida a sintaxe com `caddy validate`).

**Charles 3.0** (branch `danieli/charles-v3`): 632 testes Python e 76 em Node passando; a interface
V3 **ainda não rodou num navegador** e o runtime real dos agentes (tmux, worktrees) e as edições no
Electron ainda não rodaram em máquina de verdade — lista completa em
[docs/V3-PROGRESSO.md](docs/V3-PROGRESSO.md).

## Créditos

- Contornos dos continentes: [Natural Earth](https://www.naturalearthdata.com/) (domínio público),
  via [world-atlas](https://github.com/topojson/world-atlas) (ISC).
- Geolocalização de IPs: [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).
