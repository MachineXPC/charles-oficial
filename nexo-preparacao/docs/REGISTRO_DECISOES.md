# Registro de Decisões de Arquitetura — Charles NEXO Preparação

**Formato:** ADR leve (Architecture Decision Record).  
**Status:** Decisões da preparação; podem ser revistas na integração.

---

## ADR-001: Linguagem de Referência — Python 3.11+

**Decisão:** Implementar núcleo de referência em Python 3.11+ usando apenas biblioteca padrão.

**Contexto:** Preparação isolada sem acesso ao Charles real. Precisa rodar em ambiente controlado.

**Alternativas consideradas:**
- TypeScript/Node: seria necessário instalar runtime e dependências.
- Go/Rust: compilação necessária; menos acessível para inspeção rápida.
- Python com dependências (pydantic, sqlalchemy): violaria "zero dependências".

**Consequências:**
- ✅ Roda em qualquer ambiente com Python 3.11+.
- ✅ Código legível, inspecionável, debugável.
- ✅ Stdlib cobre: uuid, json, sqlite3, hashlib, datetime, dataclasses, threading, unittest.
- ⚠️ Charles real pode usar outra stack; adaptação necessária na integração.

**Validação:** Todos os 35 testes passam em Python 3.14 (ambiente atual).

---

## ADR-002: Identificadores — UUID v4

**Decisão:** Usar UUID v4 (random) para todos os identificadores de entidade.

**Contexto:** Necessidade de IDs únicos globais, gerados localmente, sem coordenação central.

**Alternativas:**
- ULID: ordenável por tempo, mas menos padrão.
- KSUID: similar, mas dependência extra.
- Inteiros auto-incremento: requer coordenação (banco central).

**Consequências:**
- ✅ Geração local, sem colisão prática.
- ✅ Padrão amplamente suportado cross-language.
- ✅ Compatível com JSON Schema `format: "uuid"`.
- ⚠️ Não ordenável por criação (usar `created_at` para ordenação).

---

## ADR-003: Datas — ISO 8601 UTC

**Decisão:** Todas as datas em ISO 8601 com fuso UTC (`YYYY-MM-DDTHH:MM:SS.mmmmmm+00:00`).

**Contexto:** Interoperabilidade, ordenação lexicográfica, ausência de ambiguidade de fuso.

**Consequências:**
- ✅ Ordenação lexicográfica = ordenação cronológica.
- ✅ Parse nativo na maioria das linguagens.
- ✅ Sem ambiguidade de DST/fuso local.

---

## ADR-004: Persistência de Referência — SQLite + In-Memory

**Decisão:** Duas implementações de `UnitOfWork`: `InMemoryUnitOfWork` (testes rápidos) e `SQLiteUnitOfWork` (persistência real).

**Contexto:** Preparação precisa demonstrar persistência real sem depender de infraestrutura Charles.

**Alternativas:**
- Apenas in-memory: não demonstra durabilidade.
- PostgreSQL/MySQL: requer servidor, instalação, credenciais.
- Arquivos JSON: sem transações ACID, concorrência frágil.

**Consequências:**
- ✅ SQLite: stdlib, ACID, arquivo único, transações, concorrência WAL.
- ✅ In-memory: testes rápidos, isolamento total, thread-safe.
- ✅ Interface comum (`UnitOfWork`) permite troca transparente.
- ⚠️ Charles real pode usar outro ORM/banco; repositórios são adaptáveis.

---

## ADR-005: Validação — JSON Schema + Regras de Negócio em Código

**Decisão:** JSON Schema Draft-07 para validação estrutural; regras de negócio (ciclos, exclusividade, transições) em código Python.

**Contexto:** Separar validação declarativa (estrutura, tipos, limites) de validação procedural (invariantes complexas).

**Alternativas:**
- Apenas JSON Schema: não expressa regras relacionais (ciclos, exclusividade).
- Apenas código: validação estrutural repetitiva e propensa a erro.
- Pydantic: dependência externa; validação estrutural + procedural misturadas.

**Consequências:**
- ✅ Schema versionável, cross-language, documentação viva.
- ✅ Regras de negócio testáveis unitariamente, legíveis.
- ✅ Zero dependências para validação estrutural (stdlib `jsonschema` não disponível; implementação própria mínima ou validação manual).
- ⚠️ Na preparação, validação JSON Schema é documentada; validação real no código.

---

## ADR-006: Checksum de Cápsula — JSON Canônico + SHA-256

**Decisão:** Serialização canônica (`sort_keys=True, separators=(',', ':')`) + SHA-256.

**Contexto:** Verificação de integridade cross-language, determinística.

**Alternativas:**
- JSON não canônico: checksum varia com ordem de chaves.
- Outras hash (SHA-1, MD5): depreciadas/colisões.
- Assinatura digital: requer chaves, PKI; escopo diferente.

**Consequências:**
- ✅ Determinístico: mesmo dado = mesmo checksum em qualquer linguagem.
- ✅ SHA-256: padrão seguro, amplamente implementado.
- ⚠️ Rejeita `NaN`, `Infinity`, chaves duplicadas (parser JSON padrão).
- ⚠️ Tipos restritos: `dict`, `list`, `str`, `int`, `float`, `bool`, `None`.

---

## ADR-007: IA — Interface Abstrata + Mock na Preparação

**Decisão:** `AIAdapter` (ABC) com `MockAIAdapter` na preparação; implementação real (`NemotronClientAdapter`) na integração.

**Contexto:** Preparação sem credenciais Nemotron; isolamento de dependência externa.

**Alternativas:**
- Chamadas reais na preparação: expõe credenciais, custo, latência, flakiness.
- Sem IA na preparação: não testa contrato de integração.

**Consequências:**
- ✅ Preparação roda offline, determinística, gratuita.
- ✅ Contrato (`AIAdapter`) define operações: propor alternativas, sugerir experimentos, comparar, resumir, revisar decisão.
- ✅ Mock loga chamadas para inspeção.
- ⚠️ Implementação real exigirá: endpoint NIM, model ID, auth, streaming, structured output, timeouts, circuit breaker.

---

## ADR-008: Cápsulas — v1.0.0, Importação Atômica, Colisões Rejeitadas

**Decisão:** Formato versão 1.0.0; importação atômica (tudo ou nada); colisões de ID rejeitadas na v1.

**Contexto:** Transferência verificável de continuidade entre instâncias.

**Alternativas:**
- Fusão automática: complexa, risco de corrupção silenciosa.
- Substituição destrutiva: perda de dados não intencional.
- Versionamento de cápsula por entidade: over-engineering v1.

**Consequências:**
- ✅ Simples: ou importa tudo (sem colisão) ou falha.
- ✅ Atômica: estado consistente ou inalterado.
- ✅ Validação completa antes de gravar (checksum, contagens, referências, ciclos).
- ⚠️ v1 não suporta fusão; usuário resolve colisões manualmente antes de re-importar.

---

## ADR-009: Ponto de Retomada — Determinístico, Sem IA

**Decisão:** `generate_retrospect_point()` produz resumo estruturado puramente a partir do estado persistido.

**Contexto:** Retomada deve funcionar off-line, sem depender de IA disponível.

**Consequências:**
- ✅ Funciona sem IA, off-line, determinístico.
- ✅ Baseado em dados reais (tarefas concluídas, hipóteses não verificadas, etc.).
- ⚠️ Não substitui resumo narrativo da IA; complementa.

---

## ADR-010: Testes — unittest (stdlib), 35 Testes, Cobertura Explícita

**Decisão:** `unittest` da stdlib; 35 testes cobrindo domínio, repositórios, serviços, IA mock, SQLite.

**Contexto:** Zero dependências; execução imediata; relatório padrão.

**Consequências:**
- ✅ Roda em qualquer Python 3.11+ sem instalação.
- ✅ Cobertura: entidades, validações, regras de negócio, repositórios, serviços, export/import, SQLite.
- ⚠️ Não substitui testes de integração Charles (regressão, UI, Nemotron real).

---

## ADR-011: Exemplo first_cycle.py — Demonstração A–K

**Decisão:** Script único executa ciclo completo A–K com in-memory e SQLite.

**Contexto:** Prova de conceito executável, verificável, sem dependências.

**Consequências:**
- ✅ Roda em < 2s; output legível; salva cápsula em `/tmp` para inspeção.
- ✅ Compara dados originais vs importados campo a campo.
- ⚠️ Checksum não confere após re-export (eventos de importação diferem) — comparado por contagens e campos-chave.

---

## ADR-012: Documentação — Markdown, Português, Status Explícito

**Decisão:** Todos os docs em Markdown, português, com status "Preparação" e classificações honestas.

**Consequências:**
- ✅ Legível no Git, terminal, editor.
- ✅ Rastreabilidade: cada arquivo tem propósito claro.
- ✅ Classificação: Implementado/Testado | Implementado/Não Executado | Simulado | Pendente Integração.

---

## ADR-013: Zero Dependências Externas na Preparação

**Decisão:** Nenhum `pip install`, nenhum framework web, nenhum cliente HTTP, nenhum ORM.

**Contexto:** Preparação deve ser copiável e executável em qualquer máquina com Python 3.11+.

**Consequências:**
- ✅ Portabilidade máxima.
- ✅ Segurança: sem supply chain risk na preparação.
- ⚠️ Integração Charles real trará dependências do projeto (fastapi, pydantic, sqlalchemy, etc.).

---

## ADR-014: Separação Preparação vs Integração

**Decisão:** Preparação produz código testável, contratos, docs; integração é fase separada na máquina de casa.

**Contexto:** Acesso ao Charles real só em casa; preparação no trabalho.

**Consequências:**
- ✅ Preparação não assume arquitetura Charles.
- ✅ Contratos independentes de linguagem/stack.
- ✅ Guia de integração (`GUIA_INTEGRACAO.md`) mapeia passos.
- ⚠️ Decisões técnicas (ORM, framework, auth) ficam para integração.

---

## ADR-015: Feature Flag `nexus.enabled` — Gate Reversível

**Decisão:** Integração deve expor `nexus.enabled = false` por padrão; ativação explícita.

**Contexto:** Charles em produção não deve ser afetado por módulo novo não validado.

**Consequências:**
- ✅ Deploy seguro: código presente, mas inativo.
- ✅ Rollback trivial: flip flag.
- ✅ Testes em staging com flag true antes de produção.