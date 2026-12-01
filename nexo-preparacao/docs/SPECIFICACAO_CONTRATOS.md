# Especificação de Contratos — Charles NEXO v1.0.0

**Status:** Preparação. Contratos versão 1.0.0 definidos em `contracts/schemas.py`.  
**Formato:** JSON Schema Draft-07. Identificadores UUID v4. Datas ISO 8601 UTC.  
**Política de campos desconhecidos:** `additionalProperties: false` — rejeitados na validação.

---

## 1. Mission

```json
{
  "id": "uuid",
  "title": "string (1-200)",
  "objective": "string (1-5000)",
  "scope_included": ["string", ...],      // max 50
  "scope_excluded": ["string", ...],      // max 50
  "constraints": ["string", ...],         // max 30
  "success_criteria": ["string", ...],    // max 30
  "state": "active|paused|completed|archived",
  "chosen_alternative_id": "uuid|null",
  "next_action": "string|null (max 500)",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- `chosen_alternative_id` deve pertencer à mesma missão.
- Apenas uma alternativa `chosen` por missão.
- `revision` incrementa a cada modificação.

---

## 2. Alternative

```json
{
  "id": "uuid",
  "mission_id": "uuid",
  "parent_alternative_id": "uuid|null",
  "title": "string (1-200)",
  "proposal": "string (1-10000)",
  "assumptions": ["string", ...],         // max 30
  "risks": ["string", ...],               // max 30
  "expected_benefits": ["string", ...],   // max 30
  "state": "exploring|chosen|discarded",
  "discard_reason": "string|null (max 1000)",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- `parent_alternative_id` (se presente) deve pertencer à mesma missão.
- Ramificação copia `assumptions`, `risks`, `expected_benefits` da origem.
- Estado `chosen` é exclusivo por missão.
- `discard_reason` obrigatório se `state == discarded`.

---

## 3. Hypothesis

```json
{
  "id": "uuid",
  "mission_id": "uuid",
  "alternative_id": "uuid",
  "text": "string (1-5000)",
  "classification": "hypothesis|estimate|observation",
  "origin": "user|model|tool",
  "evidence_ids": ["uuid", ...],
  "validation_condition": "string (max 2000)",
  "verification_state": "unverified|verified|refuted",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- `evidence_ids` devem existir.
- `verification_state` inicia como `unverified`.

---

## 4. Task

```json
{
  "id": "uuid",
  "mission_id": "uuid",
  "alternative_id": "uuid",
  "title": "string (1-200)",
  "description": "string (max 5000)",
  "priority": "int (1-5)",
  "state": "pending|in_progress|blocked|completed",
  "dependencies": ["uuid", ...],
  "completion_criterion": "string (max 1000)",
  "blocked_reason": "string|null (max 500)",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- Dependências devem pertencer à mesma missão e alternativa.
- Ciclos de dependência são rejeitados.
- Conclusão exige dependências concluídas (ou exceção registrada).
- `blocked_reason` obrigatório se `state == blocked`.

---

## 5. Experiment

```json
{
  "id": "uuid",
  "alternative_id": "uuid",
  "hypothesis_id": "uuid",
  "question": "string (1-2000)",
  "procedure": "string (max 10000)",
  "preconditions": ["string", ...],       // max 20
  "approval_criterion": "string (max 2000)",
  "state": "not_executed|in_progress|approved|rejected|inconclusive",
  "result": "string|null (max 10000)",
  "evidence_ids": ["uuid", ...],
  "result_origin": "manual|tool_verified|model_suggested",
  "executed_by": "string|null (max 200)",
  "executed_at": "ISO8601|null",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- `result_origin = manual` → "Resultado informado pelo usuário".
- Transições: `not_executed` → `in_progress` (ao registrar resultado) → `approved|rejected|inconclusive`.
- Não é permitido alterar resultado após aprovação/rejeição.

---

## 6. Evidence

```json
{
  "id": "uuid",
  "type": "text|external_ref|artifact",
  "content": "string (max 50000)",
  "origin": "string (max 500)",
  "recorded_at": "ISO8601",
  "verification_method": "string|null (max 500)",
  "experiment_id": "uuid|null",
  "checksum": "sha256:hex64"
}
```

**Regras:**
- `checksum` calculado automaticamente no creation (SHA-256 do content).
- URL em `content` (se `type == external_ref`) é referência, não prova de consulta.

---

## 7. Decision

```json
{
  "id": "uuid",
  "mission_id": "uuid",
  "context": "string (max 5000)",
  "alternatives_considered": ["uuid", ...],
  "chosen_alternative_id": "uuid",
  "justification": "string (1-10000)",
  "evidence_ids": ["uuid", ...],
  "revisit_conditions": ["string", ...],  // max 20
  "decided_at": "ISO8601",
  "revision": "int (>=1)"
}
```

**Regras:**
- `alternatives_considered` deve incluir a escolhida.
- `evidence_ids` devem existir.
- Registrada automaticamente ao escolher alternativa.

---

## 8. Event

```json
{
  "id": "uuid",
  "entity_type": "mission|alternative|hypothesis|task|experiment|evidence|decision",
  "entity_id": "uuid",
  "action_type": "created|updated|state_changed|chosen|discarded|branched|decision_recorded|retrospect_generated|exported|imported",
  "timestamp": "ISO8601",
  "origin": "user|system|model|import",
  "summary": "string (max 1000)",
  "revision_before": "int|null",
  "revision_after": "int|null"
}
```

**Regras:**
- Imutável após criação.
- Usado para rastreabilidade e auditoria.

---

## 9. CapsuleManifest (v1.0.0)

```json
{
  "format_version": "1.0.0",
  "exported_at": "ISO8601",
  "counts": {
    "missions": 0, "alternatives": 0, "hypotheses": 0,
    "tasks": 0, "experiments": 0, "evidence": 0,
    "decisions": 0, "events": 0
  },
  "entities": {
    "missions": [...], "alternatives": [...], "hypotheses": [...],
    "tasks": [...], "experiments": [...], "evidence": [...],
    "decisions": [...], "events": [...]
  },
  "retrospect_point": { ... } | null,
  "artifact_references": [...],
  "external_references": [...]
}
```

### Escopo da Validação do CAPSULE_MANIFEST_SCHEMA

O `CAPSULE_MANIFEST_SCHEMA` em `contracts/schemas.py` valida **somente a estrutura do manifesto** (campos `format_version`, `exported_at`, `counts`, `entities`, `retrospect_point`, `artifact_references`, `external_references`), com `additionalProperties: false`.

**A validação integral do envelope + conteúdo** (contagens conferem com entidades, IDs únicos, referências cruzadas válidas, sem ciclos, checksum confere) **não é feita por JSON Schema** — está implementada em código Python nas funções:

- `NexusService.validate_capsule()` — validação completa antes de importar
- `NexusService.import_capsule()` — validação + importação atômica
- `CapsuleManifest.compute_checksum()` — serialização canônica + SHA-256

**Testes correspondentes:**
- `test_export_import_capsule` — round-trip export/import com verificação de contagens e campos
- `test_import_capsule_collision_rejected` — colisão de IDs rejeitada
- `test_import_invalid_capsule` — versão incompatível rejeitada
- `test_capsule_manifest_canonical_json` — JSON canônico determinístico

**JSON Schema não foi executado** como validador independente (stdlib não tem `jsonschema`); a validação estrutural declarativa serve como documentação e contrato.

### Serialização Canônica (para checksum)
```python
json.dumps(manifest.to_dict(), sort_keys=True, separators=(',', ':'))
```
- `sort_keys=True`: ordem determinística de chaves.
- `separators=(',', ':')`: sem espaços.
- Tipos aceitos: `dict`, `list`, `str`, `int`, `float`, `bool`, `None`.
- Rejeita: `NaN`, `Infinity`, chaves duplicadas (parser JSON padrão rejeita).

### Checksum
`sha256:hex64` do JSON canônico.

### Validação de Importação
1. Tamanho máximo: 50 MB (configurável).
2. Versão de formato suportada.
3. Contagens conferem com entidades.
4. Identificadores únicos (sem duplicatas).
5. Referências cruzadas válidas (sem órfãos).
6. Sem ciclos proibidos (ex.: alternative parent loop).
7. Checksum confere.
8. Colisões de ID: rejeitadas (v1) ou substituição confirmada (futuro).
9. Importação atômica: tudo ou nada.

---

## 10. RetrospectPoint

```json
{
  "objective": "string",
  "current_path": "string",
  "last_decision": "string|null",
  "completed_tasks": ["string", ...],
  "pending_items": ["string", ...],
  "blocking_items": ["string", ...],
  "unverified_hypotheses": ["string", ...],
  "next_action": "string|null",
  "generated_at": "ISO8601"
}
```

Gerado deterministicamente sem IA.

---

## 11. Políticas de Atualização

| Entidade | Campos imutáveis | Campos mutáveis |
|----------|------------------|-----------------|
| Mission | id, created_at | title, objective, scopes, constraints, criteria, state, chosen_alternative_id, next_action, updated_at, revision |
| Alternative | id, mission_id, parent_alternative_id, created_at | title, proposal, assumptions, risks, benefits, state, discard_reason, updated_at, revision |
| Hypothesis | id, mission_id, alternative_id, created_at | text, classification, origin, evidence_ids, validation_condition, verification_state, updated_at, revision |
| Task | id, mission_id, alternative_id, created_at | title, description, priority, state, dependencies, completion_criterion, blocked_reason, updated_at, revision |
| Experiment | id, alternative_id, hypothesis_id, created_at | question, procedure, preconditions, approval_criterion, state, result, evidence_ids, result_origin, executed_by, executed_at, updated_at, revision |
| Evidence | id, type, content, origin, recorded_at, checksum | verification_method, experiment_id |
| Decision | id, mission_id, decided_at | context, alternatives_considered, chosen_alternative_id, justification, evidence_ids, revisit_conditions, revision |
| Event | Todos | (imutável) |

---

## 12. Compatibilidade

- **v1.0.0** → apenas esta versão.
- Futuras versões: `format_version` semver; migrações documentadas.
- Campos desconhecidos: **rejeitados** na validação (não silenciosamente ignorados).