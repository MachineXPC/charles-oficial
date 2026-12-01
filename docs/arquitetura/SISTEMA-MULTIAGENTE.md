# Sistema Multiagente do Charles V3 — FASE 2

## Visão Geral

O Sistema Multiagente implementa a arquitetura Planner → Executor → Reviewer com orquestração centralizada, persistência completa e recuperação após reinicialização.

## Componentes Principais

### 1. PlannerService (`application/planner.py`)
**Responsabilidade**: Transformar objetivos em planos estruturados e executáveis.

- Decomposição de objetivos em tarefas para Planner/Executor/Reviewer
- Identificação de dependências entre tarefas
- Definição de critérios de aceitação
- Ferramentas permitidas: `ler_contexto`, `consultar_estado`, `propor_plano`
- Não executa ações externas

### 2. ExecutorService (`application/executor.py`)
**Responsabilidade**: Executar as etapas autorizadas de um plano.

- Verifica dependências antes de executar
- Usa somente ferramentas permitidas
- Registra resultados e evidências
- Comunica falhas ao orquestrador
- Ferramentas permitidas: `ler_contexto`, `consultar_estado`, `coordenar_agentes`, `executar_ferramenta`, `gerar_relatorio`

### 3. ReviewerService (`application/reviewer.py`)
**Responsabilidade**: Avaliar criticamente o resultado produzido pelo Executor.

**REGRA CRÍTICA**: Nunca aprova automaticamente. Sempre exige evidências.

- Analisa evidências contra critérios de aceitação
- Identifica inconsistências, resultados incompletos, possíveis erros
- Retorna decisão estruturada: `aprovado` | `reprovado` | `inconclusivo`
- Se evidências insuficientes → REPROVADO ou INCONCLUSIVO
- Ferramentas permitidas: `ler_contexto`, `consultar_estado`, `explicar_falha`, `gerar_relatorio`

### 4. MultiAgentOrchestrator (`application/orquestrador.py`)
**Responsabilidade**: Coordenar todo o ciclo de vida de uma missão multiagente.

- Recebe objetivo → cria missão → aciona Planner → valida plano
- Verifica aprovação humana para tarefas de risco
- Executa tarefas respeitando dependências (ordem topológica)
- Gerencia loop Executor → Reviewer com limite de rodadas
- Implementa limites configuráveis:
  - Máximo de tentativas por tarefa (padrão: 3)
  - Máximo de rodadas de revisão (padrão: 3)
  - Timeout por tarefa (padrão: 30 min)
  - Timeout de missão (padrão: 24h)
  - Máximo de tarefas simultâneas (padrão: 5)
- Recuperação automática após reinicialização
- Cancelamento de planos em andamento

## Persistência (Migração 024)

### Tabelas Criadas

1. **`multiagente_planos`** — Planos multiagente com versionamento
2. **`multiagente_tarefas`** — Tarefas individuais por papel (planner/executor/reviewer)
3. **`multiagente_execucoes`** — Histórico de cada tentativa de execução
4. **`multiagente_revisoes`** — Resultados das avaliações do Reviewer
5. **`multiagente_historico`** — Transições de estado (plano e tarefas)
6. **`multiagente_limites`** — Limites configuráveis do orquestrador

### Recuperação Após Reinicialização

- Identifica planos em estados não-finais (`executando`, `em_revisao`, `validando`, `aguardando_aprovacao`, `aprovado`)
- Marca execuções incompletas como `cancelada`
- Tarefas de executor → falharam (requer revisão humana)
- Tarefas de planner → retornam a `ocioso` (podem retomar)
- Re-inicia orquestração para planos que estavam `executando`

## Máquina de Estados

### Estados do Plano (`EstadoPlanoMultiagente`)
```
CRIADO → VALIDANDO → AGUARDANDO_APROVACAO → APROVADO → EXECUTANDO → EM_REVISAO → CONCLUIDO
                ↓              ↓                    ↓            ↓            ↓
             FALHOU        REPROVADO           CANCELADO    FALHOU      REPROVADO
```

### Estados da Tarefa (`EstadoTarefaAgente`)
```
OCIOSO → PLANEJANDO/EXECUTANDO → AGUARDANDO_APROVACAO → CONCLUIDO
                              ↓
                            FALHOU / CANCELADO
```

### Transições Válidas
- Validadas por `validar_transicao_plano()` e `validar_transicao_tarefa()`
- Bloqueio de transições inválidas
- Histórico completo em `multiagente_historico`

## Segurança e Permissões

### Princípio do Menor Privilégio
- **Planner**: Apenas ferramentas de leitura e planejamento
- **Executor**: Ferramentas de execução, coordenação, relatórios
- **Reviewer**: Apenas ferramentas de leitura, análise, relatórios

### Aprovação Humana
- Obrigatória para tarefas de executor que usam `executar_ferramenta` ou `coordenar_agentes`
- Validada via PIN no servidor (aproveitando mecanismo existente)
- Store de aprovações: `AprovacaoFerramentaMemoria` (demo) / SQLite (produção)

### Auditoria
- Todas as transições, execuções e revisões auditadas
- Rastreabilidade completa: quem, quando, o quê, resultado

## Integração com Nemotron

### Cliente Compartilhado
- Um único `NemotronClient` (com resiliência: circuit breaker, backoff, retry-after, concorrência)
- Reutilizado por Planner, Executor, Reviewer, Orquestrador

### Serviços Especializados
Cada serviço cria seu próprio `NemotronService` com:
- Ferramentas filtradas por papel
- Serviços opcionais (None para Planner/Reviewer: oficina, agentes, controle)
- Mesmos parâmetros de resiliência e configuração

### Prompts Especializados
- `PROMPT_PLANNER`: Foco em decomposição, dependências, critérios
- `PROMPT_EXECUTOR`: Foco em execução autorizada, validação, evidências
- `PROMPT_REVIEWER`: Foco em avaliação crítica, NUNCA aprovação automática

## API Endpoints

### Orquestrador (`/api/v1/nemotron/orquestrador/`)
- `POST /objetivo` — Cria plano multiagente e inicia orquestração
- `POST /{plano_id}/aprovar` — Aprova plano aguardando autorização
- `POST /{plano_id}/rejeitar` — Rejeita plano com justificativa
- `POST /{plano_id}/cancelar` — Cancela plano em andamento
- `GET /{plano_id}/status` — Status consolidado do plano e tarefas
- `POST /recuperar` — Recupera planos interrompidos após restart

## Configuração (core.toml)

```toml
[agentes]
# Limites do orquestrador multiagente
max_tentativas_execucao = 3
max_rodadas_revisao = 3
timeout_tarefa_segundos = 1800
timeout_missao_segundos = 86400
max_tarefas_simultaneas = 5
max_acoes_por_tarefa = 50
max_minutos_por_tarefa = 30

# Parâmetros Nemotron (compartilhados)
nemotron_max_retries = 3
nemotron_backoff_base_seconds = 1.0
nemotron_backoff_max_seconds = 30.0
nemotron_backoff_jitter = 0.1
nemotron_circuit_breaker_threshold = 5
nemotron_circuit_breaker_timeout_seconds = 30.0
nemotron_max_concurrent_requests = 5
nemotron_timeout_seconds = 60.0
nemotron_max_iteracoes = 3
nemotron_continuacao_explicita = true
```

## Testes

### Cobertura
- **Planner**: Planejamento simples, complexo, dependências, plano inválido, resposta malformada
- **Executor**: Execução válida, falha, timeout, ferramenta inexistente/não autorizada, args inválidos, dependência não concluída, tentativa duplicada
- **Reviewer**: Aprovação com evidências, reprovação sem evidências, resultado incompleto, resposta malformada, divergência critérios, tentativa de auto-aprovação
- **Orquestrador**: Ciclo completo, falha planner, falha executor, reprovação reviewer, nova tentativa, limite tentativas, aprovação humana, cancelamento, timeout, concorrência, recuperação pós-restart
- **Persistência**: Salvar/recuperar planos, tarefas, histórico, missão interrompida, integridade referencial

### Execução
```bash
cd core && .venv/bin/pytest tests/ -k multiagente -v
cd core && .venv/bin/pytest tests/ -v  # Suite completa (690 testes)
```

## Limitações Conhecidas

1. **Aprovação Humana Assíncrona**: Endpoint `/aprovar` existe mas notificação em tempo real via WebSocket não implementada
2. **Métricas de Custo**: Tokens/consumo Nemotron não rastreados por operação
3. **Paralelismo de Tarefas Independentes**: Limitado pelo semáforo global; poderia ser por papel
4. **Replanejamento Automático**: Não implementado; requer intervenção humana via `rejeitar_plano` + novo objetivo

## Próximos Passos (Fase 3+)

1. Substituir `RuntimeTmux` por `RuntimeNemotron` nativo
2. Integrar NEXO para missões estruturadas com alternativas/hipóteses
3. Implementar autorregeneração completa (detecção → correção → deploy)
4. Dashboard de métricas multiagente (Grafana)
5. Code signing e distribuição Electron