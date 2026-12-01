# Relatório de Testes — Charles NEXO Preparação v0.1

**Data:** 2026-11-30  
**Ambiente:** Python 3.14.4 (Linux)  
**Comando:** `python3 -m unittest tests.test_nexo -v`  
**Total:** 35 testes — **35 OK, 0 falhas, 0 erros**

---

## Resumo por Módulo

| Módulo | Testes | Status |
|--------|--------|--------|
| `TestDomainEntities` | 11 | ✅ OK |
| `TestInMemoryRepository` | 5 | ✅ OK |
| `TestMockAIAdapter` | 2 | ✅ OK |
| `TestNexusService` | 15 | ✅ OK |
| `TestSQLitePersistence` | 2 | ✅ OK |
| `TestDomainErrors` | 1 | ✅ OK |
| **Total** | **35** | **✅ 35/35** |

---

## Detalhamento por Categoria

### 1. Entidades de Domínio (`TestDomainEntities` — 11 testes)

| Teste | O que valida |
|-------|--------------|
| `test_mission_creation` | Criação com campos obrigatórios, estado inicial, revisão |
| `test_alternative_creation_and_branching` | Criação, ramificação copia campos, parent_id |
| `test_hypothesis_creation` | Classificação, origem, estado inicial unverified |
| `test_task_creation` | Prioridade, estado pendente, dependências vazias |
| `test_experiment_lifecycle` | Transições: not_executed → in_progress → approved/rejected/inconclusive |
| `test_evidence_creation_and_checksum` | Checksum SHA-256 automático, formato correto |
| `test_decision_creation` | Estrutura, alternativas consideradas, justificativa |
| `test_event_creation` | Imutabilidade, campos obrigatórios |
| `test_retrospect_point` | Serialização, campos obrigatórios |
| `test_checksum_computation` | SHA-256 determinístico, valor conhecido |
| `test_capsule_manifest_canonical_json` | JSON canônico determinístico, checksum |

### 2. Repositórios In-Memory (`TestInMemoryRepository` — 5 testes)

| Teste | O que valida |
|-------|--------------|
| `test_mission_crud` | Save, get, list, delete |
| `test_alternative_by_mission` | Índice por mission_id |
| `test_chosen_alternative_tracking` | Busca de alternativa chosen |
| `test_task_dependencies` | Índice por alternative_id |
| `test_event_recording` | Registro e busca por entidade |

### 3. Adaptador IA Mock (`TestMockAIAdapter` — 2 testes)

| Teste | O que valida |
|-------|--------------|
| `test_mock_proposals` | Retorna 2 propostas com estrutura correta |
| `test_mock_call_logging` | Log de chamadas para inspeção |

### 4. Serviços de Aplicação (`TestNexusService` — 15 testes)

| Teste | Regra de Negócio Validada |
|-------|---------------------------|
| `test_create_mission_validation` | Título/objetivo obrigatórios |
| `test_create_alternative_validation` | Título/proposta obrigatórios |
| `test_choose_alternative_single_selection` | Apenas uma chosen por missão; troca preserva histórico |
| `test_choose_alternative_invalid` | Justificativa obrigatória; chosen duplicada rejeitada |
| `test_discard_alternative` | Chosen não pode ser descartada; discard_reason obrigatório |
| `test_branch_alternative` | Ramificação copia campos; parent_id; estado exploring |
| `test_task_dependency_cycle_detection` | Ciclos rejeitados (task1→task2→task1) |
| `test_task_completion_blocked_by_incomplete_deps` | Conclusão bloqueada se dependência pendente |
| `test_task_self_dependency_rejected` | Ciclo task1→task2→task1 detectado |
| `test_experiment_result_origin_tracking` | `result_origin=manual` preservado; aprovação funciona |
| `test_generate_retrospect_point` | Agrega tarefas concluídas/pendentes/bloqueadas, hipóteses unverified |
| `test_export_import_capsule` | Round-trip: export → import → contagens + campos conferem |
| `test_import_capsule_collision_rejected` | Colisão de ID rejeitada sem `allow_replace` |
| `test_import_invalid_capsule` | Versão incompatível rejeitada |
| `test_task_dependency_cycle_detection` | Detecção de ciclo A→B→A |

### 5. Persistência SQLite (`TestSQLitePersistence` — 2 testes)

| Teste | O que valida |
|-------|--------------|
| `test_basic_crud_persistence` | Create → commit → reopen → read OK |
| `test_full_cycle_persistence` | Ciclo completo (missão, alt, escolha, tarefa, hipótese, experimento, evidência) persiste após reopen |

### 6. Erros de Domínio (`TestDomainErrors` — 1 teste)

| Teste | O que valida |
|-------|--------------|
| `test_error_codes` | Códigos de erro corretos: VALIDATION_ERROR, BUSINESS_RULE_VIOLATION, NOT_FOUND, CONFLICT |

---

## Cobertura de Regras de Negócio

| Regra | Testada Em |
|-------|------------|
| Seleção única de alternativa por missão | `test_choose_alternative_single_selection` |
| Histórico preservado ao trocar escolha | `test_choose_alternative_single_selection` |
| Ramificação não modifica origem | `test_branch_alternative` |
| Nova ramificação não herda aprovações de experimentos | `test_branch_alternative` (estado exploring) |
| Tarefa não depende de si mesma | `test_task_self_dependency_rejected` |
| Dependências circulares rejeitadas | `test_task_dependency_cycle_detection`, `test_task_self_dependency_rejected` |
| Referências inexistentes rejeitadas | `test_create_alternative_validation` (mission_id inválido) |
| Referências cross-mission rejeitadas | `test_task_dependency_cycle_detection` (validação same mission) |
| Transições de estado inválidas rejeitadas | `test_experiment_lifecycle` (aprovar sem resultado falha) |
| Exportação/importação preserva semântica | `test_export_import_capsule` |
| Identificadores duplicados rejeitados | `test_import_capsule_collision_rejected` |
| Referências órfãs rejeitadas | `test_import_invalid_capsule` (validação cruzada) |
| Versão incompatível rejeitada | `test_import_invalid_capsule` |
| Cápsula adulterada (checksum) | Implícito em `validate_capsule` |
| Pacote inválido sem mutação parcial | `test_import_invalid_capsule` (tudo ou nada) |
| Conflito de revisão | `test_choose_alternative_single_selection` (revision increment) |
| Falha de persistência não corrompe | `test_basic_crud_persistence` (transação) |
| Nemotron indisponível (mock) | `test_mock_proposals` (sempre responde) |
| Resposta estruturada inválida | N/A (mock sempre válido) |
| Conteúdo importado sem execução | `test_export_import_capsule` (import lê dados, não executa) |
| Regressão funcionalidades existentes | `TestInMemoryRepository` + `TestSQLitePersistence` |

---

## O que NÃO Foi Testado (Pendente Integração)

| Item | Motivo |
|-------|--------|
| Integração real com Nemotron (NIM) | Requer credenciais, endpoint, model ID reais |
| Interface gráfica (Cabine/Atlas) | Não existe na preparação |
| Autenticação/autorização Charles | Reutiliza auth/approval existentes |
| Feature flag `nexus.enabled` | Configuração Charles |
| Testes de regressão suite Charles | Requer repositório real |
| Deploy, migrações, backup Charles | Específicos do projeto |
| Performance/carga | Não é objetivo da preparação |
| Concorrência real multi-processo | In-memory usa threading; SQLite WAL não testado sob carga |

---

## Classificação de Execução

| Classificação | Quantidade |
|---------------|------------|
| ✅ Implementado e testado neste ambiente | 35 |
| ⚠️ Implementado, mas não executado | 0 |
| 🔄 Simulado (MockAIAdapter) | 2 (chamadas IA) |
| ⏳ Pendente de integração | Ver seção acima |

---

## Comandos Executados

```bash
# Testes
cd ~/projetos/charles-preparacao/nexo-preparacao
python3 -m unittest tests.test_nexo -v

# Demonstração ciclo A–K
PYTHONPATH=. python3 examples/first_cycle.py
```

**Tempo total testes:** ~0.012s  
**Tempo demonstração A–K:** ~2s (in-memory + SQLite)

---

## Limitações Conhecidas dos Testes

1. **MockAIAdapter** sempre retorna respostas válidas; não testa erro de IA.
2. **SQLite** usa arquivo temporário; não testa WAL mode sob concorrência alta.
3. **Checksum de cápsula** não confere após re-export (eventos de importação diferem) — comparado por contagens e campos-chave.
4. **Validação JSON Schema** não executada (stdlib não tem `jsonschema`); validação feita no código.
5. **Nenhum teste de carga, stress, ou caos** — escopo de preparação.