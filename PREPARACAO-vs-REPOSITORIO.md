# Relatório de Comparação: Preparação vs Repositório Charles V3

**Data:** 2026-12-01  
**Branch:** `charles/migracao-nemotron` (HEAD: d71e540)  
**Autor:** Inspeção fase 0 — somente leitura  

---

## 1. Resumo Executivo

| Pacote | Tipo | Status | Código Testado |
|--------|------|--------|----------------|
| **Autorregeneração Supervisionada** | Especificação pura (5 docs) | **Pendente** | Não (0 linhas) |
| **Charles NEXO v0.1** | Implementação de referência | **Pronto** | ✅ 35 testes OK |

**Repositório Charles V3 atual:**
- ✅ **Etapas 0–8ab completas no código** (624 testes Python + 110 Node passando)
- ✅ **Nemotron integrado** (7 ferramentas, streaming, multiagente, iterações configuráveis)
- ✅ **Arquitetura V3:** 3 sistemas × 2 edições, barra global, Cabine/Oficina/Missão
- ❌ **Bloqueio crítico:** `make smoke` nunca rodou (sem Chromium deps no ambiente)
- ❌ **RuntimeTmux / Electron 3 monitores** não validados no hardware

---

## 2. Mapeamento de Dependências de Estabilização (Doc 1, Seção 1.3)

| Dependência | Critério | Estado no Repositório | Gap |
|-------------|----------|----------------------|-----|
| **Runtime estável** | Testes base verdes consistentemente | ✅ 624 passed, 1 skipped | Smoke não rodado |
| **Gerente multiagente** | Missão completa passa por delegação, aprovação, consolidação | ✅ `NemotronManager` com Planner/Executor/Reviewer | Testado só em memória |
| **Auditoria sanitizada** | Eventos de ferramenta, decisão, erro sem segredos | ✅ `AuditLog` + `CaixaPretaService` + `ocultar_segredos()` | Funciona |
| **Aprovação server-side** | Identidade, sessão, escopo, aprovação, limites | ✅ `AprovacaoFerramentaMemoria` + PIN + TTL | Demo only (memória) |
| **Persistência de estado** | Checkpoint de cada etapa do ciclo | ✅ SQLite + migrações (18) | `Mission`/`Task` existem |
| **Deploy atômico** | Rollback < tempo configurável | ⚠️ `RuntimeTmux` existe mas **não validado** | Precisa hardware |
| **Health-checks** | Métricas-chave coletadas | ✅ `MonitoringService` + Prometheus | Prometheus não configurado aqui |

**Conclusão:** 6/7 dependências **existem no código**, 1 (deploy atômico) precisa validação no hardware.

---

## 3. Mapeamento de Entidades Existentes vs Propostas

### 3.1 Entidades Charles V3 (Já Implementadas)

| Entidade | Arquivo | Status | Observação |
|----------|---------|--------|------------|
| `Mission` | `domain/missoes.py` | ✅ Completa | 8 estados, transições, PIN, coleira, orçamento, detector |
| `Task` | `domain/tasks.py` | ✅ Completa | Kanban com WIP, subtarefas, prioridades |
| `Decision` | `domain/agentes.py` | ✅ Completa | Fila de aprovações, PIN, risco, precedentes |
| `AuditEvent` | `domain/auditoria.py` | ✅ Completa | 5000 linhas, FTS5, cadeia hash |
| `ToolApproval` | `domain/ferramentas.py` | ✅ Nova (Nemotron) | TTL, PIN, uso único, auditoria |
| `Session` | `domain/auth.py` | ✅ Completa | 2FA, PIN, bloqueio, scopes |
| `StatePersistence` | `infrastructure/repositories.py` | ✅ SQLite | Unit of Work, migrações |
| `ConfigSchema` | `config.py` | ✅ Pydantic v2 | Feature flags, validação |
| `DeployPlan` | `application/oficina.py` | ✅ `RuntimeAgentes` | `iniciar/continuar/descartar` |
| `HealthMetrics` | `application/monitoring.py` | ✅ Prometheus | `NodeMetrics`, `Alert` |
| `UI Components` | `web/js/componentes/` | ✅ V3 (Cabine/Oficina/Missão) | 12 manifestos, import dinâmico |

### 3.2 Entidades NEXO (Propostas — Preparação)

| Entidade NEXO | Entidade Charles Mais Próxima | Ação Necessária |
|---------------|-------------------------------|-----------------|
| `Mission` | `domain/missoes.py::Missao` | **Estender** — adicionar `alternatives[]`, `hypotheses[]`, `retrospect_point` |
| `Alternative` | — | **Nova tabela** — ramificação de planos |
| `Hypothesis` | — | **Nova tabela** — hipóteses por alternativa |
| `Task` | `domain/tasks.py::Task` | **Estender** — `alternative_id`, `dependencies[]`, `completion_criterion` |
| `Experiment` | — | **Nova tabela** — validação de hipóteses |
| `Evidence` | `domain/caixa_preta.py::Registro` | **Estender** — `checksum`, `type`, `experiment_id` |
| `Decision` | `domain/agentes.py::Decisao` | **Estender** — `alternatives_considered[]`, `evidence_ids[]` |
| `Event` | `domain/auditoria.py::AuditEntry` | **Estender** — `entity_type`, `entity_id`, `action_type` |
| `CapsuleManifest` | — | **Nova** — export/import continuidade |
| `RetrospectPoint` | — | **Nova** — ponto de retomada determinístico |

### 3.3 Entidades Autorregeneração (Propostas — Especificação)

| Entidade | Mapeamento Charles | Status |
|----------|-------------------|--------|
| `Incidente` | Nova (ou estender `Mission` com `tipo=incidente`) | Nova |
| `Diagnostico` | Nova | Nova |
| `Reproducao` | Nova (container efêmero) | Nova |
| `CorrecaoCandidata` | Nova (branch + diff + hash) | Nova |
| `ResultadoTestes` | Nova (reutilizar `TestRunner`) | Nova |
| `Revisao` | Nova (revisor LLM independente) | Nova |
| `Aprovacao` | **Reutilizar** `ToolApproval` + PIN | ✅ Existe base |
| `Aplicacao` | Nova (DeployManager) | Parcial (`RuntimeAgentes`) |
| `Verificacao` | Nova (HealthMonitor) | Parcial (`MonitoringService`) |
| `Recuperacao` | Nova (RecoveryAgent standalone) | Nova |

---

## 4. Decisões Técnicas a Validar (Doc 1, Seção 4.2; Doc 3, Seção 3)

| Decisão | Proposta Preparação | Estado Charles | Ação |
|---------|---------------------|----------------|------|
| **Isolamento** | gVisor / Firecracker / Docker hardened / VM | `RuntimeTmux` (tmux + worktree) | **Validar no hardware** — tmux não isola rede/FS/credenciais |
| **Hash versão** | Git commit SHA / Content-addressed tree | Git SHA usado em `Missao` (branch) | **Definir padrão** para artefato testado |
| **Deploy atômico** | Symlink swap / Blue-green / Transação DB | `RuntimeTmux.descartar` guarda refs | **Testar no T110** com worktrees reais |
| **RecoveryAgent** | Go / Rust / Python vendored / standalone | Não existe | **Escolher linguagem** e invocação (systemd/cron) |
| **Métricas saúde** | Latência P99, taxa erro, throughput, filas, uptime | `MonitoringService` coleta via Prometheus | **Listar 5 métricas-chave** para health-check |
| **PIN/Sessão** | Reutilizar `approval` server-side | ✅ `AuthService.confirmar()` + `AprovacaoFerramenta` | **Estender** para aprovação de deploy |
| **Testes mistos** | Python + Node juntos | `make test` roda ambos separadamente | **Unificar** ou documentar separação |
| **Feature flags** | `auto_regeneration.*`, `nexus.enabled` | `config.py` tem `[agentes]` + `[demo]` | **Adicionar namespaces** |
| **Separação NVIDIA** | Credenciais NIM gerenciadas vs código não confiável | ✅ `NemotronNIMClient` usa `NVIDIA_API_KEY` do secret | **Garantir** que ambiente isolado **não tem** acesso ao secret |

---

## 5. Análise de Conflitos e Sobreposições

### 5.1 `Mission` — Conflito de Schema
| Charles V3 (`domain/missoes.py`) | NEXO (`contracts/schemas.py`) |
|----------------------------------|-------------------------------|
| 8 estados fixos | `active\|paused\|completed\|archived` |
| `chosen_alternative_id` não existe | `chosen_alternative_id` obrigatório |
| `objetivo`, `criterios[]`, `coleira`, `orcamento` | `scope_included/excluded`, `constraints[]`, `success_criteria[]` |
| `revisao`, `plano`, `eventos[]`, `dependencias[]` | `revision`, `next_action` |

**Recomendação:** Estender `Missao` com campos NEXO (alternatives, hypotheses, retrospect_point) mantendo campos V3. Não quebrar API existente (R6).

### 5.2 `Task` — Conflito de Schema
| Charles V3 (`domain/tasks.py`) | NEXO |
|--------------------------------|------|
| `column` (Kanban), `project_id`, `due_date`, `priority` | `alternative_id`, `dependencies[]`, `completion_criterion`, `blocked_reason` |
| `state`: `pending\|in_progress\|blocked\|completed` | Mesmo |

**Recomendação:** Adicionar `alternative_id` opcional + `dependencies[]` + `completion_criterion` a `Task` existente. Manter Kanban funcionando.

### 5.3 `Decision` / `ToolApproval` — Convergência
- **Charles:** `Decisao` (fila agentes) + `AprovacaoFerramenta` (Nemotron tools)
- **Autorregeneração:** Precisa `Aprovacao` para deploy (hash exato + PIN)
- **NEXO:** `Decision` registra escolha de alternativa

**Recomendação:** Unificar em **um** modelo de aprovação server-side com:
- `tipo`: `ferramenta` | `deploy` | `alternativa`
- `hash_versao` (para deploy)
- `escopo_aprovado[]`
- `expiracao`, `assinatura`, `sessao_id`

### 5.4 `Event` / `AuditEvent` — Convergência
- **Charles:** `AuditEntry` (append-only, hash chain, sanitizado)
- **NEXO:** `Event` com `entity_type`, `entity_id`, `action_type`, `origin`
- **Autorregeneração:** Auditoria assinada (ed25519) de todo ciclo

**Recomendação:** Estender `AuditEntry` com campos NEXO + assinatura ed25519. Manter cadeia hash.

---

## 6. Itens Já Implementados (Aproveitar)

| Item | Localização | Status |
|------|-------------|--------|
| **Nemotron 7 ferramentas** | `application/nemotron.py::NemotronExecutor` | ✅ Testado |
| **Streaming SSE real** | `infrastructure/nemotron_client.py::processar_stream_async` | ✅ Testado |
| **Multiagente Planner/Executor/Reviewer** | `application/nemotron_manager.py` | ✅ Testado |
| **Iterações configuráveis + continuação** | `config.py` + `NemotronService` | ✅ Testado |
| **Aprovação PIN + TTL + uso único** | `domain/ferramentas.py` + `infra/aprovacao_ferramenta.py` | ✅ Testado |
| **Auditoria sanitizada + hash chain** | `domain/auditoria.py` + `CaixaPretaService` | ✅ Testado |
| **Missões com PIN, coleira, detector** | `domain/missoes.py` + `application/missoes.py` | ✅ Testado |
| **Oficina: Git, log, inspetor, banco ro** | `application/oficina.py` + `application/git_oficina.py` | ✅ Testado |
| **Cabine: diff, passos, checkpoints, cartão** | `application/revisao.py` + `domain/git.py` | ✅ Testado |
| **Feature flags V3** | `config.py` (`janela_execucao`, `modelo_nemotron`, `nemotron_max_iteracoes`) | ✅ Testado |

---

## 7. Itens Divergentes (Adaptar Especificação)

| Item | Preparação | Realidade Charles | Adaptação |
|------|------------|-------------------|-----------|
| **Isolamento teste** | Container/VM efêmero (gVisor/Firecracker) | `RuntimeTmux` (tmux worktree) | **Documentar limitação**: tmux não isola rede/FS/credenciais. Para autorregeneração, **precisa infra real** no T110. |
| **RecoveryAgent** | Standalone Go/Rust | Não existe | **Criar** como binary separado (Python vendored para simplicidade) invocado por systemd |
| **Deploy atômico** | Symlink swap / Blue-green | `RuntimeTmux.descartar` + refs git | **Validar** no T110: worktree + tmux + git refs funcionam? |
| **Métricas saúde** | 5 métricas propostas | Prometheus + `MonitoringService` | **Mapear** métricas existentes para health-check |
| **Auto-evolução** | `self_evolution.enabled` + aprovação dupla + canário | Não existe | **Implementar** como feature flag + gates |
| **Cápsulas NEXO** | Export/import continuidade | Não existe | **Adicionar** como feature opcional (Missão → Cápsula) |
| **MockAIAdapter → NemotronClient** | Preparação usa Mock | Já temos `NemotronNIMClient` + `NemotronDemoClient` | **Substituir** Mock por adapter real no NEXO |

---

## 8. Itens Faltantes (Implementar)

### 8.1 Para Autorregeneração (Prioridade Alta)
- [ ] **Migrações 019–028**: Tabelas Incidente, Diagnóstico, Reprodução, Correção, Testes, Revisão, Aprovação, Aplicação, Verificação, Recuperação
- [ ] **DetectorIncidentes**: Serviço passivo lendo auditoria/métricas
- [ ] **Classificador**: LLM (Nemotron) + regras determinísticas
- [ ] **Reprodutor**: Orquestrador container efêmero (precisa infra T110)
- [ ] **Corretor**: LLM + tools em branch isolado
- [ ] **TestRunner**: Orquestra suites Python + Node + segurança + concorrência
- [ ] **Revisor**: LLM independente + validadores estáticos (ruff, mypy, bandit)
- [ ] **Aprovação Deploy**: Estender `AprovacaoFerramenta` → `Aprovacao` genérica (hash + PIN + escopo)
- [ ] **DeployManager**: Steps atômicos (backup, apply, migrate, verify, commit) + lock componente
- [ ] **HealthMonitor**: Janela observação + comparação baseline + rollback automático
- [ ] **RecoveryAgent**: Binary standalone (Python) + `state/recovery/` + contador persistido
- [ ] **Interface Cabine V3**: Dashboard incidentes, diff side-by-side, modal PIN, progress bar, timeline
- [ ] **Feature flags**: `auto_regeneration.enabled`, `test_mode`, `kill_switch`, `self_evolution.*`

### 8.2 Para NEXO (Prioridade Média)
- [ ] **Migrações NEXO**: Tabelas Alternative, Hypothesis, Experiment, Evidence, CapsuleManifest, RetrospectPoint
- [ ] **NexusService**: CRUD + regras negócio (seleção única, ramificação, dependências sem ciclos)
- [ ] **Cápsulas**: Export/import atômico + checksum SHA-256 canônico + detecção colisão
- [ ] **RetrospectPoint**: Geração determinística sem IA
- [ ] **NemotronClientAdapter**: Implementar `IAAdapter` usando `NemotronNIMClient` real
- [ ] **Interface**: Componentes para Missão NEXO (alternativas, hipóteses, experimentos)

---

## 9. Riscos e Dependências Descobertos

| Risco | Probabilidade | Impacto | Mitigação |
|-------|---------------|---------|-----------|
| **Isolamento insuficiente no T110** | Alta | Crítico | Validar `RuntimeTmux` + avaliar gVisor/Firecracker antes de Fase 2 |
| **Deploy atômico falha no hardware** | Média | Alto | Testar `RuntimeTmux` no T110 **antes** de implementar DeployManager |
| **Prometheus não configurado** | Alta | Médio | Configurar Prometheus no T110 para health-checks reais |
| **Conflito schemas Mission/Task** | Alta | Médio | Estender com campos opcionais, não quebrar API (R6) |
| **RecoveryAgent linguagem** | Baixa | Médio | Python vendored (simplicidade) → migrar para Go/Rust se necessário |
| **Testes mistos Python+Node** | Média | Baixo | Documentar separação; unificar só se necessário |
| **Auto-evolução sem escopo aprovado** | Baixa | Crítico | `self_evolution.enabled=false` default + feature flag gate |

---

## 10. Próximos Passos Recomendados (Fase 0 Concluída)

### Imediato (Requer Autorização)
1. **Autorizar Fase 1** — Contratos & Persistência (migrações + repositórios)
2. **Definir no hardware (T110)**:
   - Tecnologia de isolamento (gVisor vs Firecracker vs Docker hardened)
   - Deploy atômico: symlink swap vs blue-green vs git refs
   - RecoveryAgent: Python vs Go vs Rust
   - 5 métricas saúde para health-check
   - Prometheus configurado e coletando

### Fase 1 — Contratos & Persistência (1-2 semanas)
- Migrações 019–028 (autorregeneração) + NEXO
- Repositórios + Unit of Work + checkpoints
- Testes unitários repo + integração DB + checkpoint/restore

### Fase 2 — Detector + Classificador (1 semana)
- Serviço passivo auditoria/métricas
- Classificador LLM (Nemotron) + regras determinísticas
- Injeção eventos sintéticos + assert classificação + dedup

### Fase 3 — Reprodutor (1-2 semanas, **precisa T110**)
- Orquestrador container efêmero
- Bug conhecido reproduzido em isolamento
- Timeout, cleanup, logs/artefatos

### Fase 4 — Corretor + TestRunner + Revisor (2 semanas)
- Loop interno: correção → testes → revisão (sem deploy)
- Independência verificada (autor ≠ revisor)
- Múltiplos bugs conhecidos

### Fase 5 — Aprovação + DeployManager + HealthMonitor (2 semanas, **precisa T110**)
- Aprovação hash-exato (estender `AprovacaoFerramenta`)
- Deploy atômico + health-check + rollback automático
- Lock componente + concorrência

### Fase 6 — RecoveryAgent (1 semana)
- Binary standalone Python + `state/recovery/`
- Cenários a–f simulados
- Parada definitiva + escalação humana

### Fase 7 — Interface Cabine V3 (2 semanas)
- Dashboard incidentes, diff side-by-side, modal PIN, progress bar, timeline
- Estender componentes existentes
- Fluxo E2E via Playwright

### Fase 8 — Testes E2E + Caos (1 semana, **precisa T110**)
- 15 cenários Doc 2 executados em staging
- Kill switch, test_mode, feature flag gate
- 0 regressões em 10 ciclos

---

## 11. Decisões Pendentes (Para Validar com Daniel)

| Decisão | Opções | Recomendação |
|---------|--------|--------------|
| **Isolamento** | gVisor / Firecracker / Docker hardened / VM leve | Firecracker (leve, seguro, integra KVM) |
| **Hash versão** | Git SHA / Content-addressed / Semver + commit | Git commit SHA (já usado em Missão) |
| **Deploy atômico** | Symlink swap / Blue-green / Git worktree swap | Git worktree swap (já existe em `RuntimeTmux`) |
| **RecoveryAgent linguagem** | Python vendored / Go / Rust | Python vendored (simplicidade, mesmo stack) |
| **5 métricas saúde** | Latência P99, taxa erro, throughput, filas, uptime | Confirmar + adicionar `cpu_usage_p99`, `mem_usage_p99` |
| **Auto-evolução gates** | Aprovação dupla / Deploy canário / Janela 1h / Revisor humano | Todos obrigatórios se `self_evolution.enabled=true` |
| **Feature flag default** | `auto_regeneration.enabled=false` produção | **Confirmar** (Doc 1 e ADENDO concordam) |

---

**Fim do Relatório Fase 0.**  
**Próximo passo:** Aguardar autorização para iniciar **Fase 1 — Contratos & Persistência** e validação das decisões técnicas no hardware T110.