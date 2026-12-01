# CHECKLIST DE INTEGRAÇÃO POSTERIOR — PARA O AGENTE NA MÁQUINA DE CASA

**Status:** Preparação sem acesso ao repositório; implementação e testes pendentes.  
**Objetivo:** Lista do que conferir no repositório `~/charles-v3-nemotron` para integrar a autorregeneração.  
**Não contém:** Caminhos confirmados, linhas de código, decisões tecnológicas definitivas.

---

## 1. SERVIÇOS EXISTENTES A CONFERIR (Mapear → Não Recriar)

| Área | O que verificar | Como validar |
|------|----------------|--------------|
| **Configuração** | `config.py` / `config/`: estrutura, feature flags, timeouts, segredos | Leitura + `grep -r "feature_flag\|timeout\|auto_regeneration"` |
| **Bootstrap/Inicialização** | `bootstrap.py`: registro de serviços, ordem de start, health-checks iniciais | Leitura + execução dry-run |
| **Persistência** | ORM (SQLAlchemy? outro?), migrações (Alembic? outro?), modelos `Mission`, `Task`, `Session`, `AuditEvent`, `State` | `grep -r "class.*Model\|declarative_base\|alembic"` |
| **Autorização** | `auth/`, `approval/`: PIN, sessão, escopo, assinatura (Ed25519?), validação server-side | Leitura + testes unitários existentes |
| **Auditoria** | `auditoria/`: emissor sanitizado, consumidores, armazenamento append-only, assinatura | Leitura + injeção evento teste |
| **Eventos/Bus** | Barramento interno (asyncio queue? Redis? NATS?): tópicos, serialização, dead-letter | Leitura + `grep -r "publish\|subscribe\|queue"` |
| **API** | `api/`: endpoints REST, WebSocket, autenticação, rate limiting | Leitura + `curl`/`wscat` contra instância local |
| **Interface (Cabine V3)** | Componentes: Missão, Cabine, Oficina — estado, navegação, WebSocket updates, padrões de diff/aprovação | Build + navegação manual |
| **Gerente Multiagente** | `application/nemotron_manager.py`: `Mission`, `Task`, `AgentContext`, delegação, aprovação, consolidação | Leitura + missão teste simples |
| **Nemotron Client** | `infrastructure/nemotron_client.py`: streaming, tool calls, timeouts, retry, circuit breaker | Leitura + chamada real NIM |
| **Ferramentas** | `tools/`: `apply_patch`, `run_tests`, `exec_command`, `read_file`, `write_file` — aprovação server-side | Leitura + execução via agente |
| **Deploy** | `deploy/`: estratégia (symlink? blue/green? transação?), rollback, migração DB, locks | Leitura + deploy teste |
| **Health/Monitoring** | `health/`, `monitoring/`: métricas coletadas (Prometheus? OTel? logs?), health-check endpoints | Leitura + `curl /health` |
| **Recovery/Backup** | Scripts de backup, snapshot DB, restore, `RecoveryAgent` se já existe | Leitura + teste restore |
| **Testes** | `tests/`: estrutura (pytest? vitest?), fixtures, mocks, `make test` ou equivalente | Execução completa |

---

## 2. CONTRATOS A ALINHAR (Não Inventar — Inspecionar Existente)

| Contrato | Onde procurar | O que mapear para autorregeneração |
|----------|---------------|-----------------------------------|
| `Mission` / `Task` / `AgentContext` | `application/` | Mapear etapas do fluxo como tasks dependentes |
| `AuditEvent` | `auditoria/` | Estender tipos para 10 eventos do fluxo |
| `ToolApproval` | `approval/` | Reutilizar para aprovação de deploy (hash-exato) |
| `Session` / `AuthContext` | `auth/` | PIN, expiração, escopo, assinatura |
| `NemotronClient` interface | `infrastructure/` | Chamadas classificador/corretor/revisor (timeouts, streaming) |
| `StatePersistence` | `persistence/` / `state/` | Checkpoint por etapa, recuperação após crash |
| `ConfigSchema` | `config/` | Adicionar `auto_regeneration.*` namespace |
| `DeployPlan` / `DeployResult` | `deploy/` | Steps, lock, rollback, health-check |
| `HealthMetrics` | `health/` / `monitoring/` | Baseline, janela, limiares |
| `UI Components` | `cabine/` / `frontend/` | Dashboard, detalhe, diff, aprovação, deploy, histórico |

---

## 3. VALIDAÇÕES OBRIGATÓRIAS ANTES DE CODIFICAR

> Responda cada item com evidência do repositório **antes** de escrever código.

1. **Isolamento**: Que tecnologia de container/VM já existe? (Docker? gVisor? Firecracker? VM? Nenhuma?) Como criar ambiente efêmero com rede/FS mockados?
2. **Hash de versão**: Como o projeto versiona código hoje? Git commit SHA? Content-addressed? Como garantir imutabilidade do artefato testado?
3. **Deploy atômico**: Symlink swap? Blue/green? Transação DB? Como rollback de migração? Tempo médio atual?
4. **RecoveryAgent**: Já existe mecanismo standalone? Se não, qual linguagem preferida (Go/Rust/Python vendored)? Como invocar (systemd, supervisor, cron)?
5. **Métricas de saúde**: Quais métricas já coletadas? Prometheus? OpenTelemetry? Logs estruturados? Quais 5 métricas-chave para health-check?
6. **PIN/Sessão**: Fluxo atual de autenticação na API? Reutilizar `approval` server-side? Assinatura Ed25519 já implementada?
7. **Testes mistos**: Como rodar suites Python + Node juntas? `make test` roda ambos? Como isolar por suite?
8. **Feature flags**: Como são gerenciadas? Arquivo? DB? Variável de ambiente? `auto_regeneration.enabled` onde adicionar?
9. **Interface**: Componentes reutilizáveis para dashboard, diff side-by-side, modal PIN, progress bar deploy, timeline auditoria?
10. **Fallback operacional**: Existe algum fallback para componente que será substituído? (Não assuma ausência — verifique)
11. **Acesso NVIDIA vs código não confiável**: Como separar credenciais NIM (gerenciadas, escopo restrito) da execução em ambiente isolado (sem credenciais, sem rede produção)?

---

## 4. ORDEM SUGERIDA DE INTEGRAÇÃO (Incremental, Com Testes)

> Cada fase = branch de trabalho, testes novos + regressão completa, commit atômico, `docs/V3-PROGRESSO.md` atualizado.

| Fase | Entregável | Critério de Pronto | Testes de Validação |
|------|------------|-------------------|---------------------|
| **0. Contratos & Persistência** | Schemas/migrações para 10 entidades (Incidente, Diagnostico, Reproducao, CorrecaoCandidata, ResultadoTestes, Revisao, Aprovacao, Aplicacao, Verificacao, Recuperacao) + repositórios | `migrate up` roda; CRUD básico testado; integração com `StatePersistence` existente | Unitários repo; integração DB; checkpoint/restore |
| **1. Detector + Classificador** | Serviços passivos lendo auditoria; classificador LLM + regras | Incidentes criados e classificados corretamente em fixtures | Injeção eventos sintéticos; assert classificação; dedup |
| **2. Reprodutor** | Orquestrador container efêmero; execução passos reprodução | Bug conhecido reproduzido em isolamento; logs/artefatos capturados | Bug real injetado; assert reprodução; timeout; cleanup |
| **3. Corretor + TestRunner + Revisor** | Loop interno: correção → testes → revisão (sem deploy) | Correção candidata gerada, testes passam, revisão aprova com checklist, independência verificada | Múltiplos bugs conhecidos; assert diff mínimo, cobertura, veto revisor |
| **4. Aprovação + DeployManager + HealthMonitor** | Caminho crítico: aprovação hash-exato → deploy atômico → health-check → rollback | Deploy de versão aprovada passa health-check; rollback automático em falha; lock componente | Aprovação válida/expirada/inválida; deploy sucesso/falha; rollback verificado; concorrência |
| **5. RecoveryAgent** | Binary standalone; lê `state/recovery/`; executa rollback_code/rollback_db | Rollback código+banco funcional; para após 3 tentativas; escala humano | Cenários a–f simulados; assert parada definitiva; idempotência |
| **6. Interface (Cabine V3)** | Dashboard incidentes, detalhe com diff, aprovação PIN, deploy progress, histórico — **estendendo componentes existentes** | Usuário aprova/rejeita/cancela; vê hash, riscos, métricas tempo real; Missão/Oficina inalteradas | Fluxo completo E2E via Playwright/Cypress; acessibilidade |
| **7. Integração no Gerente** | Missão "autorregeneração" com tarefas dependentes no `NemotronManager` | Missão criada automaticamente por detector; delegação, aprovação, consolidação funcionam | Missão completa simulada; assert estados, evidências, cancelamento |
| **8. Testes E2E + Caos** | Injeção falhas reais em staging; cenários negativos (Doc 2) | 0 regressões em 10 ciclos; recuperação automática a–e; escalação f; kill switch funciona | Matriz completa Doc 2 executada; relatório assinado |

---

## 5. REGRAS DE INTEGRAÇÃO (Não Negociáveis)

1. **Preservar tudo que funciona**: Não reescreva `NemotronClient`, `NemotronManager`, `Cabine`, `Missão`, `Oficina`, `Auth`, `Approval`, `Deploy`, `Health`, `Audit` se já atendem aos contratos.
2. **Estender, não substituir**: Adicionar campos/tipos às entidades existentes; novas rotas API versionadas; novos componentes UI que compõem com os atuais.
3. **Testes primeiro**: Escreva teste de falha (red) → código (green) → refator → regressão completa.
4. **Evidência real**: Não declare "teste passou" sem output do runner. Não declare "implementado" sem commit + diff.
5. **Documentação viva**: `docs/V3-PROGRESSO.md` atualizado a cada fase com status real (✓/✗/⚠) por requisito.
6. **Feature flag gate**: `auto_regeneration.enabled` default `false`. Só `true` em staging após fase 8 verde.
7. **Test mode isolado**: `auto_regeneration.test_mode = true` apenas em staging/ci para rodar suíte de validação. **Não substitui isolamento real**. Não habilita em produção.
8. **Kill switch**: `auto_regeneration.kill_switch` implementado na fase 4; testado na fase 8.
9. **Auto-evolução por último**: Fase 9+ (após validação em projetos de usuário), atrás de `self_evolution.enabled` + aprovação de escopo.
10. **Bloqueio exclusivo por instalação**: Atualizações da mesma instalação serializadas, revalidação de versão-base antes de cada operação, identificação de operações separada dos hashes dos artefatos.

---

## 6. ENTREGÁVEIS FINAIS ESPERADOS

Ao concluir a integração autorizada:

- [ ] Branch `feature/auto-regeneration-v3` (ou nome acordado) com histórico limpo por fase
- [ ] `docs/V3-PROGRESSO.md` com **matriz de requisitos** (requisito ↔ teste ↔ evidência ↔ status)
- [ ] Relatório de testes E2E + caos (Doc 2 executado) — PDF/MD assinado
- [ ] Diff da interface (antes/depois) para revisão visual — capturas de tela + componentes novos
- [ ] `PREPARACAO-vs-REPOSITORIO.md` (do Roteiro de Chegada 11.3) preenchido com achados reais
- [ ] Decisões técnicas documentadas: isolamento, hash, deploy, RecoveryAgent, métricas, PIN, testes mistos, separação acesso NVIDIA

---

## 7. COMANDOS ÚTEIS PARA INÍCIO (Executar na Chegada — Somente Leitura)

```bash
# 1. Estado do repositório
cd ~/charles-v3-nemotron
git status
git log --oneline -10
git branch -a

# 2. Testes base (apenas conferir comando, não executar sem autorização)
cat Makefile | grep -A5 "^test:"  # ou comando equivalente
# Anotar: Python passed/skipped, Node passed/skipped (do relatório anterior)

# 3. Arquivos-chave existem?
ls -la config.py bootstrap.py application/nemotron_manager.py
ls -la auditoria/ approval/ auth/ deploy/ health/ persistence/ state/
ls -la cabine/ missao/ oficina/  # ou estrutura equivalente

# 4. Buscar contratos atuais
grep -r "class Mission\|class Task\|class AuditEvent\|class ToolApproval" --include="*.py"
grep -r "NemotronClient" --include="*.py" | head -20

# 5. Verificar feature flags
grep -r "feature_flag\|enabled.*false" config/ --include="*.py" | head -20

# 6. Verificar deploy
ls -la deploy/
grep -r "rollback\|atomic\|symlink\|blue.green" deploy/ --include="*.py"

# 7. Verificar RecoveryAgent ou backup
ls -la recovery/ backup/ 2>/dev/null || echo "Não encontrado"
grep -r "RecoveryAgent\|recovery_agent" --include="*.py"

# 8. Verificar métricas
ls -la health/ monitoring/
grep -r "Prometheus\|OpenTelemetry\|health_check" --include="*.py" | head -10

# 9. Verificar separação de credenciais NIM
grep -r "NIM\|NVIDIA\|nemotron" config/ --include="*.py" | head -10
```

---

**Fim do Documento 3.**