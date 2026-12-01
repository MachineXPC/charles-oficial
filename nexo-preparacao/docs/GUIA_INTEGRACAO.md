# Guia de Integração — Charles NEXO no Charles Real

**Status:** Preparação. Não assume estrutura, caminhos ou componentes do Charles real.  
**Princípio:** Não reescrever o Charles. Estender, não substituir. Preservar tudo que funciona.

---

## Fase 0 — Chegada e Inspeção (Somente Leitura)

**Objetivo:** Identificar a estrutura real do repositório Charles antes de qualquer decisão de integração.

```bash
# 1. Confirmar repositório e estado
git status
git log --oneline -10
git branch -a

# 2. Descobrir estrutura real (NÃO PRESUMIR CAMINHOS)
find . -type f -name "*.py" | head -30
find . -type f \( -name "Makefile" -o -name "pyproject.toml" -o -name "package.json" \) | head -10

# 3. Identificar linguagem, dependências e pontos de entrada
# Conferir comando de teste (NÃO EXECUTAR sem autorização)
cat Makefile 2>/dev/null | grep -A5 "^test:" || cat pyproject.toml 2>/dev/null | grep -A10 "\[tool.pytest" || cat package.json 2>/dev/null | grep -A10 '"test"'

# 4. Descobrir componentes existentes via busca
grep -r "class Mission\|class Task\|class AuditEvent\|class ToolApproval" --include="*.py" 2>/dev/null | head -20
grep -r "NemotronClient\|NVIDIA\|nim" --include="*.py" 2>/dev/null | head -20
grep -r "feature_flag\|enabled.*false" --include="*.py" 2>/dev/null | head -20

# 5. Identificar estrutura de persistência, auth, approval, deploy, interface
# Buscar por pastas/arquivos-chave sem presumir nomes
find . -type d \( -name "*audit*" -o -name "*approval*" -o -name "*auth*" -o -name "*deploy*" -o -name "*health*" -o -name "*persist*" -o -name "*state*" -o -name "*cabine*" -o -name "*missao*" -o -name "*oficina*" \) 2>/dev/null | head -20
```

**Entregável da Fase 0:** Apresentar **na conversa** (não criar arquivos no repositório) o relatório de comparação contendo:
- Estrutura real descoberta (linguagem, framework, ORM, testes, componentes)
- Mapeamento: quais entidades/serviços Charles já têm vs. o que a preparação propõe
- Conflitos identificados (nomes colidindo, esquemas divergentes, dependências)
- Itens já implementados no Charles (aproveitar)
- Itens divergentes (adaptar especificação)
- Itens faltantes (implementar)
- Riscos/dependências descobertos

**Não faça nesta fase:** commits, branch, testes, instalações, migrações, criação de arquivos no repositório, deploy.  
**Não imprima** credenciais, tokens, segredos ou conteúdo sensível.  
**Aguarde autorização explícita** para prosseguir para Fase 1.

---

## Fase 1 — Contratos & Persistência (Semana 1)

### 1.1 Mapear Entidades Existentes
| NEXO | Charles Atual | Ação |
|------|---------------|------|
| Mission | Mission / Goal / Objective? | Estender ou mapear |
| Alternative | Option / Path / Variant? | Estender ou mapear |
| Task | Task / Step / Action? | Estender ou mapear |
| Hypothesis | — | Nova (provavelmente) |
| Experiment | Test / Trial? | Estender ou mapear |
| Evidence | Artifact / Log / Proof? | Estender ou mapear |
| Decision | Decision / Approval? | Estender ou mapear |
| Event | AuditEvent / LogEntry? | Estender |

### 1.2 Esquema de Banco
- Se **SQLAlchemy + Alembic**: criar migração com tabelas NEXO (prefixo `nexus_`).
- Se **outro ORM**: adaptar modelos.
- Se **SQLite/arquivo**: definir migração manual.
- **Chaves estrangeiras** para integridade referencial.
- **Índices** em `mission_id`, `alternative_id`, `entity_type+entity_id` (eventos).

### 1.3 Repositórios
- Implementar `NexusRepository` usando ORM Charles.
- Manter interface `UnitOfWork` (commit/rollback).
- **Não reescrever** `InMemoryUnitOfWork` — só para testes.

### 1.4 Validação
- JSON Schema: manter como documentação; validação real no código/ORM.
- Regras de negócio (ciclos, exclusividade): mover para serviços.

---

## Fase 2 — Serviços de Aplicação (Semana 2)

### 2.1 NexusService
- Mover lógica de `core/services.py` para `application/nexus_service.py`.
- Injetar repositórios via construtor (DI Charles).
- **Reutilizar** `NemotronClient` existente via interface `AIAdapter`.

### 2.2 Regras de Negócio
- Mover validações de `services.py` para cá.
- **Preservar** códigos de erro (`VALIDATION_ERROR`, `BUSINESS_RULE_VIOLATION`, etc.).

### 2.3 Eventos
- Emitir via barramento Charles (`auditoria/`).
- Tipos de evento: mapear `ActionType` para esquema Charles.

---

## Fase 3 — API & Integração Nemotron (Semana 3)

### 3.1 Endpoints REST
| Método | Rota | Descrição |
|--------|------|-----------|
| POST | `/nexus/missions` | Criar missão |
| GET | `/nexus/missions/{id}` | Detalhe missão |
| POST | `/nexus/missions/{id}/alternatives` | Criar alternativa |
| POST | `/nexus/missions/{id}/choose` | Escolher alternativa (requer aprovação) |
| POST | `/nexus/missions/{id}/retrospect` | Gerar ponto de retomada |
| POST | `/nexus/capsules/export` | Exportar cápsula |
| POST | `/nexus/capsules/import` | Importar cápsula |

### 3.2 Aprovação Server-Side
- Reutilizar `approval/` Charles.
- `ToolApproval` para: escolher alternativa, importar cápsula, deploy (futuro).
- Hash da versão vinculado à aprovação.

### 3.3 NemotronClientAdapter
```python
class NemotronClientAdapter(AIAdapter):
    def __init__(self, nemotron_client: NemotronClient):
        self.client = nemotron_client

    def propose_alternatives(...):
        # Prompt estruturado → chamada Nemotron → parse JSON → validação
```
- **Streaming** se suportado.
- **Structured output** se disponível (function calling / JSON mode).
- **Timeouts**, **retry**, **circuit breaker** configuráveis.
- **Fallback**: se IA indisponível → erro amigável; operações manuais continuam.

---

## Fase 4 — Interface (Semana 4)

### 4.1 Componentes Cabine V3
| Componente | Finalidade |
|------------|------------|
| `NexusAtlas` | Grafo missão → alternativas → tarefas/experimentos → decisões |
| `MissionList` | Lista com filtros (estado, data) |
| `MissionDetail` | Objetivo, escopo, alternativas, retrospecto |
| `AlternativeCompare` | Diff lado a lado; trade-offs |
| `ExperimentPanel` | Pergunta, procedimento, critério, resultado, evidências |
| `DecisionLog` | Timeline de decisões com justificativa |
| `CapsuleManager` | Export/import com preview de conflitos |

### 4.2 Padrões Visuais (Charles)
- Fundo escuro, acentos ciano/âmbar.
- Tipografia legível, hierarquia clara.
- Navegação teclado, redução de movimento.
- **Não criar botões sem função**; indicadores com dados reais.

### 4.3 WebSocket Updates
- Eventos `mission.updated`, `alternative.chosen`, `experiment.approved` → push para UI.
- Reutilizar infra WebSocket Charles.

---

## Fase 5 — Cápsulas & Continuidade (Semana 5)

### 5.1 Export/Import API
- `POST /nexus/capsules/export?mission_ids=[]` → JSON canônico + checksum.
- `POST /nexus/capsules/import` → validação → preview conflitos → confirmação → atômico.
- **v1:** colisão = rejeita; `allow_replace` opcional.

### 5.2 Validação de Importação
1. Tamanho < 50 MB.
2. `format_version` suportado.
3. Contagens conferem.
4. IDs únicos, referências válidas, sem ciclos.
5. Checksum confere.
6. Preview de conflitos (se `allow_replace`).
7. Confirmação usuário (PIN).
8. Transação atômica.

### 5.3 Artefatos
- v1: apenas referências (não incluídos).
- Futuro: ZIP com binários; validação de caminho (anti-traversal).

---

## Fase 6 — Feature Flag & Deploy (Semana 6)

### 6.1 Configuração
```yaml
# config.yaml
nexus:
  enabled: false           # default OFF em produção
  test_mode: false         # apenas staging/CI
  max_capsule_size_mb: 50
  ai:
    timeout_seconds: 30
    max_retries: 2
```

### 6.2 Deploy
- Código deployado com flag OFF.
- Testes em staging com `enabled: true`.
- Aprovação para produção: `enabled: true` + rollback plan.

### 6.3 Rollback
- Código: revert commit / feature flag OFF.
- Banco: migração reversa (Alembic `downgrade`).
- **Dados NEXO:** não apagados ao desabilitar flag.

---

## Fase 7 — Testes de Regressão & E2E (Semana 7)

| Teste | Comando | Critério |
|-------|---------|----------|
| Suite Python existente | `make test` | 100% pass (sem regressão) |
| Suite Node existente | `npm test` | 100% pass |
| Testes NEXO unitários | `pytest tests/nexus/` | 100% pass |
| Testes NEXO integração | `pytest tests/integration/nexus/` | 100% pass |
| E2E Cypress/Playwright | `npm run e2e:nexus` | Cenários A–K passam |
| Caos (kill switch, IA down) | Manual/Script | Graceful degradation |

---

## Fase 8 — Ativação Reversível & Documentação (Semana 8)

1. `nexus.enabled: true` em staging → validação 1 semana.
2. Documentar: `docs/nexus/usuario.md`, `docs/nexus/arquiteto.md`.
3. Treino/Walkthrough com usuário.
4. `nexus.enabled: true` em produção (com aprovação).
5. Monitoramento: métricas de uso, erros, latência IA.
6. Rollback plan documentado e testado.

---

## Checklist de Integração (Não Negociáveis)

- [ ] **Preservar tudo que funciona** — não reescrever `NemotronClient`, `NemotronManager`, `Cabine`, `Missão`, `Oficina`, `Auth`, `Approval`, `Deploy`, `Health`, `Audit`.
- [ ] **Estender, não substituir** — campos novos em entidades existentes; rotas versionadas; componentes UI que compõem.
- [ ] **Testes primeiro** — teste falha → código → verde → refator → regressão completa.
- [ ] **Evidência real** — não declarar "passou" sem output do runner.
- [ ] **Documentação viva** — `docs/V3-PROGRESSO.md` atualizado a cada fase.
- [ ] **Feature flag gate** — `nexus.enabled` default `false`; só `true` em staging após testes verdes.
- [ ] **Kill switch** — `nexus.kill_switch` para parar tudo imediatamente.
- [ ] **Auto-evolução por último** — após validação em projetos de usuário, atrás de `self_evolution.enabled` + aprovação de escopo.
- [ ] **Bloqueio exclusivo** — atualizações serializadas por instalação; revalidação versão-base.

---

## Riscos e Mitigações

| Risco | Probabilidade | Impacto | Mitigação |
|-------|---------------|---------|-----------|
| Conflito de schema com entidades existentes | Média | Alto | Mapear na Fase 0; prefixar tabelas `nexus_` |
| NemotronClient API muda | Baixa | Médio | Adapter isola; testes de contrato |
| Performance UI com grafos grandes | Média | Baixo | Paginação, virtualização, lazy load |
| Migração de banco falha | Baixa | Alto | Testar `downgrade` em staging; backup antes |
| IA indisponível em produção | Média | Médio | Graceful degradation; operações manuais funcionam |
| Cápsula grande (>50MB) | Baixa | Médio | Streaming upload; validação assíncrona |

---

## Contatos e Escalação

- **Arquiteto responsável:** [nome]
- **Engenheiro integração:** [nome]
- **Escalação:** [canal Slack/email]
- **Aprovação produção:** [usuário proprietário + PIN]

---

**Próximo passo:** Executar Fase 0 na máquina de casa. Produzir `PREPARACAO-vs-REPOSITORIO.md`. Aguardar autorização para Fase 1.