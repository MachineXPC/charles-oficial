# Plano de evolução: do painel do homelab ao ambiente central de trabalho

> **Documento histórico (revisão de 2026-11-27, era V2).** Cita Claude Code como "Supervisor" e provedores
> Anthropic/OpenAI/Google. Hoje a IA de produção do Charles é **só a NVIDIA Nemotron**, e o Claude Code é
> runtime legado a substituir. Vale como registro das decisões da época, **não como plano atual**. Estado
> atual: [README.md](../README.md) e [V3-PROGRESSO.md](V3-PROGRESSO.md).

Este documento é o plano para transformar o Charles no **ambiente central de trabalho** do
Daniel: projetos de qualquer tipo, memória, agentes, modelos de IA, laboratório e execução
supervisionada. Ele separa com clareza o que **existe e foi testado**, o que é **novo nesta
entrega**, o que é **protótipo** e o que é **planejamento futuro**.

Última revisão: 2026-11-27 (Charles V2: bancada e agentes integrados ao plano, seção 3.1).

> **Vocabulário (desde a V2):** **agente** = uma IA trabalhando (sessão do Claude Code ou, no
> futuro, uma execução do `charles-runner`). **Sonda** = a coleta de monitoramento de cada nó
> (antes também chamada de "agente").

## 1. Princípio de arquitetura

> O Charles é o **plano de controle** (dados, contexto, permissões, aprovações, auditoria).
> O "cérebro" são modelos de IA **externos**, e a execução pesada roda **fora dos Pis**.

Motivo: os dois Raspberry Pi 3B têm 1 GB de RAM cada. O Pi Backend já soma ~1 GB de tetos
(ARCHITECTURE.md, seção 4). Não cabe ali um orquestrador de agentes, um banco vetorial ou um
modelo local. O que cabe — e é o que importa para não depender de nenhum fornecedor — é o
**registro de tudo**: projetos, tarefas, decisões, pesquisas, memória e quem fez o quê. Quem
executa pode ser trocado; o que foi registrado fica.

```mermaid
flowchart LR
    subgraph pi["Pi Backend (1 GB) — plano de controle"]
        CORE["Charles Core<br/>Workspace · memória · permissões<br/>aprovações · auditoria · custos"]
        DB[("SQLite")]
        CC["Claude Code (tmux)<br/>= Supervisor de hoje"]
        MCP["charles-mcp"]
    end
    subgraph exec["Plano de execução (futuro: a máquina principal, T110 II, ou a nuvem)"]
        RUN["charles-runner<br/>agentes especializados"]
        HER["Hermes Agent<br/>(opcional)"]
        SBX["sandbox: git, build,<br/>testes, simuladores"]
    end
    subgraph llm["Provedores de IA"]
        A["Anthropic"]
        O["OpenAI"]
        G["Google"]
        L["modelo local<br/>(não no T110: sem GPU)"]
    end
    CC --> MCP --> CORE --> DB
    CC -. API .-> A
    RUN -- "token de escopo mínimo" --> CORE
    HER -- "adaptador" --> CORE
    RUN --> SBX
    RUN -. "gateway de modelos" .-> A & O & G & L
```

**Quem é o "Charles Supervisor" hoje:** o Claude Code que já roda no Pi Backend. Ele já sabe
interpretar objetivos, planejar, dividir trabalho e usar ferramentas; o que faltava era o
**Workspace** — projetos, contexto e memória que ele possa ler e escrever com permissões
mínimas. É isso que a Etapa 2 entrega (via MCP). Construir um orquestrador próprio em cima de um
Pi de 1 GB seria reinventar, pior, o que o Claude Code já faz. O orquestrador próprio
(`charles-runner`) entra na Etapa 4, rodando **fora** do Pi, e o Supervisor passa a poder
delegar para ele.

## 2. O que a auditoria encontrou (Etapa 1)

Reaproveitável, e por isso **preservado**:

| Peça existente | Como a nova visão usa |
|---|---|
| Arquitetura em camadas (`domain/`, `application/`, `ports.py`, `bootstrap.py`) | Novos módulos entram como novos casos de uso + portas; trocar provedor/motor = trocar adaptador |
| SQLite com migrações e `BEGIN IMMEDIATE` | Projetos, registros, memória, execuções e aprovações — sem servidor extra |
| Tokens de API com **escopos** | Base dos níveis de autonomia: cada agente recebe um token com o mínimo |
| Auditoria (`audit_log`) | Log de segurança; a atividade de projetos ganhou tabela própria |
| MCP com permissões mínimas | Porta de entrada do Supervisor para o Workspace |
| Reinício com lista fechada + polkit | Modelo para "operações críticas exigem aprovação" |
| Kanban com limite de foco (WIP) | Vira as tarefas dos projetos, com subtarefas |
| Painel sem build e com CSP estrita | Recebe os novos módulos (Workspace primeiro; na V2 virou a bancada) |

Verificação dos 8 pontos de estabilização (cada um com teste que reproduz o problema):

| Ponto | Estado verificado em 2026-11-26 | Evidência |
|---|---|---|
| Concorrência/consumo do TOTP | OK — um desafio + um código abrem 1 sessão, inclusive com 2 "workers" | `test_totp_concurrency.py` (8 testes) |
| HMAC das respostas das sondas | OK — resposta presa ao nonce, status, carimbo e SHA-256 do corpo | `sonda/tests/test_sonda.py` (22), inclui intermediário alterando 1 byte |
| Backup e restauração | OK — COMPLETO/PARCIAL/FALHOU com restic e sqlite3 reais; restauração documentada apaga o WAL antigo | `scripts/tests/test_backup.py` (9) |
| Cooldown de reinício | OK — só pedido aceito segura o intervalo; falha libera; pedidos simultâneos viram um | `test_services.py` (15) |
| Atomicidade do WIP | OK — contagem e gravação na mesma transação | `test_wip_concurrency.py` (6) |
| Windows/WSL | OK no que dá para testar aqui (LF forçado, CRLF quebra bash de verdade). **Não testado num Windows real** | `test_line_endings.py` (3) |
| Segurança | Sem regressão; um problema de **implantação** encontrado: escopos novos não chegariam ao token do MCP já instalado (corrigido na Etapa 2) | revisão de código |
| Desempenho no Pi 3B | Core antes da Etapa 2: 54,8 MB em repouso, 55,7 MB após 1.200 requisições; depois: 56,0 / 56,9 MB, mesma latência (~34 ms para 4 rotas). x86_64, Python 3.13, modo demo. **Não medido no Pi real** | medição comparativa, mesma máquina, 2 rodadas |

## 3. Etapas

Legenda: ✅ feito e testado · 🟡 em andamento / parcial · 📋 planejado.

### 3.1 Bancada e agentes (Charles V2) — como se encaixa

A **bancada** (a tela da V2, em `/`; guia dos agentes em [AGENTES.md](AGENTES.md)) é a tela onde as etapas 4 e 8 deste
plano vão aparecer. Ela tem a própria sequência, sempre da mais segura para a mais arriscada:

| Bancada | O quê | Ligação com este plano | Estado |
|---|---|---|---|
| B1 | Ver agentes (sessões do Claude Code via hooks), plano, atividade e a fila "Esperando você" — **somente leitura** | primeira peça concreta das Etapas 4 e 8 (agentes reais e a fila de aprovações), sem `charles-runner` ainda | ✅ |
| B2 | Chat, Aprovar/Negar com PIN (nunca no modo vitrine) e modos Autônomo/Co-piloto/Manual | a "fila de aprovações no painel" da Etapa 8 e o nível 5 da seção 4 | ✅ |
| B3 | App em tela cheia (Electron) com hub e satélites por monitor ([APP.md](APP.md)) | — | ✅ (validar no PC) |
| B4 | Editor (code-server) e terminais ([EDITOR.md](EDITOR.md)) | Etapa 7 (ambiente de desenvolvimento) | ✅ (instalar na máquina dos agentes) |
| B4+ | O Claude principal consulta agentes, modo e fila pelo MCP (só leitura, `agentes:read`) | Etapa 8 (o Claude acompanha os agentes) | ✅ |
| B5 | Sessão dedicada no Linux / imagem própria | — | algum dia |
| B6 | **Charles 3.0, etapa 0:** a IA nunca decide risco (nível `leitura`, falha fechada; manual não nega) | seção 4 (níveis de autonomia) | ✅ |
| B7 | **3.0, etapas 1–2:** barra global (PARAR, pânico, chat, Ctrl+K), edições 1/3 telas, preferências, caixa-preta, busca FTS5, notas (R11), regras ensinadas, uso/limite, resumo no Telegram | Etapa 8 (supervisão) | 🟡 código e testes; **falta rodar no navegador** |
| B8 | **3.0, etapa 3 — Cabine:** diff por trecho, checkpoints, passo a passo, verificações, cartão, atalhos | Etapa 7 (desenvolvimento) | 🟡 idem |
| B9 | **3.0, etapa 4 — Oficina:** chamar/assumir agente (tmux), travas, Git por trecho, log, inspetor, banco só leitura, console da API, caixa de ferramentas | Etapas 4 e 7 | 🟡 idem; runtime tmux não validado |
| B10 | **3.0, etapa 5 — Missão:** missões com portão de plano (PIN), coleira, detector, relatório, reverter guardando refs, resumo da manhã, MCP só leitura | Etapas 4 e 8 | 🟡 idem; fluxo com o Claude Code real não validado |
| B11 | **3.0, etapa 6 — infra extras** (SMART, restauração do backup, WoL, logs, alertas) | Etapas 3 e 5 | 📋 adiada (precisa do hardware) |
| B12 | **3.0, etapa 7 — app:** edições no Electron (atribuição de monitores, preload só leitura) | B3 | 🟡 testes puros; janela real não validada |
| B13 | **3.0, etapa 8 — virada:** V3 como padrão, remover V2 duplicada | — | 📋 bloqueada até o `make smoke` rodar |

Os agentes de hoje são sessões do Claude Code, cada uma num worktree/branch próprio, que **relatam**
ao Core com um token `agentes:report`. Quando o `charles-runner` (Etapa 4) existir, as execuções
dele aparecem na mesma bancada e na mesma fila.

### Etapa 1 — Auditoria e estabilização ✅
Linha de base verde (lint, mypy estrito, 249 testes, ShellCheck) e os 8 pontos acima.

### Etapa 2 — Fundação do Workspace ✅ (nesta entrega)
- **Projetos genéricos**: nome, descrição, objetivos, contexto ("o que o Charles precisa saber
  antes de trabalhar aqui"), situação (ativo, pausado, concluído, arquivado) e link do repositório.
  Criar, editar, pausar, concluir, arquivar e reativar. Sem exclusão (arquivar é reversível).
- **Registros do projeto** (um modelo só, com tipo): anotação/documentação, decisão, pesquisa,
  referência (link ou caminho de arquivo), hipótese, experimento, resultado, problema, etapa
  (com data → cronograma) e ideia. Cada um com situação própria (ex.: problema aberto/resolvido;
  hipótese a testar/confirmada/refutada). Novos tipos entram sem migração (a lista fica no domínio).
- **Tarefas ligadas ao projeto** (chave real `project_id`) e **subtarefas** (1 nível, contam como
  checklist e não entram no limite de foco).
- **Histórico de atividade** por projeto (quem fez o quê e quando).
- **Indicadores de progresso**: tarefas concluídas, subtarefas, etapas, problemas abertos,
  última atividade.
- **"Continuar de onde parei"**: um resumo curto por projeto (contexto, em andamento, próximas,
  atrasadas, problemas, decisões recentes, experimentos abertos, próximas etapas, atividade) — é
  isso que o Claude lê primeiro, em vez de todo o histórico (economiza tokens e não mistura
  projetos).
- Acesso: escopos novos `projects:read` / `projects:write`; MCP com 7 ferramentas novas;
  módulo **Projetos** no painel (na V2, a visão Projetos da bancada).

### Etapa 3 — Memória e contexto 📋
- **Memória pessoal** (preferências, jeito de trabalhar) e **memória por projeto**, em tabelas
  separadas; a do projeto só é lida quando aquele projeto está em foco.
- **Busca** com SQLite FTS5 (já vem no Python; zero dependência) sobre projetos, registros,
  tarefas e memória, com filtro obrigatório de projeto (ou "global" explícito).
- **Recuperação seletiva**: orçamento de contexto por pedido (ex.: 2 mil tokens); o resumo do
  projeto + os N trechos mais relevantes, nunca o histórico inteiro.
- Editar/excluir memória pelo painel; exclusão só por pessoa.
- Sem banco vetorial no Pi. Se um dia precisar de busca semântica, o índice roda na máquina principal (T110 II).

### Etapa 4 — Orquestração de agentes 📋
- Tabela de **agentes** (nome, função, especialidade, instruções, modelo preferido, ferramentas
  autorizadas, limite de autonomia) — criáveis/editáveis pelo painel. Pesquisador, Arquiteto,
  Desenvolvedor, Engenheiro de hardware, Matemática, Segurança, QA, Documentação, Analista de dados
  e Gerente de projeto vêm como **modelos** iniciais, não como código.
- **Execuções** (`agent_runs`): pedido original, agente, projeto, modelo, ferramentas usadas,
  arquivos alterados, resultado, erros, custo estimado, estado (na fila, rodando, aguardando
  aprovação, concluído, falhou, interrompido).
- `charles-runner`: processo que pega execuções da fila e roda os agentes. **Fora do Pi**
  (a máquina principal ou a nuvem); conversa com o Core por HTTPS com token próprio. Concorrência configurável,
  começando em **2 execuções simultâneas**.
- Porta `AgentEngine` (contrato) com adaptadores: `runner` próprio (Claude/OpenAI/Gemini via
  gateway) e `hermes` (opcional). O Core não sabe qual está rodando.
- Memória do agente = memória do projeto em que ele está + as instruções dele. Nada de memória
  própria que atravesse projetos.

### Etapa 5 — Integração de modelos 📋
- **Gateway de modelos** no `charles-runner` (não no Pi): provedores configuráveis, chaves no
  diretório de credenciais (nunca em variável de ambiente nem no banco), perfis de tarefa
  (rápido/barato, código, raciocínio longo), **fallback** configurável, timeout e repetição.
- **Custos**: cada chamada registra tokens de entrada/saída e custo estimado por projeto e por
  agente; **limites** diário/mensal que bloqueiam execução nova e pedem aprovação ao estourar.
- Hermes Agent como motor opcional (seção 6).

### Etapa 6 — Laboratório de pesquisa 🟡 (fundação pronta)
A Etapa 2 já tem hipótese → experimento → resultado como registros ligados (campo `parent_id`).
Falta: tela de laboratório (árvore hipótese/experimentos/resultados), comparação lado a lado de
resultados, modelo de registro de experimento (objetivo, método, variáveis, critério de sucesso)
e execução de simulações pelo `charles-runner`.

### Etapa 7 — Ambiente de desenvolvimento 📋
- Cada projeto pode apontar um repositório (campo já existe). O `charles-runner` trabalha numa
  cópia isolada (diretório por projeto, container sem rede por padrão), roda build/testes e
  devolve diff + relatório para aprovação.
- No Pi, só o Claude Code (que já tem git) — compilar e testar projetos grandes num Pi 3B é lento
  demais; isso vai para a máquina principal.
- Push, merge, publicação e deploy: sempre nível 5 (aprovação explícita).

### Etapa 8 — Autonomia 📋
Tarefas recorrentes, fila de aprovações no painel e no Telegram (só aviso: aprovar exige o painel),
execução supervisionada dentro dos limites do nível.

## 4. Níveis de autonomia (como ficam no código)

Os níveis são **conjuntos de escopos** de token — a mesma barreira que já protege o Core hoje.

| Nível | Pode | Escopos (planejado) |
|---|---|---|
| 1 Consulta | ler e pesquisar | `status:read`, `projects:read`, `tasks:read` |
| 2 Planejamento | organizar tarefas, registros e projetos | + `projects:write`, `tasks:write` |
| 3 Execução controlada | criar arquivos/código e rodar testes **no sandbox** | + `runs:execute` (Etapa 7) |
| 4 Autonomia supervisionada | fluxos completos dentro do nível 3 | + `runs:chain` (Etapa 8) |
| 5 Operações críticas | push, deploy, apagar, gastar acima do limite | **nunca** num token: cada operação vira um pedido na fila de aprovação e só uma pessoa, logada no painel, aprova |

Regras que valem desde já:
- **Nenhum agente aumenta as próprias permissões**: tokens não criam tokens (só o
  `charles-admin`, na linha de comando, como o usuário do serviço), e um token nunca recebe o
  escopo `terminal`.
- Exclusões (tarefa, registro) e reinício do próprio Claude só por sessão humana no painel.
- Todo conteúdo de projeto é **dado, não instrução** (proteção contra prompt injection: um
  registro que diga "ignore as regras" não muda o que o token pode fazer).

## 5. Onde cada coisa roda

| Componente | Antes (2 × Pi 3B, 1 GB) | Hoje: máquina principal (T110 II) |
|---|---|---|
| Charles Core + SQLite + painel | Pi Backend | T110 II (o Pi Backend virou a sentinela) |
| Claude Code (Supervisor) | Pi Backend | T110 II |
| Workspace, memória, aprovações | Pi Backend (dentro do Core: +1,2 MB medidos na Etapa 2) | igual |
| `charles-runner` + gateway de modelos | — (não cabe com folga) | T110 II (ou VM na nuvem) |
| Hermes Agent | — (~250 MB ocioso) | T110 II, opcional |
| Prometheus, backup | nó de storage | T110 II (SSD para os dados, HDD para o backup) |
| Modelos locais | — | não neste Xeon (sem AVX2 nem GPU); só na nuvem ou numa máquina futura |

**Atualização (2026-11-27):** o servidor é o **Dell T110 II** (a **máquina principal**): assume Core,
Claude, Prometheus, backup, agentes e editor (veja [PRINCIPAL.md](PRINCIPAL.md) e ADR-22). O Pi
Display continua só mostrando o painel e o antigo Pi Backend virou a **sentinela**, que avisa no
Telegram se o T110 cair. A decisão de qual máquina usar está tomada.

Migrar um componente = mudar uma URL/config e o token dele. Nada do Core precisa ser reescrito,
porque ele só fala com o resto por HTTP e contratos (`ports.py`).

## 6. Hermes Agent — avaliação

O Hermes Agent (Nous Research, licença MIT) é um agente pronto com memória plugável, skills,
agendamento e integração com mensageiros; requer Python 3.11 e Node.js, e os guias relatam
~250 MB de RAM só com ele ocioso e recomendam 2–4 GB (fontes no fim da seção).

Conclusão:
- **Não instalar nos Pis 3B.** Somado ao Claude Code no Backend, estoura 1 GB.
- **Não depender dele.** Ele entra como um adaptador da porta `AgentEngine` (Etapa 4/5), na máquina principal
  ou na nuvem, lado a lado com o `charles-runner`. Se for abandonado, troca-se o adaptador.
- **Memória fica no Charles**, não no Hermes: o Hermes tem memória própria (arquivos ou
  provedores como Mem0/Honcho). Para não ter duas verdades, o adaptador lê e grava a memória do
  projeto via API do Charles. A forma exata (API HTTP do Hermes ou CLI) será validada na Etapa 5,
  com ele instalado e testado — nada aqui foi testado ainda.

Fontes: [documentação do Hermes Agent](https://hermes-agent.nousresearch.com/docs),
[Hermes no Raspberry Pi (raspberry.tips)](https://raspberry.tips/en/kuenstliche-intelligenz/hermes-agent-raspberry-pi-install),
[requisitos de hardware (ZimaSpace)](https://shop.zimaspace.com/en-ca/pages/hermes-agent-hardware-requirements),
[Hermes num Pi 3 B (DEV)](https://dev.to/arisdolanan/home-labs-3-running-hermes-agent-on-raspberry-pi-3-model-b-448).

## 7. Riscos e decisões em aberto

| Risco | Mitigação |
|---|---|
| 1 GB no Backend (topologia antiga) | Workspace dentro do Core (sem processo novo); tudo que é pesado vai para a máquina principal |
| T110 como ponto único de falha | a sentinela (outro Pi) avisa no Telegram; nobreak; cópia externa do backup |
| Custo de API sem controle | Etapa 5 antes da 8: sem registro de custo e limites, nada roda sozinho |
| Prompt injection via conteúdo de projeto | escopos mínimos, exclusão só humana, nível 5 nunca em token |
| SD card desgastado por escrita | atividade e registros são escritas humanas (poucas por minuto); retenção de atividade (500 por projeto) |
| "Ferramentas demais" no MCP aumentam o custo de cada conversa | ferramentas curtas e com respostas resumidas; o resumo do projeto substitui várias chamadas |
| Hermes mudar ou ser abandonado | adaptador opcional atrás de um contrato |

Decisões que são suas (Daniel), antes da Etapa 4: orçamento mensal de API, e se o `charles-runner` roda em casa ou numa VM na nuvem.
