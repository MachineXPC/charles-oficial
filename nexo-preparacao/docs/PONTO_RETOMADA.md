# Ponto de Retomada — Charles NEXO Preparação v0.1

**Data:** 2026-11-30  
**Gerado por:** Preparação automatizada (sem IA)  
**Contexto:** Preparação concluída em sandbox Linux (OpenCode) com Python 3.14.4; **não** na sua máquina local. Transferência para máquina de casa pendente.

---

## Onde Este Ambiente Está

Execução em sandbox Linux (OpenCode) com Python 3.14.4, sistema de arquivos em `/home/machinexpc/projetos/charles-preparacao/`. **Não** está na sua máquina local. Não há acesso direto ao seu sistema de arquivos, USB, SCP ou caminhos locais a partir daqui.

**Mecanismo de transferência real:** Não há download HTTP, anexo direto nem envio a serviços externos. A transferência depende do que seu ambiente de destino permite (SCP/SFTP se houver SSH, armazenamento removível autorizado, compartilhamento de rede local SMB/NFS, ou git bundle). **Se nenhum mecanismo estiver disponível, a transferência permanece bloqueada até que um meio autorizado seja estabelecido.**

---

## Objetivo da Preparação

Produzir núcleo de domínio, validações, persistência de referência, cápsulas de continuidade e ciclo funcional demonstrável do **Charles NEXO** — módulo de exploração de alternativas e continuidade de projetos — para integração posterior no Charles real.

**Frase de identidade:** "Explore futuros. Teste escolhas. Construa o caminho."

---

## O que Foi Entregue (Implementado e Testado Neste Ambiente)

| Componente | Arquivos | Testes | Status |
|------------|----------|--------|--------|
| Entidades de domínio | `core/domain.py` | 11 | ✅ |
| Repositórios (memória + SQLite) | `core/repository.py` | 7 | ✅ |
| Serviços de aplicação | `core/services.py` | 15 | ✅ |
| Adaptador IA (Mock) | `core/ai_adapter.py` | 2 | ✅ |
| JSON Schemas v1 | `contracts/schemas.py` | 1 (canônico) | ✅ |
| Testes automatizados | `tests/test_nexo.py` | 35 | ✅ |
| Demonstração ciclo A–K | `examples/first_cycle.py` | Manual (2 execuções) | ✅ |
| Documentação | `docs/*.md` | — | ✅ |

**Total:** 35 testes automatizados **OK** (in-memory + SQLite).  
**Demonstração A–K:** Executa com in-memory e SQLite — ambos **PASS**.  
**Portabilidade:** Pacote extraído e testado no mesmo ambiente, com Python 3.14.4. Validação em outra máquina e em outras versões do Python pendente.

---

## O que NÃO Foi Feito (Pendente de Integração na Máquina de Casa)

| Item | Dependência | Prioridade |
|------|-------------|------------|
| Inspeção do repositório Charles real | Acesso ao repositório Charles | **Bloqueador** |
| Mapeamento de entidades Charles existentes | Repositório real | **Fase 0** |
| Adapter NemotronClient real | Credenciais NIM, endpoint, model ID | **Fase 3** |
| Integração API/rotas Charles | Framework Charles (FastAPI? aiohttp?) | **Fase 3** |
| Interface Cabine/Atlas | Componentes UI Charles | **Fase 4** |
| Feature flag `nexus.enabled` | Configuração Charles | **Fase 6** |
| Testes de regressão suite Charles | Suite completa do projeto | **Fase 7** |
| Deploy, migrações, backup Charles | Infraestrutura do projeto | **Fase 6-8** |

---

## Próxima Ação Exata (Na Máquina de Casa — Fase 0 Somente Leitura)

```bash
# 1. Confirmar repositório Charles real
cd ~/charles-v3-nemotron  # ou caminho real do repositório
git status
git log --oneline -10
git branch -a

# 2. Descobrir estrutura real (NÃO PRESUMIR CAMINHOS)
find . -type f -name "*.py" | head -30
find . -type f \( -name "Makefile" -o -name "pyproject.toml" -o -name "package.json" \) | head -10

# 3. Identificar linguagem, dependências e comando de teste (NÃO EXECUTAR)
cat Makefile 2>/dev/null | grep -A5 "^test:" || cat pyproject.toml 2>/dev/null | grep -A10 "\[tool.pytest" || cat package.json 2>/dev/null | grep -A10 '"test"'

# 4. Descobrir componentes existentes via busca
grep -r "class Mission\|class Task\|class AuditEvent\|class ToolApproval" --include="*.py" 2>/dev/null | head -20
grep -r "NemotronClient\|NVIDIA\|nim" --include="*.py" 2>/dev/null | head -20
grep -r "feature_flag\|enabled.*false" --include="*.py" 2>/dev/null | head -20

# 5. Identificar estrutura de persistência, auth, approval, deploy, interface
find . -type d \( -name "*audit*" -o -name "*approval*" -o -name "*auth*" -o -name "*deploy*" -o -name "*health*" -o -name "*persist*" -o -name "*state*" -o -name "*cabine*" -o -name "*missao*" -o -name "*oficina*" \) 2>/dev/null | head -20

# 6. Apresentar relatório de comparação NA CONVERSA (não criar arquivos no repositório)
# Incluir:
#   - Estrutura real descoberta (linguagem, framework, ORM, testes, componentes)
#   - Mapeamento: entidades/serviços Charles já têm vs. preparação propõe
#   - Conflitos identificados (nomes colidindo, esquemas divergentes, dependências)
#   - Itens já implementados no Charles (aproveitar)
#   - Itens divergentes (adaptar especificação)
#   - Itens faltantes (implementar)
#   - Riscos/dependências descobertos

# 7. AGUARDAR AUTORIZAÇÃO EXPLÍCITA antes de qualquer alteração
# NÃO FAZER: commits, branch, testes, instalações, migrações, criação de arquivos no repositório, deploy
# NÃO IMPRIMIR credenciais, tokens, segredos ou conteúdo sensível
```

---

## Arquivos de Transferência (3 arquivos)

Estes são os arquivos a transferir para a máquina de casa:

- `nexo-preparacao-v0.1.tar.gz` — código, contratos, testes, exemplo, documentação
- `nexo-preparacao-v0.1.tar.gz.sha256` — SHA-256 do compactado
- `nexo-preparacao-v0.1-manifest.txt` — manifesto com 13 hashes individuais

**Localização no sandbox:** `~/projetos/charles-preparacao/`

**Verificação de integridade:**
```bash
sha256sum -c nexo-preparacao-v0.1.tar.gz.sha256
# depois extrair e conferir hashes individuais do manifest
```

> **Nota:** Hashes conferem **integridade** (ausência de corrupção/alteração acidental). **Não comprovam autoria** — para isso seria necessária assinatura digital (Ed25519, GPG).

---

## Decisões Técnicas da Preparação (Para Revisão na Integração)

| Decisão | Escolha | Revisar na Integração? |
|---------|---------|------------------------|
| Linguagem referência | Python 3.11+ (stdlib only) | Sim — Charles pode usar outra stack |
| IDs | UUID v4 | Sim — se Charles usa ULID/KSUID |
| Datas | ISO 8601 UTC | Sim — confirmar padrão Charles |
| Persistência referência | SQLite + In-Memory | Sim — adaptar ao ORM Charles |
| Validação | JSON Schema (doc) + código | Sim — se Charles usa Pydantic |
| Checksum cápsula | JSON canônico + SHA-256 | Sim — confirmar padrão Charles |
| IA | Interface `AIAdapter` + Mock | **Sim** — implementar `NemotronClientAdapter` |
| Cápsulas | v1.0.0, atômica, colisão rejeita | Sim — versão final Charles |
| Testes | unittest (stdlib) | Sim — integrar com pytest/vitest Charles |

---

## Riscos Identificados

1. **Conflito de schema:** Entidades NEXO podem colidir com `Mission`, `Task`, `Decision` existentes no Charles.
   - *Mitigação:* Prefixar tabelas `nexus_`; mapear na Fase 0.

2. **NemotronClient API desconhecida:** Interface `AIAdapter` assume certos métodos.
   - *Mitigação:* Adapter isola; implementar na Fase 3 com cliente real.

3. **Feature flag ausente:** Charles pode não ter sistema de flags.
   - *Mitigação:* Verificar na Fase 0; implementar se necessário.

4. **Testes Charles não rodam:** Suite pode ter dependências não instaladas.
   - *Mitigação:* Verificar comando de teste na Fase 0.

---

## Classificação Honesta do Trabalho

| Item | Classificação |
|------|---------------|
| Núcleo de domínio + validações | ✅ Implementado e testado neste ambiente |
| Repositórios (memória + SQLite) | ✅ Implementado e testado neste ambiente |
| Serviços de aplicação | ✅ Implementado e testado neste ambiente |
| Adaptador IA | ✅ Interface + Mock implementados; **real pendente** |
| JSON Schemas | ✅ Documentados; validação real no código |
| Cápsulas export/import | ✅ Implementado e testado (round-trip) |
| Demonstração ciclo A–K | ✅ Executado e verificado (memória + SQLite) |
| Testes automatizados | ✅ 35/35 OK |
| Portabilidade | 🔄 Testado no mesmo ambiente (Python 3.14.4); **outra máquina/versão pendente** |
| Integração Charles real | ⏳ **Pendente de integração** |
| Cliente Nemotron real | ⏳ **Pendente de integração** |
| Interface Charles | ⏳ **Pendente de integração** |
| Testes regressão Charles | ⏳ **Pendente de integração** |

---

**Preparação concluída.**  
**Não autoriza implementação nem implantação no Charles real.**  
**Aguardando inspeção do repositório (Fase 0) e autorização para prosseguir.**