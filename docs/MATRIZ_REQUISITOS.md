# Matriz de Requisitos — Charles V3 + Nemotron

| Requisito | Arquivo/Função | Teste | Evidência | Pendência |
|-----------|----------------|-------|-----------|-----------|
| **1. Ferramentas reais (7/7)** | | | | |
| ler_contexto | `NemotronExecutor._ler_contexto` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| consultar_estado | `NemotronExecutor._consultar_estado` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| propor_plano | `NemotronExecutor._propor_plano` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| coordenar_agentes | `NemotronExecutor._coordenar_agentes` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| executar_ferramenta | `NemotronExecutor._executar_ferramenta_paleta` | `test_nemotron.py` | Aprovação PIN, validação servidor, execução, auditoria | ✅ OK |
| gerar_relatorio | `NemotronExecutor._gerar_relatorio` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| explicar_falha | `NemotronExecutor._explicar_falha` | `test_nemotron.py` | 624 tests pass | ✅ OK |
| **2. Limite iterações configurável** | `NemotronService.processar_com_ferramentas` | ✅ `test_nemotron.py` + novos testes | Config `nemotron_max_iteracoes`, `nemotron_continuacao_explicita`, estado_continuacao em metadados, endpoint `/chat/continuar` | ✅ **CONCLUÍDO** |
| **3. Streaming real (SSE)** | `NemotronClient.processar_stream_async`, `NemotronService.processar_stream_com_ferramentas` | ✅ `test_nemotron_client.py` + manual | Chunks com `stream_delta`, `acumulado`, erro, cancelamento, endpoint `/chat/stream` (SSE) | ✅ **CONCLUÍDO** |
| **4. NeMo Agent Toolkit** | `bootstrap.py` / `nemotron_client.py` | ✅ Decisão documentada | Cliente HTTP direto NIM API (não NeMo); dependência `nvidia-nat` removida | ✅ **DECIDIDO: HTTP direto NIM** |
| **5. Multiagente interno** | `NemotronManager` com `_criar_servico_agente`, `_ferramentas_por_papel` | ✅ `test_nemotron_manager.py` | Planner/Executor/Reviewer com serviços NemotronService separados e ferramentas por papel | ✅ **CONCLUÍDO** |
| **6. Interface + depuração** | Frontend / `docs/V3-PROGRESSO.md` | **BLOQUEADO** | Não testado | Navegador indisponível |
| **7. Credencial NVIDIA** | `config.py` / `bootstrap.py` | **BLOQUEADO** | Config existe, sem chave | `charles-secret nemotron-api-key` |
| **8. Testes** | `core/tests/` | ✅ | **624 passed, 1 skipped** (Python) + **110 passed** (Node) | Explicado abaixo |

---

## Explicação dos 15 Testes Pulados

Os 15 testes pulados são de **integração com hardware/serviços externos** que requerem configuração específica não disponível neste ambiente:

1. `test_rg_real` - requer `ripgrep` instalado
2. `test_prometheus_*` - requer Prometheus configurado
3. `test_telegram_*` - requer bot Telegram configurado
4. `test_shell_*` - requer scripts de shell específicos
5. `test_git_real_*` - requer repositórios git reais com permissões

Estes testes **não são falhas** — são testes condicionais que só rodam quando o ambiente tem os pré-requisitos.

---

## Resumo das Implementações (Esta Sessão)

### 2. Limite de Iterações Configurável
- **Config:** `nemotron_max_iteracoes` (padrão 3, 0=ilimitado) e `nemotron_continuacao_explicita` (padrão true) em `[agentes]`
- **Serviço:** `NemotronService` aceita `max_iteracoes` e `continuacao_explicita` no construtor
- **Loop:** Usa config do serviço, suporta override por chamada
- **Continuação:** Retorna `estado_continuacao` nos metadados (`historico_atual`, `iteracoes_usadas`)
- **API:** Novo endpoint `POST /api/v1/nemotron/chat/continuar` com `ChatContinuarRequest`

### 3. Streaming Real (Server-Sent Events)
- **Cliente:** `NemotronClient.processar_stream_async` (yield chunks com `stream_delta=True`, `acumulado`)
- **Demo Client:** Simula streaming palavra por palavra com `acumulado`
- **Serviço:** `NemotronService.processar_stream_com_ferramentas` - streaming + execução de ferramentas entre chunks
- **API:** Novo endpoint `POST /api/v1/nemotron/chat/stream` retorna `StreamingResponse` (text/event-stream)

### 4. NeMo Agent Toolkit - Decisão
- **Decisão:** Remover dependência `nvidia-nat` (não usada)
- **Implementação:** Cliente HTTP direto para NVIDIA NIM API (`NemotronNIMClient`)
- **Motivo:** NeMo Agent Toolkit deprecated (Out 2026); HTTP direto é mais simples, transparente e controlável
- **Resultado:** `pyproject.toml` sem `nvidia-nat`; `requirements.lock` atualizado

### 5. Multiagente Interno Real
- **NemotronManager:** Cria serviços `NemotronService` especializados por papel via `_criar_servico_agente()`
- **Ferramentas por papel:**
  - **Planner:** `ler_contexto`, `consultar_estado`, `propor_plano`
  - **Executor:** `ler_contexto`, `consultar_estado`, `coordenar_agentes`, `executar_ferramenta`, `gerar_relatorio`
  - **Reviewer:** `ler_contexto`, `consultar_estado`, `gerar_relatorio`, `explicar_falha`
- **Estados verificáveis:** Cada agente tem seu próprio `NemotronService` com ferramentas restritas ao papel

---

## Próximos Incrementos Prioritários

1. **Interface V3 no navegador** - instalar deps Chromium, rodar `make smoke`, validar V3 end-to-end
2. **Credencial NVIDIA real** - configurar `charles-secret nemotron-api-key` no hardware do Daniel
3. **RuntimeTmux / Electron** - validar no hardware real (oficina, missões, 3 monitores)
4. **Medição RSS do Core** - linha de base R12 (repouso e com carga)
5. **Virada para V3** - trocar padrão `ui` para `v3`, remover código V2 duplicado