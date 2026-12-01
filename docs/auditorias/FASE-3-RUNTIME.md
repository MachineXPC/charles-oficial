# FASE 3 — RUNTIME NEMOTRON NATIVO: Relatório de Auditoria e Implementação

*Gerado em: 2026-12-01*

---

## 1. AUDITORIA PRELIMINAR DA FASE 2

### 1.1 Estado Real do Git (Baseline Fase 3)

| Item | Valor |
|------|-------|
| Branch | `master` |
| HEAD | `2412f0c` (Merge pull request #1) |
| Working tree | **Modificado** (10 arquivos modificados da Fase 1 + 8 novos da Fase 2) |
| Untracked | `core/src/charles_core/application/{executor,orquestrador,planner,reviewer}.py`, `core/src/charles_core/domain/multiagente.py`, `core/src/charles_core/infrastructure/{multiagente.py,migrations/024_multiagente.sql}`, `docs/arquitetura/`, `docs/auditorias/` |

**Divergência documental resolvida**: O relatório da Fase 0 afirmava "working tree clean" mas a Fase 2 adicionou 8 arquivos novos não commitados + modificou 10 arquivos da Fase 1. O estado real é: **working tree com modificações unstaged + arquivos novos não rastreados**.

### 1.2 Confirmação da Implementação Multiagente (Fase 2)

| Componente | Arquivo | Status | Integrado no Bootstrap |
|------------|---------|--------|------------------------|
| Domain Entities | `domain/multiagente.py` | ✅ 425 linhas | — |
| PlannerService | `application/planner.py` | ✅ 285 linhas | ✅ `build_planner_service` |
| ExecutorService | `application/executor.py` | ✅ 249 linhas | ✅ `build_executor_service` |
| ReviewerService | `application/reviewer.py` | ✅ 364 linhas | ✅ `build_reviewer_service` |
| MultiAgentOrchestrator | `application/orquestrador.py` | ✅ 854 linhas | ✅ `build_orquestrador` |
| SqliteMultiagenteRepository | `infrastructure/multiagente.py` | ✅ 631 linhas | ✅ `build_multiagente_repo` |
| Migração 024 | `infrastructure/migrations/024_multiagente.sql` | ✅ 6 tabelas | Aplicada em `db.initialize()` |
| API Endpoints | `api/nemotron.py` (`/orquestrador/*`) | ✅ 7 endpoints | Registrados no router |

**Verificação**: Todas as classes são instanciadas no `build_container()` e injetadas no `Container`. O `MultiAgentOrchestrator` recebe `PlannerService`, `ExecutorService`, `ReviewerService`, `MissoesRepository`, `MultiagenteRepository`, `AuditLog`, `Clock`, `Barramento`, `LimitesOrquestrador`.

### 1.3 Cobertura Real de Testes da Fase 2

**Testes existentes (690 passed, 2 skipped)**: Cobrem código anterior (Fase 0/1). **NÃO EXISTEM** testes comportamentais para:
- ❌ `PlannerService.planejar()` / `refinar_plano()`
- ❌ `ExecutorService.executar_tarefa()` / `continuar_execucao()`
- ❌ `ReviewerService.revisar()` / validação de aprovação
- ❌ `MultiAgentOrchestrator.processar_objetivo()` / ciclo completo
- ❌ `MultiAgentOrchestrator.aprovar_plano()` / `rejeitar_plano()` / `cancelar_plano()`
- ❌ `MultiAgentOrchestrator.recuperar_planos_interrompidos()`
- ❌ `SqliteMultiagenteRepository` (CRUD, histórico, recuperação)
- ❌ Aprovação humana (PIN) no fluxo multiagente
- ❌ Recuperação pós-restart com operações externas
- ❌ Concorrência (semáforo `max_tarefas_simultaneas`)
- ❌ Transições de estado inválidas
- ❌ Timeout de tarefa/missão

**Ação necessária**: Criar testes comportamentais **ANTES** de integrar o RuntimeNemotron.

### 1.4 Diagnóstico do ReviewerService

**Validação atual** (`_parse_resposta_reviewer`):
- ✅ Exige JSON válido com campo `decisao` ∈ {aprovado, reprovado, inconclusivo}
- ✅ Aprovação exige `justificativa` ≥ 20 chars
- ✅ Aprovação exige `criterios_avaliados` não vazio
- ✅ Verifica se `len(criterios_avaliados) >= len(criterios_aceitacao)` (apenas warning)
- ❌ **NÃO verifica** se evidências contradizem a aprovação
- ❌ **NÃO verifica** se justificativa é genérica (ex.: "tudo ok", "parece bom")
- ❌ **NÃO verifica** se critérios avaliados correspondem aos critérios definidos

**Testes negativos necessários**:
1. Modelo afirma critério atendido sem evidência
2. Justificativa genérica ("aprovado", "tudo certo", "conforme")
3. Critérios incompletos (menos que definidos)
4. Evidências que contradizem o resultado (ex.: teste falhou mas aprova)
5. Aprovação apesar de inconsistências detectadas

### 1.5 Diagnóstico da Recuperação Pós-Restart

**Implementação atual** (`recuperar_planos_interrompidos`):
- ✅ Busca planos em estados ativos (EXECUTANDO, EM_REVISAO, VALIDANDO, AGUARDANDO_APROVACAO, APROVADO)
- ✅ Marca execuções `EM_ANDAMENTO` → `CANCELADA`
- ✅ Tarefas executor → `FALHOU` (requer revisão humana)
- ✅ Tarefas planner → `OCIOSO` (podem retomar)
- ✅ Re-inicia orquestração para planos `EXECUTANDO`

**Problemas identificados**:
1. **FIXME hardcoded**: `missao_id=0` em `_executar_executor_tarefa` (linha 531) e `missao_id=0` em `_obter_ou_criar_tarefa_reviewer` (linha 690)
2. **FIXME hardcoded**: `missao_id=0` na criação de tarefa reviewer (linha 690)
3. **Falta verificação de efeitos externos**: Se uma execução já chamou `executar_ferramenta` ou `coordenar_agentes` com efeitos colaterais, a recuperação não detecta isso
4. **Não há idempotência**: Re-executar uma tarefa que já completou efeitos externos pode duplicar operações
5. **Aprovação humana perdida**: Se tarefa estava `AGUARDANDO_APROVACAO`, o estado é mantido mas não há notificação

**Critério de segurança**: **Não permitir repetição cega** de execuções com efeitos externos desconhecidos. Aguardar intervenção humana quando incerto.

### 1.6 Decisão de Continuidade

**Problemas críticos encontrados**: 
- FIXMEs no orquestrador (missao_id hardcoded)
- Ausência total de testes comportamentais
- Reviewer validação incompleta
- Recuperação sem verificação de efeitos externos

**Ação**: Corrigir FIXMEs, criar testes de regressão, documentar limitações, **depois** implementar RuntimeNemotron.

---

## 2. MAPA DE DEPENDÊNCIAS DO RUNTIME ATUAL

### 2.1 Arquitetura de Execução Atual

```
┌─────────────────────────────────────────────────────────────────┐
│                      CHARLES CORE                                │
├─────────────────────────────────────────────────────────────────┤
│  API Routes (/api/v1/nemotron/*)                                │
│       │                                                         │
│       ▼                                                         │
│  Application Services                                           │
│  ├── OficinaService ──► RuntimeAgentes (Protocol)              │
│  ├── MissoesService ──► RuntimeAgentes (Protocol)              │
│  ├── ControleService ──► RuntimeAgentes (Protocol)             │
│  ├── AgentesService                                             │
│  ├── NemotronService / NemotronManager                         │
│  └── MultiAgentOrchestrator (NOVO - Fase 2)                    │
│       │                                                         │
│       ▼                                                         │
│  Infrastructure Implementations                                │
│  ├── RuntimeTmux (tmux + Claude Code) ← **DEPENDÊNCIA LEGADA** │
│  ├── RuntimeFalso (demo)                                       │
│  ├── SemRuntime (sem prefixo)                                  │
│  └── SqliteMultiagenteRepository (NOVO - Fase 2)               │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 Contratos de Runtime (`RuntimeAgentes` Protocol)

```python
class RuntimeAgentes(Protocol):
    @property
    def disponivel(self) -> bool: ...
    def interromper(self, agente: str) -> bool: ...      # Esc
    def encerrar(self, agente: str) -> bool: ...         # C-c + kill-session
    def iniciar(self, pedido: PedidoInicio, worktree: str) -> None: ...
    def enviar_texto(self, agente: str, texto: str) -> bool: ...
    def sessoes(self) -> list[str]: ...
    def continuar(self, pedido: PedidoInicio, worktree: str) -> None: ...
    def descartar(self, repo: str, branch: str, worktree: str, guardar_em: str) -> bool: ...
```

### 2.3 Integração Necessária com Novo Orquestrador

O `RuntimeNemotron` **NÃO** deve implementar `RuntimeAgentes` (que é para agentes tmux/Claude). Deve ser um **novo componente** que:

1. **Recebe objetivos** → cria missão/plano → aciona `MultiAgentOrchestrator`
2. **Gerencia ciclo de vida** da execução multiagente (não de sessões tmux)
3. **Estados próprios**: CRIADO, PLANEJANDO, AGUARDANDO_APROVACAO, EXECUTANDO, PAUSADO, EM_REVISAO, RETOMANDO, CANCELANDO, CANCELADO, CONCLUIDO, FALHOU
4. **Persiste** no `MultiagenteRepository` (já existe)
5. **Integra** com `ControleService` para PARAR/pausar/retomar
6. **Publica eventos** no `Barramento` existente

---

## 3. DECISÕES ARQUITETURAIS PARA FASE 3

### 3.1 RuntimeNemotron NÃO substitui RuntimeTmux diretamente

- `RuntimeAgentes` protocol continua existindo para compatibilidade (Oficina, Missões usam worktrees/tmux)
- `RuntimeNemotron` é **nova abstração** para execução nativa multiagente
- Dois caminhos coexistem temporariamente:
  - **Caminho legado**: Oficina → RuntimeTmux → tmux + Claude Code (agentes clássicos)
  - **Caminho nativo**: API `/orquestrador/*` → MultiAgentOrchestrator → Nemotron (agentes especializados)
- Migração gradual: novas missões usam nativo; agentes clássicos mantidos para compatibilidade

### 3.2 NemotronManager → Legacy Adapter

- `NemotronManager` mantido para compatibilidade (endpoints `/manager/*`)
- Novo código usa `MultiAgentOrchestrator` diretamente
- `NemotronManager` pode ser refatorado como adapter futuramente

### 3.3 Persistência Unificada

- `MultiagenteRepository` já existe (Migração 024)
- **Não criar banco paralelo**
- `RuntimeNemotron` usa as mesmas tabelas: `multiagente_planos`, `multiagente_tarefas`, `multiagente_execucoes`, `multiagente_revisoes`, `multiagente_historico`, `multiagente_limites`

### 3.4 Controle PARAR

- `ControleService` já existe e controla agentes tmux
- `RuntimeNemotron` deve **integrar-se** ao `ControleService`:
  - Verificar `controle.parado(agente)` antes de cada passo
  - Respeitar `EstadoGeral.panico` (PARAR global)
  - Registrar intenção de parada no banco para persistência

---

## 4. PLANO DE IMPLEMENTAÇÃO

### Etapa 1: Correções Críticas da Fase 2 (Pré-requisito)
- [ ] Corrigir FIXMEs `missao_id=0` no orquestrador
- [ ] Criar testes comportamentais para Planner/Executor/Reviewer/Orchestrator
- [ ] Adicionar validações negativas ao Reviewer
- [ ] Melhorar recuperação pós-restart (verificação de efeitos externos)

### Etapa 2: RuntimeNemotron Core
- [ ] Criar `domain/runtime_nemotron.py` (entidades, estados, transições)
- [ ] Criar `application/runtime_nemotron.py` (RuntimeNemotronService)
- [ ] Criar `infrastructure/runtime_nemotron.py` (persistência se necessária)
- [ ] Integrar no `bootstrap.py` (`build_runtime_nemotron`)
- [ ] Adicionar ao `Container`

### Etapa 3: Controles Operacionais
- [ ] Iniciar execução (via orquestrador)
- [ ] Pausar cooperativa (verificar `ControleService`)
- [ ] Retomar (revalidar aprovações, dependências)
- [ ] Cancelar (marcar intenção, impedir novas ops, preservar histórico)
- [ ] PARAR emergência (integrar com `ControleService.panico`)

### Etapa 4: Persistência e Recuperação
- [ ] Verificar se `MultiagenteRepository` suficiente
- [ ] Adicionar `RuntimeNemotron`-específico se necessário (execução_id, checkpoints)
- [ ] Implementar recovery no startup do Core
- [ ] Locks de execução (evitar duplicação)

### Etapa 5: Integração e API
- [ ] Endpoints `/runtime/*` para controle nativo
- [ ] Hooks/eventos no `Barramento`
- [ ] Desativar `RuntimeTmux` path quando nativo pronto
- [ ] Atualizar `charles-claude.service` systemd

### Etapa 6: Testes e Validação
- [ ] Testes unitários RuntimeNemotron
- [ ] Testes de integração (ciclo completo, pausa, retomada, cancelamento, PARAR)
- [ ] Testes de regressão (Oficina, Missões, Agentes legados)
- [ ] Execução suite completa (690+ testes)

### Etapa 7: Documentação
- [ ] `docs/arquitetura/RUNTIME-NEMOTRON.md`
- [ ] Atualizar `docs/auditorias/FASE-3-RUNTIME.md` com resultados

---

## 5. ARQUIVOS A CRIAR/MODIFICAR

### Novos Arquivos
```
core/src/charles_core/domain/runtime_nemotron.py
core/src/charles_core/application/runtime_nemotron.py
core/tests/test_runtime_nemotron.py
docs/arquitetura/RUNTIME-NEMOTRON.md
```

### Arquivos Modificados
```
core/src/charles_core/bootstrap.py          # + build_runtime_nemotron, Container
core/src/charles_core/application/ports.py  # + RuntimeNemotron protocol (se necessário)
core/src/charles_core/api/nemotron.py       # + endpoints /runtime/*
core/src/charles_core/application/orquestrador.py  # Corrigir FIXMEs
core/src/charles_core/application/reviewer.py      # Fortalecer validação
```

---

## 6. CRITÉRIOS DE CONCLUSÃO FASE 3

- [ ] RuntimeNemotron existe como implementação funcional
- [ ] Usa MultiAgentOrchestrator como núcleo
- [ ] Não depende de Claude Code
- [ ] Não depende de tmux
- [ ] Não cria segundo fluxo multiagente
- [ ] Controla iniciar, pausar, retomar, cancelar
- [ ] PARAR interrompe efetivamente o fluxo
- [ ] Aprovações server-side funcionam
- [ ] Worktrees e isolamento preservados (caminho legado)
- [ ] Execuções têm identidade e persistência
- [ ] Recuperação pós-restart validada
- [ ] Operações externas não repetidas cegamente
- [ ] Bootstrap usa runtime correto
- [ ] Core encerra recursos corretamente
- [ ] Testes automatizados cobrem comportamentos principais
- [ ] Testes anteriores continuam saudáveis (690+)
- [ ] Documentação atualizada

---

*Este relatório será atualizado conforme a implementação avança.*