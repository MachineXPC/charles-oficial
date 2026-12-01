# FASE 0 — INVENTÁRIO BASELINE DO CHARLES V3

*Gerado em: 2026-12-01*

---

## 1. RESUMO EXECUTIVO

**Estado geral do Charles V3:** O projeto está em estado avançado de desenvolvimento com **770 testes passando (660 Python + 110 Node)**, lint (ruff), typecheck (mypy estrito) e shellcheck todos verdes. A arquitetura V3 (Missão, Cabine, Oficina com edições 1 tela e 3 telas) está **implementada no código** mas **nunca validada em navegador real** — o `make smoke` (Chromium/Playwright) está bloqueado por falta de hardware T110.

**Arquitetura encontrada:** Monorepo Python/FastAPI com arquitetura em camadas (Domain → Application → Infrastructure → API), interface web V3 em HTML/CSS/JS puro (sem build, CSP estrita), sistema de agentes via hooks do Claude Code, integração Nemotron via NVIDIA NIM API, autorregeneração supervisionada com SoD rigoroso, framework NEXO para missões estruturadas, infraestrutura local (Dell T110 II + 2× Raspberry Pi 3B) com systemd, Caddy, Prometheus, sondas HMAC-assinadas e sentinela externa.

**Principais lacunas operacionais:**
- Nemotron real não testado (falta `charles-secret nemotron-api-key` + hardware)
- `RuntimeTmux` (worktree + Claude Code real) não validado
- Electron 3 monitores não validado
- RSS do Core não medido (linha de base R12)
- `make smoke` nunca rodou

---

## 2. ESTADO INICIAL

### 2.1 Git Local
| Item | Valor |
|------|-------|
| Diretório raiz | `/home/machinexpc/charles-oficial` |
| Branch atual | `master` |
| Commit HEAD | `2412f0c` (Merge pull request #1 from MachineXPC/dependabot/pip/mcp/httpx-gte-0.29.0) |
| Últimos 10 commits | Ver `git log -10 --oneline` |
| Remotes | `origin` → `https://github.com/MachineXPC/charles-oficial.git` (fetch/push) |
| Modificações staged | Nenhuma (`git diff --cached --stat` vazio) |
| Modificações unstaged | Nenhuma (`git diff --stat` vazio) |
| Arquivos não rastreados | `.dev/`, `.venv/`, arquivos de demo temporários |

### 2.2 Relação com GitHub
- Branch padrão remota: `master` (origin/HEAD → origin/master)
- O estado local **está sincronizado** com origin/master (HEAD → origin/master)
- Nenhuma alteração local não publicada
- Nenhuma alteração remota não incorporada
- Branch dependabot já mergeada (#1)

---

## 3. INVENTÁRIO DA ESTRUTURA

### 3.1 Estrutura de Diretórios (570 arquivos totais, 366 de código/config)

| Diretório | Arquivos | Linguagens | Responsabilidade Principal |
|-----------|----------|------------|---------------------------|
| `core/` | ~280 | Python, TOML, SQL | Núcleo: API, auth, agentes, missões, Nemotron, auditoria, workspace |
| `web/` | ~85 | HTML, CSS, JS | Interface V3 (Cabine, Oficina, Missão, shell global, componentes) |
| `mcp/` | ~20 | Python | Servidor MCP (ferramentas do Claude Code) |
| `sonda/` | ~10 | Python | Monitoramento de nós (conexões, fail2ban, Claude) — só stdlib |
| `sentinela/` | ~5 | Python | Vigia máquina principal, avisa Telegram — só stdlib |
| `deploy/` | ~35 | Shell, YAML, systemd | Bootstrap, Caddy, Prometheus, Compose, kiosk, hardening |
| `scripts/` | ~35 | Shell, Python | Bootstrap nós, hook agentes, dev tools, smoke test |
| `docs/` | ~18 | Markdown | Arquitetura, segurança, operações, agentes, roadmap, progresso |
| `app/` | ~5 | JS | Electron app (hub + satélites) |
| `tests/` | (em core/tests) | Python | 660 testes unitários/integração |
| `nexo-preparacao/` | ~10 | Python, JSON | Preparação framework NEXO (referência, contratos, testes) |

### 3.2 Detalhamento por Componente Principal

#### **core/** — Charles Core (FastAPI, Python 3.11+)
- **src/charles_core/** — Código fonte (Domain, Application, Infrastructure, API, Bootstrap, CLI)
- **config/** — `core.demo.toml` (demo), templates para produção
- **tests/** — 660 testes (pytest, asyncio, fixtures isolados)
- **requirements.lock** — 89 dependências com hashes (uv compile universal ARM64+x86)

**Módulos Domain (38 arquivos):**
`agenda.py, agentes.py, audit, autorregeneracao.py, busca.py, caixa_preta.py, controle.py, errors.py, foco.py, grafo_codigo.py, internet.py, log.py, macros.py, missoes.py, modelos_nemotron.py, monitoring.py, nexo.py, network.py, notas.py, passos.py, pedidos_cabine.py, preferencias.py, projetos.py, recorrencias.py, relatorios.py, regras.py, runtime.py, services.py, tasks.py, travas.py, uso.py, verificacoes.py, workspace.py`

**Módulos Application (37 arquivos):**
Serviços de caso de uso: `agenda.py, agentes.py, audit, auth, barramento.py, busca.py, cache.py, caixa_preta.py, controle.py, git_oficina.py, grafo_codigo.py, internet.py, missoes.py, monitoring.py, nemotron.py, nemotron_manager.py, network.py, notas.py, notifications.py, oficina.py, passos.py, plano.py, ports.py, preferencias.py, ratelimit.py, recorrencias.py, relatorios.py, revisao.py, regras.py, services.py, storage.py, tasks.py, travas.py, verificacoes.py, workspace.py`

**Módulos Infrastructure (31 arquivos):**
Adaptadores concretos: `agenda.py, agentes.py, aprovacao_ferramenta.py, busca.py, busca_arquivos.py, caixa_preta.py, controle.py, db.py, demo.py, demo_agentes.py, demo_git.py, executor.py, geoip.py, git_cli.py, inspetor.py, leitor_codigo.py, missoes.py, nemotron_client.py, notas.py, passos.py, plano.py, prometheus.py, recorrencias.py, regras.py, repositories.py, runtime_falso.py, runtime_tmux.py, security.py, sistema.py, sondas.py, systemd.py, telegram.py, travas.py, unavailable.py`

**API (18 arquivos):**
Rotas FastAPI: `agentes.py, app.py, audit, busca.py, caixa_preta.py, controle.py, deps.py, git.py, missoes.py, middleware.py, nemotron.py, notas.py, oficina.py, planos.py, preferencias.py, presenters.py, revisao.py, routes.py, schemas.py, uso.py, workspace_routes.py`

#### **web/** — Interface V3 (HTML/CSS/JS puro, sem build)
- **index.html** — Hub V2 (bancada única: status, terminal, tarefas, projetos, infra)
- **tela.html** — Base V3 (carrega shell V3 dinamicamente, suporta `?s=<sistema>&t=<tela>`)
- **painel.html** — Painel satélite V2 (agora com barra V3 global)
- **js/main.js** — Entry point (detecta `?ui=v3`, carrega `v3.js` ou V2)
- **js/shell/v3.js** — Shell global V3 (barra, PARAR, chat, paleta, atalhos, edições, temas, lock)
- **js/sistemas/** — 3 sistemas × 2 edições = 6 manifestos declarativos
  - `cabine/manifesto.1tela.js`, `cabine/manifesto.3telas.js` (esquerda/centro/direita)
  - `oficina/manifesto.1tela.js`, `oficina/manifesto.3telas.js` (esquerda/centro/direita)
  - `missao/manifesto.1tela.js`, `missao/manifesto.3telas.js` (esquerda/centro/direita)
- **js/componentes/** — 50+ componentes reutilizáveis (agentes, busca, chat, diff, editor, git, kanban, etc.)
- **js/views/** — `lock.js`, `login.js`
- **css/** — `tokens.css` (design tokens), `shell.css` (shell global), `charles.css` (componentes)

#### **mcp/** — Servidor MCP (Model Context Protocol)
- **src/charles_mcp/server.py** — 40KB, ferramentas expostas ao Claude Code
- **requirements.lock** — 89 dependências (separado do core)

#### **sonda/** — Monitoramento de Nó (Python stdlib only)
- **charles_sonda.py** — 423 linhas, HMAC request/response, `/proc/net` parsing, fail2ban bans, Claude process detection
- Protocolo: HMAC-SHA256 request + response signing, anti-replay (nonce), clock skew ±30s

#### **sentinela/** — Vigia Externa (Python stdlib only)
- **charles_sentinela.py** — 275 linhas, polling `/healthz` a cada 60s, 3 falhas = aviso Telegram, lembrete a cada 6h, aviso de volta
- Testa roteador para distinguir "máquina" vs "rede/casa"

#### **deploy/** — Infraestrutura como Código
- **principal/** — `core.toml.tmpl` (produção), `charles-claude-memory.conf`
- **backend/** — systemd units, Caddyfile, `core.toml.tmpl`, `charles-secret.sh`, update-geoip
- **storage/** — Docker Compose (Prometheus, blackbox), regras, backup script, Caddyfile
- **common/** — Hardening (sysctl, fail2ban, journald, logrotate, sshd, unattended-upgrades)
- **display/** — kiosk Chromium, xinitrc
- **sentinela/** — systemd unit, env template

#### **scripts/** — Automação e Bootstrap
- **bootstrap.sh** — Instala nós (principal, display, sentinela, storage)
- **roles/** — `principal.sh`, `display.sh`, `sentinela.sh`, `storage.sh`, `backend.sh`, `common.sh`
- **agentes/charles_hook.py** — Hook Claude Code (439 linhas, traduz eventos, espera decisões, PARAR cooperativo)
- **dev/** — `run-demo.sh`, `smoke.cjs` (Playwright), `check-deploy.sh`
- **tools/** — `build_world_map.py`

---

## 4. ARQUITETURA ATUAL

### 4.1 Inicialização e Composição (bootstrap.py)
**Raiz de composição única** — `build_container(settings, secrets)` monta todo o grafo de dependências:
1. Carrega `Settings` (TOML + segredos em arquivos)
2. Inicializa `Database` (SQLite, migrações 001-023 aplicadas incremental)
3. Cria `Container` (dataclass com 40+ serviços)
4. Injeta dependências via ports/interfaces (Application → Infrastructure)
5. Modo demo: substitui adaptadores reais por `Demo*` (métricas, sondas, geo, git, executor, runtime)
6. Registra `background_jobs` (agenda, simulação demo) e `clients` (httpx para cleanup)

### 4.2 Camadas e Comunicação
| Camada | Responsabilidade | Comunicação |
|--------|------------------|-------------|
| **Domain** | Entidades puras, regras de negócio, validações | Sem dependências externas |
| **Application** | Casos de uso, orquestração, ports (interfaces) | Usa Domain, define Ports |
| **Infrastructure** | Adaptadores concretos (SQLite, HTTP, systemd, git, Nemotron) | Implementa Ports |
| **API** | Rotas FastAPI, serialização, auth middleware | Usa Application services |
| **Bootstrap** | Composição única, wiring, lifecycle | Conhece todas as implementações |

**Barramento de eventos** (`Barramento`): Pub/sub em memória para desacoplar serviços (ex.: agentes → missões, travas → UI).

### 4.3 Persistência
- **SQLite** (arquivo único, WAL mode) — `Database` inicializa schema via migrações numeradas (001-023)
- **Repositories** — 13 repositórios tipados (`SqliteUserRepository`, `SqliteAgentesRepository`, `SqliteMissoesRepository`, etc.)
- **Migrações** — Aplicadas na inicialização (`db.initialize()`), idempotentes, ordem fixa

### 4.4 Autenticação e Autorização
- **Argon2id** (OWASP profile: m=47MiB, t=1, p=1) — senhas e PIN
- **TOTP** (RFC 6238, SHA-1, 6 dígitos, 30s, window=1) — 2FA opcional
- **Sessões server-side** — Token 256 bits no cookie `__Host-` (HttpOnly, Secure, SameSite=Strict), SHA-256 no banco
- **Escopos (tokens API)** — `PAINEL_SCOPES` = `terminal`, `agentes:decide`, `agentes:controle`, `missoes:write` (só painel)
- **Rate limiting** — `FailureLimiter` por IP e global, 5 erros PIN = sessão encerrada
- **Bloqueio inatividade** — Validado no servidor (10 min default), não depende de JS

### 4.5 Agentes (Sessões Claude Code)
- **Hook** (`scripts/agentes/charles_hook.py`) — Traduz eventos Claude Code → eventos Charles
- **Estados** — `TRABALHANDO`, `AGUARDANDO`, `OCIOSO`, `SEM_SINAL` (30min sem evento), `ENCERRADO`
- **Decisões** — Fila no banco (`permissao`, `pergunta`), resolvidas por painel (PIN) ou terminal
- **Modos** — `AUTONOMO` (aprova leitura certa), `COPILOTO` (espera sempre), `MANUAL` (mostra e espera)
- **Classificação risco** — Determinística (regex): `LEITURA` → `NORMAL` → `ALTO` → `IRREVERSIVEL`
- **PARAR cooperativo** — `RuntimeTmux` pausa via `tmux send-keys C-c`; `SemRuntime` só pausa cooperativa

### 4.6 Missões (V3)
- **Estados** — `BACKLOG` → `PLANEJANDO` → `AGUARDANDO_PLANO` → `EXECUTANDO` → `EM_REVISAO` → `ENTREGUE` | `PAUSADA` | `CANCELADA`
- **Coleira** — Pastas permitidas, orçamento (ações/minutos), janela execução, travas
- **Agente dedicado** — `missao-<id>` (worktree própria, branch `agent/missao-<id>`)
- **Reverter** — Apaga branch, guarda em `refs/charles/missoes/<id>/` (nada se perde)
- **Dependências** — DAG validado (sem ciclos), `planejar` bloqueado se dependência não `ENTREGUE`

### 4.7 Tratamento de Erros e Encerramento
- **Domain errors** — `ValidationFailedError`, `NotFoundError`, `ConflictError`, `PermissionDeniedError`
- **Nemotron errors** — `NemotronUnavailableError` (recuperável), `NemotronValidationError` (não recuperável)
- **Container.aclose()** — Fecha todos os `httpx.AsyncClient` (Prometheus, sondas, Telegram)
- **Background jobs** — Cancelados via `asyncio.CancelledError` no shutdown
- **Sistema operacional** — Systemd gerencia restart (`Restart=on-failure`), healthcheck via `/healthz`

---

## 5. INTELIGÊNCIA NEMOTRON

### 5.1 Implementação Existente
| Componente | Arquivo | Status |
|------------|---------|--------|
| **Cliente NIM** | `infrastructure/nemotron_client.py` | ✅ Implementado (async + sync, streaming SSE real) |
| **Cliente Demo** | `infrastructure/nemotron_client.py` | ✅ Determinístico para testes |
| **Domain models** | `domain/nemotron.py` | ✅ 7 ferramentas, contextos, validação |
| **Executor ferramentas** | `application/nemotron.py` (NemotronExecutor) | ✅ 7 ferramentas + aprovação PIN |
| **Serviço principal** | `application/nemotron.py` (NemotronService) | ✅ Loop iterações, continuação explícita, streaming |
| **Manager multiagente** | `application/nemotron_manager.py` | ✅ Planner/Executor/Reviewer delegados |
| **Factory** | `infrastructure/nemotron_client.py:criar_cliente_nemotron` | ✅ Demo vs Produção |

### 5.2 7 Ferramentas Reais
1. **`ler_contexto`** — Busca FTS5 + caixa-preta + auditoria + arquivos (ripgrep/Python)
2. **`consultar_estado`** — Agentes, missões, controle, uso
3. **`propor_plano`** — Plano estruturado para missão/agente (precisa aprovação)
4. **`coordenar_agentes`** — Iniciar/pausar/retomar/encerrar/interromper via Oficina
5. **`executar_ferramenta`** — Fluxo PIN (aprovação store, TTL 5min, uso único)
6. **`gerar_relatorio`** — Entrega, placar, resumo manhã
7. **`explicar_falha`** — Análise causa raiz (caixa-preta, eventos, orçamento)

### 5.3 Fluxo Real vs Desenho
```
Usuário → Charles Core → NemotronService → NVIDIA NIM API
                            ↓
                    Resposta estruturada (JSON)
                            ↓
                    Validação (ferramentas permitidas, plano)
                            ↓
                    NemotronExecutor → Serviços Charles (auth, audit, limites)
                            ↓
                    Aprovação humana (PIN) se requer_aprovacao
                            ↓
                    Execução controlada + Auditoria + Persistência
```

**Divergências identificadas:**
- Streaming real funciona no cliente (`processar_stream_async`), mas **não validado end-to-end no navegador**
- `NemotronManager` delega a serviços especializados por papel, mas **Planner/Executor/Reviewer não são classes separadas** — são instâncias de `NemotronService` com ferramentas restritas
- Continuação explícita salva `estado_continuacao` (histórico + iterações), mas **não testada em operação longa**
- HTTP 429 / Retry-After / Backoff / Circuit Breaker — **não implementados no cliente NIM** (só timeout e raise_for_status)

### 5.4 Limitações e Pendências
| Item | Status | Evidência |
|------|--------|-----------|
| Cliente HTTP compartilhado | ✅ Sim | `_get_client()` reutiliza `httpx.AsyncClient` |
| Concorrência descontrolada | ⚠️ Parcial | `limits=httpx.Limits(max_connections=10)` no bootstrap, mas cliente NIM cria o próprio |
| HTTP 429 handling | ❌ Não | `raise_for_status()` só levanta `HTTPStatusError` |
| Retry-After respect | ❌ Não | Não lido do header |
| Backoff exponencial | ❌ Não | Não implementado |
| Circuit breaker | ❌ Não | Não implementado |
| Histórico preserva papéis | ✅ Sim | `historico_recente` tuple[str] no domain |
| Streaming real | ✅ Código | `processar_stream_async` com SSE parsing |
| Respostas estruturadas validadas | ✅ Sim | `validar_resposta_nemotron()` no domain |
| Limite ferramentas server-side | ✅ Sim | `ferramentas_disponiveis` passada na solicitação |
| Operações interrompidas retomáveis | ✅ Código | `estado_continuacao` com `historico_atual` + `iteracoes_usadas` |
| API Key real testada | ❌ Não | Falta `charles-secret nemotron-api-key` + hardware |

---

## 6. SISTEMA MULTIAGENTE

### 6.1 Papéis Identificados
| Papel | Implementação | Estado |
|-------|---------------|--------|
| **Planner** | `NemotronService` com ferramentas `{LER_CONTEXTO, CONSULTAR_ESTADO, PROPOR_PLANO}` | ✅ Estrutura existente |
| **Executor** | `NemotronService` com ferramentas `{COORDENAR_AGENTES, EXECUTAR_FERRAMENTA, GERAR_RELATORIO}` | ✅ Estrutura existente |
| **Reviewer** | `NemotronService` com ferramentas `{LER_CONTEXTO, CONSULTAR_ESTADO, EXPLICAR_FALHA, GERAR_RELATORIO}` | ✅ Estrutura existente |
| **Manager** | `NemotronManager` — orquestra Planner/Executor/Reviewer, decide delegação | ✅ Implementado |

### 6.2 Estado e Persistência
- **Planos** — `SqlitePlanoRepository` (aprovados) + `Agente.plano` (TodoWrite do agente, em memória)
- **Tarefas** — `TaskService` (kanban: NEXT/DOING/SOMEDAY/DONE) + `SqliteTaskRepository`
- **Missões** — `MissoesService` + `SqliteMissoesRepository` (estados, eventos, dependências, relatórios)
- **Checkpoints** — `PassoAPassoService` + `SqlitePassoAPasso` (Cabine: passo a passo com pausa)
- **Caixa-preta** — `CaixaPretaService` + `SqliteCaixaPretaRepository` (eventos imutáveis, retenção configurável)
- **Auditoria** — `SqliteAuditLog` (todas as decisões, ações sensíveis, mudanças de estado)

### 6.3 Continuidade
- **Missões** — Estado persistido no banco, `verificar_travas()` chamado on-read (sem loop background)
- **Agentes** — Sessão tmux sobrevive a restart do Core; `RuntimeTmux` reconecta worktree
- **Nemotron** — `estado_continuacao` serializável (histórico + iterações) para retomar loops longos
- **Autorregeneração** — `Incidente` com contadores persistidos, `RecoveryAgent` standalone fora do processo

### 6.4 Segurança e Controle
| Controle | Quem | Implementação |
|----------|------|---------------|
| Executar agente | Daniel (painel) | `OficinaService.iniciar/continuar` + PIN para Missão |
| Aprovar/negar decisão | Daniel (painel) | `AgentesService.decidir` + PIN a cada decisão |
| Pausar/retomar agente | Daniel / Charles (auto) | `ControleService.parar/retomar` + `pausar_pelo_charles` |
| Encerrar agente | Daniel | `ControleService.encerrar` |
| PARAR (pânico) | Daniel (Ctrl+Shift+P) | `barra.panico()` → pausa todos + trava janelas + Telegram + PIN para retomar |
| Aprovar plano missão | Daniel (PIN) | `MissoesService.aprovar_plano` |
| Reverter missão | Daniel (PIN + confirmação) | `MissoesService.reverter` (guarda refs) |
| Aceitar entrega | Daniel | `MissoesService.aceitar` (não faz merge) |

### 6.5 Classificação dos Componentes
| Componente | Classificação |
|------------|---------------|
| Agentes (estados, decisões, planos, hooks) | **Funcionalidade implementada** (660 testes cobrem) |
| Missões (estados, transições, coleira, orçamento) | **Funcionalidade implementada** |
| Oficina (worktree, git, verificações, executor) | **Funcionalidade implementada** (demo: `RuntimeFalso`, `ExecutorDemo`) |
| Nemotron Planner/Executor/Reviewer | **Funcionalidade parcialmente integrada** (instâncias de serviço, não classes separadas) |
| NemotronManager | **Funcionalidade implementada** (orquestração, delegação) |
| RuntimeTmux (tmux + Claude Code real) | **Dependente de infraestrutura externa** (não validado) |
| Autorregeneração (ciclo completo) | **Estrutura existente** (entidades, migrações, SoD) — não validada operacionalmente |
| NEXO (missões estruturadas) | **Estrutura existente** (entidades, validação cruzada, cápsulas) — não integrada ao Core |

---

## 7. RUNTIME E DEPENDÊNCIAS LEGADAS

### 7.1 Mapa de Referências a Claude/Anthropic
| Arquivo/Local | Tipo | Status |
|---------------|------|--------|
| `scripts/agentes/charles_hook.py` | **Operacional ativa** | Hook obrigatório para agentes (relata eventos, espera decisões) |
| `infrastructure/runtime_tmux.py` | **Operacional ativa** | `RuntimeTmux` executa `tmux new-session -d claude` (prefixo configurável) |
| `domain/agentes.py` | **Referência histórica** | `_is_claude()` detecta `claude` ou `claude-code` no cmdline |
| `deploy/backend/charles-claude.service` | **Operacional ativa** | Systemd unit para sessão Claude Code persistente |
| `docs/AGENTES.md` | **Documentação** | Guia completo de instalação e uso dos agentes |
| `docs/ARCHITECTURE.md` | **Documentação** | Referencia Claude Code como runtime dos agentes |
| `README.md` | **Documentação** | "sessão do Claude Code sempre aberta" |
| `core/config/core.demo.toml` | **Configuração** | `nodes[0].role = "principal"` roda agentes |
| `bootstrap.py:580-583` | **Operacional ativa** | `RuntimeTmux(settings.agentes.executor_prefixo, settings.agentes.claude)` |

### 7.2 Distinção de Dependências
| Categoria | Componentes | Ação Futura |
|-----------|-------------|-------------|
| **Operacional ativa** | Hook agentes, RuntimeTmux, systemd unit, config executor_prefixo | Substituir `claude` por cliente Nemotron/NIM no runtime; manter hook para relatar eventos de *qualquer* agente |
| **Desenvolvimento** | `charles_hook.py --teste`, `scripts/dev/smoke.cjs` (testa V2) | Atualizar smoke test para V3 + Nemotron |
| **Ferramentas MCP** | `mcp/src/charles_mcp/server.py` | Ferramentas expostas ao Claude Code — migrar para API Nemotron |
| **Referências históricas** | Docs, comentários, nomes de variáveis (`claude` em configs) | Limpar na migração Nemotron |
| **Documentação desatualizada** | `docs/AGENTES.md`, `docs/ARCHITECTURE.md` | Reescrever para Nemotron como orquestrador |
| **Código não utilizado** | `SemRuntime` (quando sem executor_prefixo), `ExecutorDemo` | Manter para demo/testes |

### 7.3 Pontos de Integração Críticos para Migração
1. **`RuntimeTmux`** → Novo `RuntimeNemotron` que executa via `NemotronManager` (sem tmux)
2. **`charles_hook.py`** → Manter para relatar eventos, mas remover `esperar_decisao` (Nemotron usa aprovação server-side PIN)
3. **MCP tools** → Expor via `NemotronService.executar_ferramenta` (já implementado)
4. **Config `agentes.claude`** → Remover; usar `agentes.modelo_nemotron` + `agentes.nemotron_api_key_secret`

---

## 8. INTERFACE V3

### 8.1 Estrutura HTML/CSS/JS
| Arquivo | Linhas | Responsabilidade |
|---------|--------|------------------|
| `index.html` | 338 | Hub V2 (login, status, terminal, tarefas, projetos, infra) |
| `tela.html` | 253 | Base V3 (carrega shell dinamicamente, lock card, templates V2 hidden) |
| `painel.html` | 747 | Painel satélite V2 + barra V3 global |
| `js/main.js` | ~200 | Entry point, detecta `?ui=v3`, carrega `v3.js` |
| `js/shell/v3.js` | 350 | Shell global (barra, PARAR, chat, paleta, atalhos, edições, temas, lock) |
| `css/tokens.css` | 3449 | Design tokens (cores, espaçamento, tipografia, shadows, z-index) |
| `css/shell.css` | 16316 | Shell global styles (barra, PARAR, chat, paleta, lock, avisos) |
| `css/charles.css` | 39625 | Componentes (kanban, diff, editor, terminal, grafos, cards, etc.) |

### 8.2 Sistemas V3 (Manifestos Declarativos)
| Sistema | 1 Tela | 3 Telas (Esq·Centro·Dir) | Áreas Principais |
|---------|--------|--------------------------|------------------|
| **Cabine** | `contexto | palco | conversa` | Contexto / Revisão / Conversa | `arvore-marcada`, `passos`, `diff`, `testes`, `chat`, `decisoes`, `cartao-pedido` |
| **Oficina** | `explorar | palco | ferramentas` | Explorar / Editor / Ferramentas | `busca`, `editor`, `terminal`, `git`, `chamar-agente`, `plano`, `decisoes`, `log` |
| **Missão** | `radar | palco+comando | tempo` | Radar / Missões / Comando | `kanban-missoes`, `detalhe-missao`, `radar-faixa`, `cluster3d`, `gantt`, `placar` |

**Componentes globais (barra V3):**
- `PARAR` dropdown (pausar selecionado/todos, retomar, encerrar, pânico)
- `Ctrl+K` paleta (ações, visões, agentes, macros, busca difusa)
- Chat Charles (`@agente texto`, `/parar`, `/plano`, etc. — **só propõe**, botão Confirmar)
- Selo sistema/edição, modo dropdown (exige PIN para Missão), ao vivo, relógio, Bloquear

### 8.3 Componentes (50+ em `js/componentes/`)
**Principais:** `agentes.js`, `arvore-marcada.js`, `busca.js`, `chat.js`, `chamar-agente.js`, `checklist.js`, `diff.js`, `editor.js`, `git.js`, `grafo-codigo.js`, `kanban-missoes.js`, `passos.js`, `plano.js`, `precedentes.js`, `relatorio-entrega.js`, `terminal.js`, `tarefas.js`, `verificacoes.js`

### 8.4 Pendências Identificáveis no Código
| Pendência | Local | Impacto |
|-----------|-------|---------|
| `make smoke` nunca rodou | `scripts/dev/smoke.cjs` testa V2 | V3 não validada no navegador |
| Responsividade < 1200px | `shell.css` `@media (max-width: 1199px)` | Compacta para 2 colunas, mas não testada |
| Electron 3 monitores | `app/main.js` + preload | Edição automática não validada |
| Componentes sem backend | `cluster3d.js` (Three.js), `globo.js` | Precisam dados de sondas/Prometheus reais |
| Rotas sem interface | `/api/v1/nemotron/*` | Endpoints existem, UI chat integrada na barra |
| Interface sem endpoint | `cartao-pedido.js` | Usa decisões existentes |

### 8.5 Testes Visuais
- **Node tests** — 110 passed (`app/test/*.test.js`, `tests/web/*.test.mjs`) — regras puras do front (atalhos, layout, store)
- **Playwright smoke** — `scripts/dev/smoke.cjs` (Chromium, testa V2 hub completo)
- **V3 smoke** — **Não existe** (bloqueado por hardware)

---

## 9. NEXO E AUTORREGENERAÇÃO

### 9.1 NEXO (Framework Missões Estruturadas)
**Entidades (10):** `Alternative`, `Hypothesis`, `TaskNexo`, `Experiment`, `Evidence`, `DecisionNexo`, `CapsuleManifest`, `RetrospectPoint`, `ArtifactReference`, `ExternalReference`
**Migrações:** 022 (entidades), 023 (cápsulas + decisões)
**Funcionalidades:**
- Alternativas com ramificação (`parent_alternativa_id`), escolha/descarte
- Hipóteses com classificação (hypothesis/estimate/observation), origem (user/model/tool), validação
- Tarefas com dependências, prioridades, critérios de conclusão
- Experimentos com pré-condições, critério aprovação, resultado + evidências
- Evidências com checksum SHA-256, método verificação
- Decisões com justificativa, evidências, condições de revisita
- **Cápsulas de continuidade** — Export/import atômico, JSON canônico, checksum SHA-256, detecção órfãos + ciclos (DFS)
- **Ponto de retomada determinístico** — `RetrospectPoint.gerar()` sem IA

**Integração com Core:** Entidades definidas em `domain/nexo.py`, migrações aplicadas, **mas não há `NexoService` no Application nem rotas na API** — permanece como preparação (`nexo-preparacao/`).

### 9.2 Autorregeneração Supervisionada
**Entidades (10):** `Incidente`, `Diagnostico`, `Reproducao`, `CorrecaoCandidata`, `ResultadoTestes`, `Revisao`, `Aprovacao`, `Aplicacao`, `Verificacao`, `Recuperacao`
**Migrações:** 019 (incidentes), 020 (ciclo), 021 (deploy + recovery)
**Ciclo completo:** Detecção → Classificação → Reprodução → Correção → Testes → Revisão → Aprovação (hash exato + PIN) → Deploy atômico → Verificação → Recuperação
**SoD (Separation of Duties) rigoroso:**
- Autor (LLM) ≠ Revisor (LLM independente + validadores) ≠ Aprovador (humano + PIN) ≠ DeployManager (server-side) ≠ RecoveryAgent (standalone)
**RecoveryAgent standalone** — Python fora do processo principal, contador persistido, parada definitiva após 3 falhas + escalação humana (cenário F = escala imediata)
**Feature flags:** `auto_regeneration.enabled=false` default, `test_mode`, `kill_switch`, `self_evolution` com gates (aprovação dupla, deploy canário, janela 1h)

**Integração com Core:** Entidades em `domain/autorregeneracao.py`, migrações aplicadas, **mas não há serviço de detecção automática nem orquestrador do ciclo** — estrutura pronta, execução pendente.

### 9.3 Grau de Integração
| Sistema | Entidades | Migrações | Service App | API Routes | Integrado ao Core |
|---------|-----------|-----------|-------------|------------|-------------------|
| NEXO | ✅ 10 | ✅ 2 (022-023) | ❌ Não | ❌ Não | **Não** (só preparação) |
| Autorregeneração | ✅ 10 | ✅ 3 (019-021) | ❌ Não | ❌ Não | **Parcial** (entidades + flags no config) |

---

## 10. SEGURANÇA

### 10.1 Proteções Existentes
| Camada | Implementação | Arquivo/Config |
|--------|---------------|----------------|
| **Rede** | ufw deny default, allow LAN, rate limit SSH, portas internas 127.0.0.1 | `deploy/common/`, `deploy/backend/ufw` |
| **Transporte** | HTTPS everywhere (Caddy, ACME interno), HSTS, cert raiz via SSH | `deploy/backend/Caddyfile`, `scripts/install-ca.sh` |
| **Sonda** | HMAC-SHA256 request + response, nonce anti-replay, clock skew ±30s | `sonda/charles_sonda.py`, `infrastructure/sondas.py` |
| **OS** | SSH key-only, fail2ban progressivo, unattended-upgrades, sysctl hardening, Bluetooth off | `deploy/common/` |
| **Serviços** | 1 usuário/função, systemd sandbox (notas 0.7–4.6), containers rootless/ro/cap_drop | `deploy/backend/*.service`, `deploy/storage/compose.yaml` |
| **App** | Argon2id (OWASP), TOTP (replay protection), sessões server-side, escopos, rate limit, CSRF, bloqueio inatividade server-side | `infrastructure/security.py`, `application/auth.py`, `api/middleware.py` |
| **Missões** | Aprovar plano/reverter = PIN, reverter guarda refs, aceitar não faz merge, tarefa modelo fixo | `application/missoes.py`, `domain/missoes.py` |
| **Decisões** | PIN a cada decisão, irreversível nunca auto-aprovado, primeiro decide vence (409) | `application/agentes.py`, `domain/agentes.py` |
| **Auditoria** | Todas ações sensíveis, SHA-256 token no banco, imutável | `infrastructure/repositories.py` |

### 10.2 Pontos para Investigação Posterior
| Item | Risco | Local |
|------|-------|-------|
| Cliente NIM sem circuit breaker / backoff / 429 handling | Falha em cascata sob quota excedida | `infrastructure/nemotron_client.py` |
| `RuntimeTmux` executa `claude` como usuário `charles` (permissões amplas) | Superfície de ataque se agente comprometido | `infrastructure/runtime_tmux.py` |
| Sonda expõe conexões TCP na LAN (sem criptografia, só HMAC) | ADR-06 aceita risco, mas vale revisar | `sonda/charles_sonda.py:66` |
| Tokens MCP têm `agentes:read`, `missoes:read` — vazamento de estado | Se token comprometido, expõe planos/missões | `application/auth.py:PAINEL_SCOPES` |
| `charles-secret` arquivos no disco — permissão 0600? | Verificar no bootstrap | `deploy/backend/charles-secret.sh` |
| RecoveryAgent standalone — como é invocado? | Fora do processo principal, precisa systemd/timer | `domain/autorregeneracao.py` (não há invocador) |

---

## 11. INFRAESTRUTURA

### 11.1 Hardware e Topologia Atual
| Máquina | Hardware | Papel | Status |
|---------|----------|-------|--------|
| **Principal** | Dell T110 II (8-32 GB) + SSD 240 GB + HDD 4 TB | Core, painel, Claude, Prometheus, backup, agentes, editor | **Documentado, não validado** |
| **Pi Display** | Raspberry Pi 3B (1 GB) + monitor | Chromium kiosk (painel) | **Documentado, não validado** |
| **Pi Sentinela** | Raspberry Pi 3B (1 GB) | Vigia principal, avisa Telegram | **Documentado, não validado** |

### 11.2 Serviços systemd (deploy/backend/*.service + deploy/sentinela/*.service + deploy/storage/*.service)
- `charles-core` — API FastAPI (uvicorn, usuário `charles-core`)
- `charles-claude` — Sessão tmux persistente (usuário `charles`)
- `charles-ttyd` — Terminal web (usuário `charles`)
- `charles-sonda` — Monitoramento nó (usuário `charles-sonda`)
- `charles-sentinela` — Vigia externa (usuário `charles-sentinela`)
- `charles-db-backup` — Backup SQLite (timer diário)
- `charles-geoip` — Atualiza bases MaxMind (timer semanal)
- `charles-rpi-metrics` — node_exporter no Pi (comum)
- `prometheus` + `blackbox` — Docker Compose no storage

### 11.3 Monitoramento e Alertas
- **Prometheus** — Métricas (node_exporter, sonda, blackbox), regras em `deploy/storage/rules/`
- **Blackbox** — Probes HTTP/DNS/ICMP (roteador, lá fora, DNS)
- **Sonda** — Conexões TCP, fail2ban bans, Claude process
- **Sentinela** — Polling `/healthz` 60s, 3 falhas = Telegram, teste roteador
- **Telegram** — Crítico/Atenção/Resolvido/Segurança/Resumo manhã (quiet hours 23-07)

### 11.4 Backup
- **SQLite** — `charles-db-backup.service` + timer (rsync para HDD + cópia externa manual)
- **Volumes** — SSD (sistema), SSD (dados), HDD (backup), SD (sentinela)
- **Restic** — Configurado para cópia externa (não validado)

### 11.5 Documentação vs Implementação
| Item | Documentado | Implementado | Gap |
|------|-------------|--------------|-----|
| Bootstrap principal | ✅ `PRINCIPAL.md`, `bootstrap.sh principal` | ✅ Scripts completos | Hardware não testado |
| Bootstrap display | ✅ `display.sh`, kiosk Chromium | ✅ systemd + xinitrc | Hardware não testado |
| Bootstrap sentinela | ✅ `sentinela.sh`, systemd | ✅ Script completo | Hardware não testado |
| Bootstrap storage | ✅ `storage.sh`, Docker Compose | ✅ Prometheus + blackbox | Hardware não testado |
| Atualização GeoIP | ✅ `update-geoip.sh` + timer | ✅ Script + systemd timer | Não testado |
| Hardening OS | ✅ `common.sh`, sysctl, fail2ban | ✅ Arquivos deploy/common | Não validado em hardware |

---

## 12. DEPENDÊNCIAS

### 12.1 Core (requirements.lock — 89 pacotes)
**Principais runtime:**
| Pacote | Versão | Uso |
|--------|--------|-----|
| `fastapi` | 0.165.0 | API framework |
| `uvicorn` | 0.54.0 | ASGI server |
| `httpx` | 0.28.1 | HTTP client (Prometheus, sondas, Telegram, NIM) |
| `argon2-cffi` | 25.1.0 | Password/PIN hashing |
| `pydantic` | 2.14.4 | Validação, settings |
| `sqlite3` | (stdlib) | Banco |
| `aiofiles` | 25.1.0 | Async file I/O |
| `click` | 8.5.1 | CLI (charles-admin) |
| `rich` | 14.3.4 | CLI output |
| `pyyaml` | 6.0.4 | Config TOML/YAML |
| `python-multipart` | 0.0.34 | Form data |
| `python-jose` / `PyJWT` | 2.15.1 | JWT tokens |
| `maxminddb` | 3.3.0 | GeoIP |
| `prometheus-client` | (via `prometheus` extra) | Métricas |

**Dev/Qualidade:** `ruff` 0.17.6, `mypy` 2.4.1, `pytest` 9.2.0, `pytest-asyncio` 1.5.0, `shellcheck-py` 0.11.0

### 12.2 MCP (requirements.lock — 89 pacotes, separado)
Mesmo stack base + `mcp` 2.3.0, `mcp-types` 2.3.0, `grpcio` 1.85.4, `protobuf` 7.36.2

### 12.3 Lock Files e Hashes
- Gerados via `uv pip compile --universal --python-version 3.11 --generate-hashes`
- Suporta ARM64 (Pi) + x86_64 (T110, dev)
- **Problema conhecido:** `requirements.lock` inclui `-e git+https://github.com/MachineXPC/charles-v3.0.git...` — **incompatível com `--require-hashes`** (pip falha). O `Makefile` usa `--require-hashes` mas o lock tem git refs. **Workaround atual:** instalar sem `--require-hashes` ou regenerar lock sem git refs.

### 12.4 Inconsistências Potenciais
| Item | Evidência | Risco |
|------|-----------|-------|
| Git refs no lock | Linhas 13-14 em `core/requirements.lock` | `make dev` falha com `--require-hashes` |
| Versões duplicadas | `httpx` 0.28.1 (core) vs 0.28.1 (mcp) — OK | Baixo |
| `uv` no lock | `uv==0.13.10` em requirements.lock | Ferramenta de build no runtime? |

---

## 13. TESTES

### 13.1 Cobertura Aparente (por contagem de arquivos de teste)
| Módulo | Arquivos de Teste | Linhas (aprox) | Foco |
|--------|-------------------|----------------|------|
| Agentes | `test_agentes.py` (22KB), `test_decisoes_painel.py`, `test_controle.py` | ~40KB | Estados, decisões, PARAR, modos, hooks |
| Missões | `test_missoes.py` (17KB), `test_maestro.py` (17KB) | ~35KB | Estados, transições, coleira, orçamento, dependências |
| Nemotron | `test_nemotron.py` (9KB), `test_nemotron_client.py` (11KB), `test_nemotron_manager.py` (4KB), `test_modelos_nemotron.py` | ~27KB | Cliente, executor, service, manager, validação |
| Autorregeneração | `test_autorregeneracao.py` (8KB) | ~8KB | Entidades, contadores, status |
| NEXO | `test_nexo.py` (14KB) | ~14KB | Entidades, cápsulas, validação cruzada, checkpoint |
| Auth | `test_auth.py` (11KB), `test_totp_concurrency.py` | ~15KB | Login, 2FA, PIN, sessões, rate limit, concorrência |
| API | `test_api.py` (6KB), `test_web.py` (4KB) | ~10KB | Rotas, auth, CORS, CSP |
| Domain | `test_domain.py` (7KB), `test_regras.py`, `test_travas.py`, `test_verificacoes.py` | ~25KB | Regras, travas, verificações, classificação risco |
| Workspace | `test_workspace.py` (23KB), `test_tasks_projects.py` | ~30KB | Projetos, tarefas, registros, atividade |
| Infra | `test_services.py`, `test_internet.py`, `test_migrations.py`, `test_git.py` | ~30KB | Systemd, internet, migrações, Git |
| Frontend | `app/test/*.test.js` (110 testes Node) | — | Store, atalhos, layout, componentes puros |

### 13.2 Validações Pendentes (Não Cobertas por Testes Automatizados)
| Validação | Tipo | Bloqueador |
|-----------|------|------------|
| `make smoke` (V3 no Chromium) | E2E visual + funcional | Hardware T110 / Chromium |
| `RuntimeTmux` + Claude Code real | Integração agente | Hardware + Claude Code instalado |
| Nemotron real (NIM API) | Integração LLM | API Key + quota |
| Electron 3 monitores | App desktop | 3 monitores físicos |
| RSS Core (R12) | Performance | Hardware + carga real |
| Sonda + Prometheus em cluster | Integração monitoramento | 3 nós físicos |
| Sentinela aviso Telegram | Integração externa | Telegram bot + chat_id |
| Backup restore | Disaster recovery | HDD externo |
| Autorregeneração ciclo completo | E2E auto-healing | Incidente real ou injetado |

### 13.3 Qualidade de Código
- **Lint (ruff):** ✅ All checks passed (config estrita, ignores documentados)
- **Format (ruff):** ✅ Format check passed
- **Typecheck (mypy strict):** ✅ Success (strict=true, warn_unreachable=true)
- **ShellCheck:** ✅ All passed (scripts bash/sh)
- **CI (`make check`):** ✅ Verde (sem Docker)

---

## 14. PROBLEMAS ENCONTRADOS

### P0 — Risco Crítico / Bloqueio Estrutural
| ID | Identificação | Arquivo/Localização | Evidência | Impacto | Confiança | Fase Recomendada |
|----|---------------|---------------------|-----------|---------|-----------|------------------|
| P0-1 | **Nemotron real não testável** | `infrastructure/nemotron_client.py`, `bootstrap.py:451-461` | Falta `charles-secret nemotron-api-key`; `RuntimeTmux` não validado | IA orquestradora não funciona em produção | Alta | Fase 1 (hardware + secrets) |
| P0-2 | **`make smoke` nunca rodou (V3)** | `scripts/dev/smoke.cjs` testa V2 | V3 só existe no código; zero validação navegador | Interface V3 pode ter JS errors, CSP breaks, layout quebrado | Alta | Fase 1 (hardware) |
| P0-3 | **Requirements.lock incompatível com `--require-hashes`** | `core/requirements.lock:13-14`, `mcp/requirements.lock` | Git refs no lock → `pip install --require-hashes` falha | `make dev` quebrado para novos ambientes | Alta | Fase 0 (imediato) |
| P0-4 | **Autorregeneração sem orquestrador** | `domain/autorregeneracao.py` (entidades), sem `application/autorregeneracao.py` | Ciclo completo definido mas nada o executa | Auto-healing não opera | Alta | Fase 2 |

### P1 — Problema Importante
| ID | Identificação | Arquivo/Localização | Evidência | Impacto | Confiança | Fase Recomendada |
|----|---------------|---------------------|-----------|---------|-----------|------------------|
| P1-1 | **Cliente NIM sem resiliência** | `infrastructure/nemotron_client.py:128-180` | Sem 429 handling, Retry-After, backoff, circuit breaker | Falha em cascata sob quota/rate limit | Alta | Fase 1 |
| P1-2 | **NEXO não integrado ao Core** | `domain/nexo.py`, `nexo-preparacao/` | Entidades + migrações OK, mas sem Service/API | Framework missões estruturadas inutilizado | Média | Fase 2 |
| P1-3 | **RuntimeTmux não validado** | `infrastructure/runtime_tmux.py`, `bootstrap.py:580` | `executor_prefixo` configura, mas `claude` nunca executado | Agentes reais não iniciam; Oficina/Missão não funcionam | Alta | Fase 1 (hardware) |
| P1-4 | **Electron 3 monitores não validado** | `app/main.js`, `app/preload.js` | Edição automática por monitores não testada | Experiência multi-monitor não garantida | Média | Fase 1 (hardware) |
| P1-5 | **Hook agentes acoplado a Claude Code** | `scripts/agentes/charles_hook.py` | `_is_claude()`, `permission_mode`, eventos específicos | Migração para Nemotron requer refator do hook | Alta | Fase 2 |

### P2 — Melhoria Necessária
| ID | Identificação | Arquivo/Localização | Evidência | Impacto | Confiança | Fase Recomendada |
|----|---------------|---------------------|-----------|---------|-----------|------------------|
| P2-1 | **Planner/Executor/Reviewer não são classes separadas** | `application/nemotron_manager.py:503-515` | `NemotronManager` instancia 3x `NemotronService` com ferramentas filtradas | Menos clareza, harder to test roles independently | Média | Fase 2 |
| P2-2 | **Streaming Nemotron não testado E2E** | `infrastructure/nemotron_client.py:182-239`, `application/nemotron.py:772-912` | Código existe, mas `make smoke` não roda | Chunks podem quebrar UI, parsing SSE frágil | Média | Fase 1 |
| P2-3 | **RecoveryAgent standalone não invocado** | `domain/autorregeneracao.py:568-622` | Entidade existe, mas sem systemd unit / timer / trigger | Recuperação automática não funciona | Média | Fase 2 |
| P2-4 | **Design tokens CSS duplicados em componentes** | `css/charles.css` vs `css/tokens.css` | Variáveis CSS definidas mas alguns componentes usam valores hardcoded | Manutenção de tema difícil | Baixa | Fase 3 |
| P2-5 | **Falta testes de contrato API Nemotron** | `test_nemotron_client.py` testa cliente, não contrato NIM | Mudança na API NIM quebra silenciosamente | Detecção tardia de breaking changes | Média | Fase 2 |

### P3 — Melhoria Futura
| ID | Identificação | Arquivo/Localização | Evidência | Impacto | Confiança | Fase Recomendada |
|----|---------------|---------------------|-----------|---------|-----------|------------------|
| P3-1 | **MCP tools não expostas via Nemotron** | `mcp/src/charles_mcp/server.py` vs `application/nemotron.py` | Ferramentas MCP duplicam lógica do Executor | Duplicação de código, surface de manutenção | Baixa | Fase 3 |
| P3-2 | **Documentação desatualizada (Claude-centric)** | `docs/AGENTES.md`, `docs/ARCHITECTURE.md` | Referenciam Claude Code como runtime principal | Onboarding confuso pós-migração Nemotron | Baixa | Fase 2 |
| P3-3 | **Falta métricas de uso Nemotron (tokens, latência, custo)** | `application/nemotron.py`, `domain/uso.py` | `Orcamento` existe mas não rastreia tokens API | Custo imprevisível em produção | Baixa | Fase 3 |
| P3-4 | **Cápsulas NEXO não têm UI** | `web/js/componentes/` — sem componente cápsula | Export/import só via API/CLI | Usuário não consegue fazer backup de missão estruturada | Baixa | Fase 3 |

---

## 15. DUPLICAÇÕES E FUNCIONALIDADES PARCIALMENTE INTEGRADAS

### 15.1 Duplicações Identificadas
| Funcionalidade | Onde Existe (1) | Onde Existe (2) | Status |
|----------------|-----------------|-----------------|--------|
| **Execução de ferramentas** | `NemotronExecutor._executar_ferramenta_paleta` | `mcp/src/charles_mcp/server.py` (MCP tools) | Duplicação lógica |
| **Busca arquivos** | `infrastructure/busca_arquivos.py` (Rg/Python/Demo) | `mcp/server.py` (tool `buscar_arquivos`) | Duplicação |
| **Git diff/operações** | `infrastructure/git_cli.py` + `application/revisao.py` | `mcp/server.py` (tools git) | Duplicação |
| **Classificação risco** | `domain/agentes.py:classificar_risco` | `mcp/server.py` (tool `classificar_risco`) | Duplicação |
| **Agentes (iniciar/pausar)** | `OficinaService` + `ControleService` | `NemotronExecutor._coordenar_agentes` | Sobreposição intencional (Nemotron usa serviços) |

### 15.2 Funcionalidades Parcialmente Integradas
| Funcionalidade | Estado | O Que Falta |
|----------------|--------|-------------|
| **Nemotron Planner/Executor/Reviewer** | Instâncias de serviço com ferramentas filtradas | Classes separadas, testes de papel, prompts especializados |
| **NEXO** | Entidades + migrações + validação | `NexoService`, API routes, UI componentes, integração Missões |
| **Autorregeneração** | Entidades + migrações + flags | Orquestrador ciclo, detectores (auditoria, métricas, ferramentas), RecoveryAgent systemd |
| **Cabine V3** | Manifestos + componentes | Validação visual (smoke), responsividade, integração Nemotron chat |
| **Oficina V3** | Manifestos + componentes | Editor real (code-server), terminais reais (ttyd), validação visual |
| **Missão V3** | Manifestos + componentes | Kanban drag-drop, Gantt interativo, validação visual |
| **Electron App** | Hub + satélites + preload | 3 monitores auto-edição, CSP, auto-update, code-signing |

---

## 16. PLANO RECOMENDADO (Próximas Fases)

### Fase 1 — Validação em Hardware Real (Bloqueadores P0/P1)
1. **Provisionar T110 II** — Instalar Debian, rodar `bootstrap.sh principal --install-claude --install-editor`
2. **Configurar secrets** — `charles-secret nemotron-api-key`, `telegram-bot-token`, `sonda-key`, `prometheus-password`
3. **Rodar `make dev`** — Corrigir `requirements.lock` (remover git refs ou instalar sem `--require-hashes`)
4. **Executar `make demo`** — Validar modo demo no hardware (já funciona no dev)
5. **Executar `make smoke`** — **Crítico:** Validar V3 no Chromium (login, 3 sistemas, 2 edições, PARAR, chat, paleta)
6. **Validar `RuntimeTmux`** — Iniciar agente real via Oficina, confirmar worktree/tmux/Claude Code
7. **Testar Nemotron real** — `charles-admin nemotron-test` (criar comando) ou via UI chat
8. **Validar Electron** — Build + rodar em 3 monitores (ou simular)

### Fase 2 — Integração Nemotron + Multiagente (P1/P2)
1. **Refatorar `NemotronManager`** — Classes `PlannerService`, `ExecutorService`, `ReviewerService` separadas
2. **Adicionar resiliência ao cliente NIM** — 429 handling, Retry-After, backoff exponencial, circuit breaker
3. **Integrar NEXO ao Core** — `NexoService` + API routes + UI (cápsulas, checkpoint, alternativas)
4. **Migrar hook agentes** — Remover dependência Claude Code, usar eventos genéricos + aprovação server-side
5. **Implementar orquestrador autorregeneração** — Detecção (auditoria/métricas) → ciclo completo
6. **Deploy RecoveryAgent** — systemd unit + timer, integração com `Recuperacao` entity

### Fase 3 — Polimento e Produção (P2/P3)
1. **MCP → Nemotron** — Expor ferramentas MCP via `NemotronService`, descontinuar servidor MCP separado
2. **Documentação Nemotron-centric** — Reescrever `AGENTES.md`, `ARCHITECTURE.md`, `README.md`
3. **Métricas de custo Nemotron** — Tokens, latência, $/request em `domain/uso.py` + dashboard
4. **UI Cápsulas NEXO** — Componente export/import no Missão/Cabine
5. **Code signing Electron** — `electron-builder` + notarização / AppImage assinado
6. **Load testing** — RSS Core (R12), concorrência agentes, throughput Nemotron

### Fase 4 — Operação Contínua
1. **Monitoring completo** — SLOs, alertas, runbooks (já em `OPERATIONS.md`)
2. **Backup/restore testado** — Restic + cópia externa validada
3. **Atualizações automáticas** — `unattended-upgrades` + `charles-core` restart strategy
4. **Rotação de segredos** — Procedimento `charles-secret` rotation

---

## 17. LIMITAÇÕES DA ANÁLISE

| Limitação | O Que Não Pôde Ser Confirmado |
|-----------|-------------------------------|
| **Hardware real** | T110 II, Pi Display, Pi Sentinela nunca ligados com Charles V3 |
| **Nemotron API** | Sem API key, sem quota, sem latência real, sem streaming E2E |
| **Claude Code runtime** | `RuntimeTmux` + worktree + hook nunca executados em produção |
| **Electron 3 monitores** | Edição automática, CSP, preload, IPC não validados |
| **Cluster monitoramento** | Prometheus + sondas + blackbox em 3 nós físicos |
| **Sentinela Telegram** | Aviso real, fila sem internet, roteador falhando |
| **Backup/restore** | Restic + HDD externo + restore do SQLite |
| **Autorregeneração ciclo** | Incidente real injetado → recuperação completa |
| **Performance (R12)** | RSS base, 16 SSE + 3 agentes, CPU/RAM sob carga |
| **Segurança penetração** | ufw, fail2ban, sandbox, HMAC sonda sob ataque real |

---

## 18. INTEGRIDADE FINAL

### Estado do Git Antes da Análise
- Branch: `master`
- HEAD: `2412f0c`
- Working tree: Clean (sem modificações staged/unstaged)
- Untracked: `.dev/`, `.venv/` (artefatos de demo)

### Estado do Git Após a Análise
- **Nenhum arquivo do projeto modificado** (conforme regra absoluta)
- **Único arquivo novo:** `docs/auditorias/FASE-0-INVENTARIO-BASELINE.md` (este relatório)
- Working tree: Clean + 1 novo arquivo na pasta autorizada

### Confirmações
✅ **Nenhuma implementação realizada** — Análise estática e investigativa apenas  
✅ **Nenhuma refatoração** — Código preservado integralmente  
✅ **Nenhuma correção de arquivos** — Problemas apenas documentados  
✅ **Nenhuma migração de código** — Estrutura mantida  
✅ **Nenhuma publicação de alterações** — Git inalterado  
✅ **Alterações locais preservadas** — `.dev/`, `.venv/` intactos  
✅ **Nenhum segredo exposto** — Credenciais não lidas nem exibidas  
✅ **Nenhum teste destrutivo executado** — Apenas leitura de código e configuração  

---

*Fim do Relatório FASE 0 — Inventário Baseline do Charles V3*