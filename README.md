# Charles V3 — Assistente e Ambiente Central de Trabalho

> **Status (2026-12-01):** V3 consolidada como interface padrão (branch `charles/migracao-nemotron`), 770 testes passando (660 Python + 110 Node), `make check` verde, CI corrigido. **Próximo passo crítico:** `make smoke` no hardware real (T110) para validar V3 no navegador.

Charles V3 é a **central de comando do homelab e ambiente central de trabalho** do Daniel. A **bancada** é onde você trabalha junto com vários **agentes** (sessões do Claude Code, cada uma no seu worktree): a IA faz o trabalho, você acompanha, decide e também programa na mão. O **Workspace** guarda seus **projetos** (contexto, decisões, pesquisas, tarefas). E a saúde dos servidores, para onde eles se conectam, suas tarefas e o backup, com uma sessão do **Claude Code** sempre aberta para conversar e agir.

---

## O que há de novo na V3

| Sistema | Modo API | Descrição |
|---------|----------|-----------|
| **Missão** | `autonomo` | Você dá objetivos; agentes planejam e executam em paralelo; você supervisiona **por exceção**. Nada de risco é aprovado sozinho. |
| **Cabine** | `copiloto` | Pair programming: o agente propõe, você valida cada passo com o contexto na mão (diff por trecho, checkpoints, passo a passo, verificações, cartão de pedido, atalhos J/K/A/N/R/E, grafo de código, checklists). |
| **Oficina** | `manual` | Você dirige; os agentes são ferramentas que você chama (tmux worktree, Git por trecho, log ao vivo, inspetor, banco só leitura, console da API, caixa de ferramentas, snippets, macros). |

**Cada sistema tem duas edições:**
- **1 tela** (`1tela`): sistema contínuo para um monitor (ultrawide 21:9 primeiro). Palco + painéis ao redor. Compacta abaixo de 1200 px.
- **3 telas** (`3telas`): um sistema por monitor. Hub no centro, laterais em `/tela.html?s=<sistema>&t=<esquerda|centro|direita>`. No app Electron é automático com 3 monitores.

**Identidade visual única** (mesma paleta em todos os sistemas/edições — verde principal, âmbar = atenção, vermelho = risco/parar). Nada de cor por modo.

---

## 🚀 Novidades da V3 implementadas

### Nemotron Integration (IA orquestradora)
- **7 ferramentas reais**: `ler_contexto` (busca FTS5, caixa-preta, auditoria, arquivos), `consultar_estado` (agentes, missões, controle, uso), `propor_plano` (missão/agente), `coordenar_agentes` (iniciar/pausar/retomar/encerrar), `executar_ferramenta` (fluxo PIN), `gerar_relatorio` (entrega, placar, resumo manhã), `explicar_falha` (análise causa raiz).
- **Streaming real SSE** via NVIDIA NIM API + demo client determinístico.
- **Multiagente interno**: `NemotronManager` delega a Planner/Executor/Reviewer com serviços `NemotronService` especializados por papel e ferramentas restritas.
- **Aprovação server-side com PIN** + TTL 5 min, uso único, auditoria completa.
- **Iterações configuráveis** (`nemotron_max_iteracoes`, padrão 3) + continuação explícita via estado salvo.

### Autorregeneração Supervisionada (Self-healing)
Ciclo completo: **Detecção → Classificação → Reprodução → Correção → Testes → Revisão → Aprovação (hash exato + PIN) → Deploy atômico → Verificação → Recuperação**.
- 10 entidades: `Incidente`, `Diagnostico`, `Reproducao`, `CorrecaoCandidata`, `ResultadoTestes`, `Revisao`, `Aprovacao`, `Aplicacao`, `Verificacao`, `Recuperacao`.
- **SoD rigoroso**: Autor (LLM) ≠ Revisor (LLM independente + validadores) ≠ Aprovador (humano + PIN) ≠ DeployManager (server-side) ≠ RecoveryAgent (standalone).
- **RecoveryAgent standalone** (Python) fora do processo principal, contador persistido, parada definitiva após 3 falhas + escalação humana.
- Feature flags: `auto_regeneration.enabled=false` default, `test_mode`, `kill_switch`, `self_evolution` com gates (aprovação dupla, deploy canário, janela 1h).

### NEXO Framework (Missões Estruturadas)
Framework de missões com alternativas, hipóteses, tarefas, experimentos, evidências, decisões, cápsulas de continuidade e pontos de retomada determinísticos.
- **Cápsulas de continuidade**: export/import atômico, checksum SHA-256 canônico, detecção de colisão/ciclos.
- **Validação cruzada**: referências cruzadas validadas (órfãos, ciclos DFS em `parent_alternativa_id`).
- **Ponto de retomada determinístico** sem IA.

---

## O que a bancada V3 faz (interface)

A **barra global** está em **todas as janelas** de todos os sistemas/edições:
```
[PARAR ▾] [Ctrl+K buscar/comandos] [chat do Charles] [N esperando você] [selo · edição] [modo ▾] [ao vivo] [relógio] [Bloquear]
```
- **PARAR** pausa o agente selecionado (ou todos). Menu: pausar todos, retomar, encerrar (confirma), pânico (Ctrl+Shift+P: pausa todos, trava janelas, avisa Telegram, retomar exige PIN).
- **Chat do Charles**: `@agente texto` manda mensagem; `/parar`, `/retomar`, `/encerrar`, `/panico`, `/plano|/revisar|/testar|/explicar @agente`. **Só propõe** (botão Confirmar).
- **Ctrl+K**: paleta com busca difusa (ações, visões, agentes), recentes no servidor.
- **Matriz PIN**: aprovar/negar/responder = SIM; trocar para Missão = SIM; pânico/retomar pós-pânico = SIM; encerrar/aceitar entrega = não (mas confirma).

| Sistema | 1 tela | 3 telas (esq. · centro · dir.) |
|---------|--------|---|
| Missão | radar · palco de missões · comando · linha do tempo | Radar · Missões · Comando |
| Cabine | contexto · revisão · conversa | Contexto · Revisão · Conversa |
| Oficina | explorar · editor · ferramentas | Explorar · Editor · Ferramentas |

**Busca universal** (componente `busca`): fontes — decisões, mensagens, caixa-preta, notas, missões, auditoria (só painel), **arquivos** (literal via `ripgrep` ou Python fallback, raízes = `repositorios` + `raizes_git`, ocultos/segredos filtrados).

---

## Arquitetura & Hardware

**Topologia principal (hoje):** Máquina principal **Dell T110 II** (8–32 GB RAM) assume Core, Claude, Prometheus, backup, agentes, editor. **Pi Display** só mostra o painel. **Pi Sentinela** (antigo Pi Backend) vigia o T110 e avisa no Telegram se cair.

| Máquina | Hardware | Papel |
|---------|----------|-------|
| **Principal** | Dell T110 II (8–32 GB) + SSD 240 GB + HDD 4 TB | Core, painel, sessão Claude, Prometheus, internet monitor, backup, **agentes**, **editor** |
| **Pi Display** | Raspberry Pi 3B + monitor | Painel em tela cheia (Chromium kiosk) |
| **Pi Sentinela** | Raspberry Pi 3B (o antigo Pi Backend) | Vigia a principal, avisa no Telegram se ela cair |

> Guia completo: **[docs/PRINCIPAL.md](docs/PRINCIPAL.md)**. Arquitetura completa: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

---

## Experimente agora (sem nenhum Pi)

Modo demonstração com dados sintéticos, no seu PC (Linux, macOS ou WSL, Python 3.11+):

```bash
./scripts/dev/run-demo.sh
```

Abra `http://127.0.0.1:8700` e crie o usuário quando o script pedir. Na demo, os agentes se mexem sozinhos.

> **V3 na demo**: a V3 é agora a interface padrão. `?ui=v2` força a V2 (compatibilidade durante transição). `?ui=v3` força a V3 explicitamente. A preferência `ui` do servidor também controla o padrão.

---

## Instalação nos aparelhos

**Máquina principal (T110 II):**
```bash
sudo ./scripts/bootstrap.sh principal --install-claude --install-editor
```
Depois `display` e `sentinela` (cada um no seu Pi).

**Três aparelhos (topologia antiga):**
```bash
sudo ./scripts/bootstrap.sh storage
sudo ./scripts/bootstrap.sh backend
sudo ./scripts/bootstrap.sh display
```

Guia completo: **[docs/PRINCIPAL.md](docs/PRINCIPAL.md)** | Deploy: **[docs/DEPLOY.md](docs/DEPLOY.md)** | Operação: **[docs/OPERATIONS.md](docs/OPERATIONS.md)**.

---

## Estrutura do repositório

```
core/        Charles Core — API, autenticação, regras (Python/FastAPI, arquitetura em camadas)
sonda/       Sonda de monitoramento de cada nó (Python, só biblioteca padrão)
sentinela/   Vigia a máquina principal e avisa no Telegram se ela cair (Python, só biblioteca padrão)
mcp/         Servidor MCP: as ferramentas do Claude
web/         A bancada V3 — HTML/CSS/JS puro, sem build, sem terceiros, CSP estrita
app/         App em tela cheia (Electron): hub + satélites, um por monitor
deploy/      Configurações: systemd, Caddy, Prometheus, Compose, kiosk, hardening
scripts/     Bootstrap dos nós, hook dos agentes (scripts/agentes/), ferramentas de desenvolvimento
docs/        Arquitetura, segurança, instalação, operação, agentes, app, editor, plano (ROADMAP.md)
nexo-preparacao/ Preparação do framework NEXO (código de referência, contratos, testes)
```

---

## Desenvolvimento

```bash
make dev           # cria .venv com tudo
make check         # lint (ruff) + tipos (mypy estrito) + testes (Python + app) + shellcheck (mesmo do CI)
make deploy-check  # valida prometheus/regras/blackbox/compose e Caddyfile (precisa Docker)
make demo          # sobe modo demo em http://127.0.0.1:8700
make smoke         # testa V3 inteira no Chromium/Playwright (precisa demo rodando)
make fmt           # formata código (ruff)
make lock          # regenera requirements.lock com hashes (ARM64 + x86)
```

---

## Estado do Projeto (2026-12-01)

| Métrica | Valor |
|---------|-------|
| **Testes Python** | 660 passed, 1 skipped |
| **Testes Node** | 110 passed |
| **Lint (ruff)** | ✅ All checks passed |
| **Types (mypy estrito)** | ✅ Success |
| **ShellCheck** | ✅ All passed |
| **CI (`make check`)** | ✅ Verde |

### Implementado (código + testes)
- ✅ **Etapas 0–8ab** (V3 core): PARAR/chat/paleta, Cabine, Oficina, Missão, macros, janela execução, grafo código, mapa impacto, árvore marcada, Gantt, grafo missões, modo foco, recorrências, placar, resumo manhã, MCP missões, Electron edições.
- ✅ **Nemotron Integration**: 7 ferramentas, streaming SSE, multiagente (Planner/Executor/Reviewer), aprovação PIN, iterações configuráveis + continuação.
- ✅ **Autorregeneração**: 10 entidades, 3 migrações (019-021), SoD, RecoveryAgent, feature flags.
- ✅ **NEXO**: 10 entidades, 2 migrações (022-023), cápsulas, validação cruzada, checkpoint determinístico.
- ✅ **5 migrações SQL** (019–023) aplicáveis incremental.
- ✅ **Testes**: 660 Python + 110 Node = 770 passing.

### Bloqueado (precisa hardware T110)
- ❌ `make smoke` (Chromium/Playwright) — V3 nunca rodou num navegador.
- ❌ `RuntimeTmux` (tmux worktree + Claude Code real) — Oficina/Missão não iniciam agentes reais.
- ❌ Electron 3 monitores — edição automática não validada.
- ❌ RSS do Core — linha de base R12 (repouso + 16 SSE + 3 agentes).
- ❌ `charles-secret nemotron-api-key` — Nemotron real não testável.

> Detalhes completos: **[docs/V3-PROGRESSO.md](docs/V3-PROGRESSO.md)** | Matriz requisitos: **[docs/MATRIZ_REQUISITOS.md](docs/MATRIZ_REQUISITOS.md)** | Relatório preparação vs repositório: **[PREPARACAO-vs-REPOSITORIO.md](PREPARACAO-vs-REPOSITORIO.md)**.

---

## Créditos

- Contornos dos continentes: [Natural Earth](https://www.naturalearthdata.com/) (domínio público), via [world-atlas](https://github.com/topojson/world-atlas) (ISC).
- Geolocalização de IPs: [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).