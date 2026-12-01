# Charles NEXO — Preparação v0.1

**Status:** Preparação sem acesso ao repositório Charles; implementação e testes pendentes de integração.  
**Objetivo:** Núcleo de domínio, validações, persistência de referência, cápsulas de continuidade e ciclo funcional demonstrável.  
**Não é:** Integração com o Charles real. Não substitui componentes existentes.

---

## Estrutura do Pacote

```
nexo-preparacao/
├── core/                    # Núcleo de domínio e serviços
│   ├── domain.py            # Entidades, enums, regras de negócio, erros
│   ├── repository.py        # Repositórios (memória + SQLite) + Unit of Work
│   ├── services.py          # Lógica de aplicação (NexusService)
│   └── ai_adapter.py        # Interface para IA (MockAIAdapter para preparação)
├── contracts/
│   └── schemas.py           # JSON Schema v1 para todas as entidades
├── tests/
│   └── test_nexo.py         # 35 testes automatizados (unittest)
├── examples/
│   └── first_cycle.py       # Demonstração do ciclo A–K
└── docs/                    # Documentação (este diretório)
    ├── LEIA-ME.md
    ├── SPECIFICACAO_CONTRATOS.md
    ├── REGISTRO_DECISOES.md
    ├── RELATORIO_TESTES.md
    ├── GUIA_INTEGRACAO.md
    └── PONTO_RETOMADA.md
```

---

## Como Executar

### Testes
```bash
cd ~/projetos/charles-preparacao/nexo-preparacao
python3 -m unittest tests.test_nexo -v
```
**Resultado esperado:** 35 testes OK (in-memory + SQLite).

### Demonstração do Ciclo Completo (A–K)
```bash
cd ~/projetos/charles-preparacao/nexo-preparacao
PYTHONPATH=. python3 examples/first_cycle.py
```
**Resultado esperado:** Execução completa A–K com in-memory e SQLite, ambos PASS.

---

## O que Foi Implementado

| Componente | Status | Detalhes |
|------------|--------|----------|
| Entidades de domínio | ✅ Implementado e testado | Mission, Alternative, Hypothesis, Task, Experiment, Evidence, Decision, Event, RetrospectPoint, CapsuleManifest |
| Validações de negócio | ✅ Implementado e testado | Seleção única de alternativa, ramificação sem modificar origem, dependências de tarefas sem ciclos, transições de estado, origem de resultado |
| Repositórios | ✅ Implementado e testado | InMemoryUnitOfWork (threads-safe) + SQLiteUnitOfWork (persistência real) |
| Serviços de aplicação | ✅ Implementado e testado | NexusService com todas as operações CRUD + regras de negócio |
| Cápsulas de continuidade | ✅ Implementado e testado | Export/import com validação, checksum SHA-256 canônico, detecção de colisão, importação atômica |
| Ponto de retomada | ✅ Implementado e testado | Geração determinística sem IA |
| Adaptador de IA | ✅ Interface + Mock | MockAIAdapter para preparação; interface pronta para NemotronClientAdapter |
| Testes automatizados | ✅ 35 testes | Cobertura: criação, validação, estados, seleção, ramificação, dependências, experimentos, evidências, decisões, export/import, persistência SQLite |

---

## O que NÃO Foi Feito (Pendente de Integração)

| Item | Responsável | Observação |
|------|-------------|------------|
| Integração com Charles real | Agente na máquina de casa | Requer inspeção do repositório |
| Cliente Nemotron real | Agente na máquina de casa | Substituir MockAIAdapter |
| Interface gráfica (Cabine/Atlas) | Agente na máquina de casa | Integrar à UI existente |
| Comandos CLI | Agente na máquina de casa | Se Charles não tiver GUI |
| Migrações de banco Charles | Agente na máquina de casa | Adaptar ao ORM/esquema existente |
| Autenticação/autorização Charles | Agente na máquina de casa | Reutilizar approval/ auth existentes |
| Testes de regressão Charles | Agente na máquina de casa | Rodar suite completa do projeto |
| Feature flag `nexus.enabled` | Agente na máquina de casa | Gate reversível |
| Configuração de exemplo | Agente na máquina de casa | Sem segredos |

---

## Decisões Técnicas da Preparação

| Decisão | Justificativa |
|---------|---------------|
| Python 3.11+ para referência | Biblioteca padrão suficiente; sem dependências externas |
| UUID v4 para identificadores | Padrão amplamente suportado; geração local |
| ISO 8601 UTC para datas | Interoperável; ordenação lexicográfica |
| JSON Schema Draft-07 | Validação estrutural declarativa |
| SHA-256 canônico (sort_keys, separators) | Checksum determinístico cross-language |
| SQLite para persistência de referência | Stdlib; transações ACID; arquivo único |
| In-memory thread-safe para testes | Velocidade; isolamento; sem I/O |
| MockAIAdapter | Sem chamadas reais; preparação isolada |
| Nenhuma dependência externa | Portabilidade; zero instalação |

---

## Transferência para a Máquina de Casa

**Arquivos a transferir (3 arquivos):**
- `nexo-preparacao-v0.1.tar.gz` — código, contratos, testes, exemplo, documentação
- `nexo-preparacao-v0.1.tar.gz.sha256` — SHA-256 do compactado
- `nexo-preparacao-v0.1-manifest.txt` — manifesto com 13 hashes individuais

**Este ambiente:** Execução em sandbox Linux (OpenCode) com Python 3.14.4, **não** na sua máquina local. Não há acesso direto ao seu sistema de arquivos, USB, SCP ou caminhos locais.

**Mecanismo de transferência:** Não há download HTTP, anexo direto nem envio a serviços externos. Opções dependem do que seu ambiente de destino permite:
- SCP/SFTP (se houver SSH para a máquina de destino)
- Copia manual via armazenamento removível autorizado
- Compartilhamento de rede local (SMB/NFS) se configurado
- Git bundle como alternativa

**Não há download automático nem link acessível.** Se nenhum mecanismo estiver disponível, a transferência permanece bloqueada até que um meio autorizado seja estabelecido.

---

## Portabilidade

**Classificação:** Pacote extraído e testado no mesmo ambiente, com Python 3.14.4. Validação em outra máquina e em outras versões do Python pendente.

**Teste de portabilidade realizado:** Pacote extraído em `/tmp/nexo-test-extract`, testes (35 OK) e ciclo A–K executados com sucesso a partir da cópia extraída, sem dependência de caminhos absolutos.

---

## Validação do CAPSULE_MANIFEST_SCHEMA

O `CAPSULE_MANIFEST_SCHEMA` em `contracts/schemas.py` valida **somente a estrutura do manifesto** (campos `format_version`, `exported_at`, `counts`, `entities`, `retrospect_point`, `artifact_references`, `external_references`).

**A validação integral do envelope + conteúdo** (contagens conferem, IDs únicos, referências cruzadas válidas, sem ciclos, checksum confere) está implementada **em código Python** nas funções:

- `NexusService.validate_capsule()` — validação completa antes de importar
- `NexusService.import_capsule()` — validação + importação atômica
- `CapsuleManifest.compute_checksum()` — serialização canônica + SHA-256

**Testes correspondentes:**
- `test_export_import_capsule` — round-trip export/import com verificação de contagens e campos
- `test_import_capsule_collision_rejected` — colisão de IDs rejeitada
- `test_import_invalid_capsule` — versão incompatível rejeitada
- `test_capsule_manifest_canonical_json` — JSON canônico determinístico

**JSON Schema não foi executado** como validador independente (stdlib não tem `jsonschema`); a validação estrutural declarativa serve como documentação e contrato.