# Arquitetura do Charles V2

> **Nota (2026-12-08):** este documento descreve a arquitetura da era V2, em que a sessão e os agentes são
> Claude Code. Isso é o que o código ainda faz hoje, mas é **runtime legado a substituir** (a IA de produção
> do Charles V3 é só a NVIDIA Nemotron; o runtime novo ainda não foi decidido). Estado atual:
> [README.md](../README.md).

Este documento explica **como o Charles é montado e por quê**. Cada decisão importante tem um
registro (ADR) no fim, com o motivo e o que foi descartado.

## 1. Visão geral

Duas topologias, escolhidas no `cluster.env` (`CHARLES_TOPOLOGY`) e com os mesmos scripts e modelos:

- **`principal` (a de hoje): três máquinas.** O **Dell T110 II** é o servidor e faz tudo, menos a tela:
  Core, painel, Caddy, sessão do Claude, MCP, Prometheus, blackbox, backup, **agentes** e **editor**. O
  **Pi Display** só mostra o painel. O **Pi Sentinela** (o antigo Pi Backend, opcional) vigia o T110 e
  avisa no Telegram se ele parar de responder. Guia: [PRINCIPAL.md](PRINCIPAL.md); decisão: ADR-22.
- **`tres-nos` (a original, continua funcionando):** Pi Backend, Pi Display e um nó de storage, cada
  um com um papel só, como na tabela abaixo.

```mermaid
flowchart LR
    subgraph casa["Rede da casa (LAN) — nada exposto à internet"]
        PC["Seu PC / celular<br/>(navegador ou app)"]
        subgraph display["Pi Display"]
            K["Chromium kiosk"]
            AD["sonda"]
        end
        subgraph principal["Máquina principal (T110 II)"]
            CAD["Caddy :443"]
            CORE["Charles Core"]
            TMUX["tmux → Claude Code<br/>(usuário charles)"]
            AG["agentes + code-server<br/>(usuário agentes)"]
            PROM["Prometheus + blackbox<br/>(127.0.0.1)"]
            RES[("restic → HDD")]
            SS["sonda"]
        end
        subgraph sentinela["Pi Sentinela"]
            SEN["charles-sentinela<br/>(vigia o /healthz)"]
            SA["sonda"]
        end
    end
    K -- HTTPS --> CAD
    PC -- HTTPS --> CAD
    CAD --> CORE
    CAD -- "/terminal, /editor/" --> TMUX
    CAD -- "/editor/" --> AG
    AG -- "hook (HTTPS local)" --> CAD
    CORE -- "HTTP local" --> PROM
    CORE -- "HMAC" --> SS
    CORE -- "HMAC" --> AD
    PROM -- "coleta :9100" --> display
    PROM -- "coleta :9100" --> sentinela
    CORE -- "HMAC" --> SA
    SEN -- "HTTPS /healthz" --> CAD
    SEN -. "se o T110 cair" .-> TG(("Telegram"))
```

Topologia de 3 aparelhos (a original):

| Nó | Hardware | Papel | Como roda |
|---|---|---|---|
| **Pi Backend** | Raspberry Pi (1 GB basta) + microSD | Cérebro: API, painel, sessão do Claude | serviços nativos (systemd) |
| **Pi Display** | Raspberry Pi (1 GB basta) + microSD + monitor | Cara: mostra o painel em tela cheia | X mínimo + Chromium kiosk |
| **Nó de storage** | qualquer Raspberry Pi 3B (1 GB), Wyse 3040 (2 GB) ou mini PC x86 — com **2 discos separados** (dados e backup) | Memória: métricas, monitor de internet, backup (e o drive, depois) | Docker Compose |

O git do Daniel fica no **GitHub**; o Charles não hospeda repositórios.

```mermaid
flowchart LR
    subgraph casa["Rede da casa (LAN) — nada exposto à internet"]
        PC["Seu PC / celular<br/>(navegador)"]
        subgraph display["Pi Display"]
            K["Chromium kiosk"]
            AD["sonda"]
        end
        subgraph backend["Pi Backend"]
            CAD["Caddy :443<br/>(HTTPS)"]
            CORE["Charles Core<br/>API + painel"]
            TTYD["ttyd<br/>(socket UNIX)"]
            TMUX["tmux → Claude Code"]
            MCP["charles-mcp"]
            AB["sonda"]
            DB[("SQLite")]
        end
        subgraph storage["Nó de storage"]
            CAS["Caddy :443"]
            PROM["Prometheus"]
            BB["blackbox<br/>(internet)"]
            RES[("restic<br/>disco de backup")]
            AS["sonda"]
        end
    end
    K -- HTTPS --> CAD
    PC -- HTTPS --> CAD
    CAD --> CORE
    CAD -- "forward_auth" --> CORE
    CAD --> TTYD --> TMUX
    TMUX --> MCP -- "token de escopo mínimo" --> CORE
    CORE --> DB
    CORE -- "HTTPS + senha" --> CAS --> PROM
    PROM --> BB
    CORE -- "HMAC" --> AB
    CORE -- "HMAC" --> AD
    CORE -- "HMAC" --> AS
    PROM -- "coleta :9100" --> backend
    PROM -- "coleta :9100" --> display
    TMUX -. "API da Anthropic" .-> NET(("internet"))
```

**Fluxo típico:** o Chromium do Display pede `https://charles.home.arpa`. O Caddy do Backend termina
o HTTPS e repassa ao Core. O painel consulta a API e ouve o fluxo ao vivo (SSE); o Core junta dados do
Prometheus (na máquina principal, ou no nó de storage) e das sondas de cada nó, e devolve tudo pronto para desenhar.
O terminal do painel é um `iframe` para o ttyd, que está preso dentro do tmux onde o Claude Code roda.

## 2. Componentes

### 2.1 Charles Core (`core/`)

API HTTP em Python (FastAPI) que também serve o painel (a bancada). Organizado em **camadas** (arquitetura
limpa / hexagonal): as setas de dependência só apontam para dentro.

```
api/              ← HTTP: rotas, validação de entrada, cookies, cabeçalhos de segurança
application/      ← casos de uso: o que o sistema faz (login, visão geral, tarefas, internet, avisos...)
  ports.py        ← CONTRATOS (interfaces) que a infraestrutura precisa cumprir
domain/           ← regras puras: saúde dos nós, limite de foco, escopos, validações
infrastructure/   ← detalhes: SQLite, Prometheus, sondas, GeoIP, Argon2, TOTP, systemd, Telegram
bootstrap.py      ← raiz de composição: o ÚNICO lugar que liga contratos a implementações
```

Por que isso importa na prática:

- **Testável sem hardware.** As regras (domínio) e os casos de uso são testados com dublês; não é
  preciso Pi, Prometheus nem rede. São 474 testes (cerca de 1 min; os de backup usam restic de verdade).
- **Trocar uma peça não espalha mudança.** O "modo demo" é só outro conjunto de adaptadores
  ligado no `bootstrap.py` — nenhuma regra de negócio sabe que ele existe.
- **Falha parcial não derruba o painel.** Se o Prometheus ou uma sonda cair, o caso de uso
  devolve dados parciais e marca a fonte como degradada (o painel mostra "fonte indisponível").

Outros pontos do Core:

- **Cache com "single-flight"** (`application/cache.py`): se o Display e seu PC pedem a visão
  geral ao mesmo tempo, só uma consulta vai ao Prometheus.
- **SQLite em WAL**, uma conexão por operação. O "visto por último" das sessões só é gravado no
  máximo 1×/min — menos escrita no cartão SD.
- **Log só de erros e requisições lentas**, em JSON (uma linha por evento): o painel consulta a
  API o tempo todo e logar tudo desgastaria o SD.
- **Monitor de internet** (`domain/internet.py`): o blackbox_exporter mede; o Core *diagnostica*.
  A regra central separa as causas, porque cada uma pede uma ação diferente: roteador sem resposta
  → problema em casa; roteador ok e nada lá fora → operadora; ping ok e DNS falhando → trocar o DNS.
  Quedas são contadas numa série "a internet caiu em algum momento deste bloco?"
  (`min_over_time`), e buracos na medição contam como "sem dados", nunca como queda.
- **Avisos** (`application/notifications.py`): um ciclo de fundo a cada 30 s, dentro do próprio
  processo do Core (1 worker, sem duplicatas). Avisa **mudanças** (começou/resolveu), com carência
  de 2 min antes de dar algo como resolvido. O estado e a fila de saída ficam no SQLite: reiniciar
  não repete avisos, e sem internet nada se perde.
- **Reinício de serviços** (`application/services.py`): lista fechada no código *e* numa regra do
  polkit — o Core pede `systemctl restart` sem nunca ser root.

### 2.1.1 Workspace (projetos) — Etapa 2 do [plano de evolução](ROADMAP.md)

Infraestrutura genérica para qualquer tipo de projeto (software, hardware, pesquisa, estudos...),
dentro do próprio Core — sem processo novo nem dependência nova (o Pi Backend não tem RAM sobrando):

| Peça | Onde | O que guarda |
|---|---|---|
| `projects` | migração 006 | nome (único, sem diferenciar maiúsculas/acentos), descrição, objetivos, contexto, situação, repositório |
| `tasks.project_id` / `tasks.parent_id` | migração 006 | tarefa ligada ao projeto por chave real; subtarefas (1 nível) |
| `project_entries` | migração 006 | registros tipados: anotação, decisão, pesquisa, referência, hipótese, experimento, resultado, problema, etapa, ideia |
| `project_activity` | migração 006 | quem fez o quê (últimos 500 por projeto) |
| `domain/projects.py` | domínio | regras: validação, tipos, situações com nome por tipo, links seguros, projeto arquivado congela |
| `application/workspace.py` | aplicação | casos de uso, indicadores e o **resumo** ("continuar de onde parei") |

Decisões:
- **Um modelo de registro com tipo**, não uma tabela por assunto: documentação, decisões, pesquisas,
  laboratório e problemas são o mesmo objeto com nomes diferentes. Os tipos ficam numa lista do
  domínio (o banco não restringe o tipo): um tipo novo não exige migração.
- **Resumo com tamanho fixo** em vez de "todo o histórico": é o que o Claude lê primeiro; economiza
  tokens e nunca mistura projetos.
- **Compatível com a versão anterior**: o rótulo de texto das tarefas (`tasks.project`) continua
  espelhando o nome do projeto, então voltar ao Core antigo não perde rótulos. Digitar um projeto
  novo numa tarefa continua funcionando (cria o projeto).
- Contagem do limite de foco: só tarefas principais (subtarefas são o checklist de uma tarefa).

### 2.2 Sonda (`sonda/charles_sonda.py`)

Um arquivo, **só biblioteca padrão do Python**, rodando em cada nó como usuário sem privilégio.
Responde uma pergunta (`GET /v1/snapshot`), somente leitura:

- conexões TCP estabelecidas (lidas de `/proc/net/tcp` e `tcp6`), com direção entrada/saída;
- bloqueios do fail2ban (arquivo que uma ação do fail2ban escreve);
- se há um processo `claude` do usuário configurado, e desde quando.

Cada requisição exige assinatura **HMAC-SHA256** de `método + caminho + carimbo de tempo + nonce`.

### 2.3 Servidor MCP (`mcp/`)

Processo que o Claude Code inicia (stdio). Expõe 22 ferramentas: status, histórico de um nó,
internet, rede, armazenamento, listar/criar/editar/mover/concluir tarefa (e subtarefa), listar e
reiniciar serviços, 7 do Workspace (listar projetos, resumo do projeto, criar/editar projeto,
registrar, listar e editar registros) e 3 dos agentes, **só leitura** (agentes e modo, a fila
"Esperando você", atividade). Fala com o Core usando um token com escopos
`status:read, network:read, tasks:read, tasks:write, services:restart, projects:read, projects:write, agentes:read`
— **sem** terminal, sem administração e sem apagar tarefas, registros ou projetos. O Claude não pode reiniciar a própria sessão (só uma pessoa,
pelo painel) nem decidir pelos agentes ou trocar o modo: `agentes:decide` não existe em token
nenhum.

### 2.4 Painel — a bancada da V2 (`web/`)

HTML + CSS + JavaScript puro (módulos ES), **sem etapa de build e sem nada de terceiros**:
nada para baixar da internet e compatível com uma CSP estrita. Uma página só (`/`) com login (com
2FA), bloqueio (PIN) e o hub: barra de visões (Bancada, Terminal, Tarefas, Projetos, Infra), coluna
fixa com status geral, cluster 3D e globo, e a fila "Esperando você" sempre à vista. Na Infra: nós
(barras + mini-gráfico de CPU; clique abre o histórico e os serviços), internet (com detalhes),
armazenamento/backup, alertas e conexões. Bloqueado, o painel vira **vitrine**: o teclado do PIN
aparece, só a Infra fica e o resto some da página (não só da vista). Gráficos em SVG próprio
(`charts.js`), com dica, teclado e tabela equivalente. Os módulos de cada função (`js/panels/`) são
os da V1 com o visual novo; o controlador (`js/main.js`) e os dados ao vivo (`js/store.js`, SSE) são
da bancada. Endereços da V1/bancada antiga (`/bancada/...`) redirecionam para a V2.

O globo é uma **projeção ortográfica desenhada em canvas 2D** (contornos Natural Earth, 55 KB),
limitada a ~15 quadros/s, pausada quando a aba some ou a tela bloqueia.

### 2.5 Infraestrutura de apoio

- **Caddy** (backend e storage): HTTPS com autoridade certificadora interna, renovação
  automática, restrição à LAN, e no backend o `forward_auth` do terminal.
- **Prometheus** + regras de alerta (22, com testes `promtool`) + **node_exporter** em cada nó,
  com coletores de atualizações pendentes (`apt`) e um coletor próprio de subtensão do Raspberry Pi.
- **blackbox_exporter** no storage (a máquina principal, ou o nó de storage): ping no roteador, ping e HTTPS lá fora, DNS do roteador
  e da Cloudflare, a cada 30 s (menos de 1 MB por dia de tráfego).
- **restic**: backup criptografado e deduplicado, no disco de backup (separado do de dados).

### 2.6 Garantias de concorrência e integridade

Revisão de 2026-11 (cada item tem teste que reproduz o problema e prova a correção):

| Onde | Garantia | Como |
|---|---|---|
| 2FA (TOTP) | um desafio e um código abrem **uma** sessão, mesmo com pedidos simultâneos | desafios no SQLite (migração 004); conferir + avançar contador + consumir numa transação `BEGIN IMMEDIATE` |
| Kanban | o limite de "Fazendo" nunca é ultrapassado | contagem e gravação na mesma transação; editar uma tarefa não mexe na coluna (só "mover" muda, e confere o limite) |
| Sondas | resposta autêntica e desta requisição | HMAC da resposta ligado ao nonce, status, carimbo e SHA-256 do corpo (SECURITY.md) |
| Backup | nada de "sucesso" falso | COMPLETO / PARCIAL / FALHOU, banco do Core obrigatório e conferido, retenção só após completo |
| Reinício | auditoria e intervalo refletem o que aconteceu | aceito / agendado / falhou; pedidos simultâneos do mesmo serviço viram um |
| Inicialização | o Core sobe sem o nó de storage | `[prometheus]` opcional; certificado/senha/chave ausentes viram "indisponível: motivo", não traceback |

Por que SQLite com `BEGIN IMMEDIATE` e não locks em memória: o SQLite serializa essas transações
entre threads **e** entre processos, então as garantias continuam valendo se um dia o Core rodar
com mais de um processo — sem servidor extra (Redis etc.) num Pi de 1 GB.

### 2.7 Agentes (IAs) na bancada — etapas 1 e 2

**Agente** = uma sessão do Claude Code trabalhando num worktree/branch próprio. **Sonda** = a coleta
de monitoramento de cada nó (seção 2.2). Guia de uso: [AGENTES.md](AGENTES.md).

```mermaid
flowchart LR
    subgraph srv["Máquina dos agentes (não os Pis)"]
        A1["Claude Code<br/>worktree agent/x"] -- hook --> H["charles_hook.py"]
        A2["Claude Code<br/>worktree agent/y"] -- hook --> H
    end
    H -- "HTTPS + token agentes:report<br/>(só relata)" --> CORE["Charles Core"]
    CORE --> DB[("SQLite: agentes<br/>e decisões")]
    CORE -- "SSE /api/v1/eventos<br/>(só O QUE mudou)" --> HUB["Hub (monitor central)"]
    CORE -- SSE --> SAT["Satélites<br/>(painéis soltos)"]
    CORE -. "aviso sem o comando" .-> TG(("Telegram"))
    HUB -- "GET (agentes:read)" --> CORE
    SAT -- GET --> CORE
```

- **Relatar e decidir são separados.** O hook relata com um token que só tem `agentes:report`
  (sessões do painel nunca recebem esse escopo). Decidir é o escopo `agentes:decide`: só a sessão do
  painel desbloqueada tem, nenhum token pode ter, e cada decisão pede o PIN de novo
  (`AuthService.confirmar`, com o mesmo limite de tentativas do desbloqueio).
- **Etapa 2: o hook espera você.** `PermissionRequest`, `AskUserQuestion` e `Stop` são hooks
  síncronos: o hook relata, o Core aplica a **política do modo** (`domain/agentes.politica`:
  autônomo aprova o risco normal, manual nega, irreversível sempre espera) e, se for para esperar,
  o hook consulta `/agentes/decisoes/resposta` até você decidir (padrão 30 min; depois, o terminal
  pergunta). A resposta volta ao Claude Code no formato oficial (`decision.behavior` allow/deny;
  para perguntas, a recusa com a resposta como motivo; no `Stop`, `"decision": "block"` com as
  mensagens do chat). Se você responder no terminal, o hook relata o resultado como antes.
- **Uma decisão vale uma vez.** `resolver()` é um `UPDATE … WHERE status = 'pendente'` numa
  transação `BEGIN IMMEDIATE`: entre o terminal, o hub e os satélites, a primeira resolução vence
  e as outras recebem "já resolvida" (HTTP 409). Há teste com 8 threads resolvendo ao mesmo tempo.
- **Segredos somem antes de gravar.** O domínio (`domain/agentes.py`) esconde tokens, senhas,
  chaves e `usuário:senha@` dos textos, tira caracteres de controle/bidi e corta tamanhos. O aviso
  do Telegram leva só o nome do agente e o tipo, nunca o comando.
- **Risco** (normal/alto/irreversível) é uma regra pura e testada: `rm -r`, `git push --force`,
  `git reset --hard`, `DROP TABLE`, `dd of=`… são irreversíveis; `git push`, `sudo`, instalar
  pacotes… são risco alto. É um alerta visual: quem barra é o diálogo de permissão do Claude Code.
- **Cartão SD poupado.** A atividade (cada ação) fica só na memória do Core (300 itens). O agente
  só é regravado quando muda de estado, ou no máximo 1×/min para o "último sinal".
- **Várias janelas, um estado.** Cada painel é uma rota própria (`/painel.html?p=<id>`) e cada visão tem endereço (`/#infra`) e
  cada janela relê os dados pela API quando o SSE avisa que algo mudou. As janelas nunca conversam
  entre si; o servidor é a única fonte da verdade. A cada 15 s o fluxo confere a sessão: bloquear em
  uma janela leva todas para o modo vitrine. Teto de 16 conexões SSE (configurável).
- **Front sem build e sem terceiros** (seção 2.4). O cluster 3D é SVG isométrico desenhado no
  navegador; clicar num nó abre o histórico dele.

## 3. Discos do storage

(Na máquina principal, que é o storage de hoje: o SSD tem `/` e `/srv/data`, e o HDD é só o `/srv/backup`; o bootstrap exige
que sejam discos físicos diferentes. O que se diz abaixo vale igual.)

| Disco | Montado em | Guarda |
|---|---|---|
| sistema (microSD, eMMC ou SSD) | `/` | sistema e imagens do Docker |
| dados | `/srv/data` | dados do Prometheus (`/srv/data/prometheus`) e o drive pessoal no futuro |
| backup | `/srv/backup` | repositório restic (backup de tudo) |

Os dados do Prometheus ficam no disco de **dados**, e não em `/var/lib`: num Pi, `/var/lib` é o
cartão SD, e o Prometheus escreve o tempo todo. O script de instalação se recusa a seguir se
`/srv/data` e `/srv/backup` estiverem no mesmo **disco físico** (inclusive em duas partições do
mesmo disco): backup no mesmo disco dos dados não protege contra a falha desse disco.

## 4. Orçamento de memória (Pi Backend, 1 GB)

Estimativas de uso residente, para mostrar que cabe — e onde está o aperto:

| Processo | RAM aprox. |
|---|---|
| Sistema base (Raspberry Pi OS Lite) | ~120 MB |
| Claude Code | 200–400 MB (maior variação) |
| Charles Core (Python) | 60–90 MB (teto: 220 MB) |
| Caddy | ~30 MB |
| sonda + node_exporter + ttyd + tmux | ~40 MB |

Mitigações: zram (swap comprimido na RAM), tetos de memória nos serviços (`MemoryMax`; no Claude
também `MemoryHigh=480M`, que faz o kernel apertar antes de matar a sessão), heap do JavaScript
limitado (`NODE_OPTIONS`), GPU com 16 MB (`gpu_mem=16`, o backend não tem monitor), serviços de
desktop desligados, Prometheus fora do backend, sem Docker no backend. **Risco conhecido:** se o
Claude Code crescer muito, um Pi de 1 GB fica no limite; o painel mostra "memória alta" antes de
virar problema. Os valores acima ainda precisam ser validados no Pi real.

Medido no Core (modo demonstração, x86_64; ARM64 deve ser parecido, não medido): **~55 MB em
repouso**, pico de **~105 MB** durante um login (o Argon2id usa 46 MiB por verificação), 6 threads,
memória estável em 58 MB depois de 3.000 requisições do painel (sem vazamento). A sonda: **~24 MB**,
1 thread, estável depois de 1.000 requisições assinadas. Os tetos (`MemoryMax=220M` no Core) têm
folga.

**Somando os tetos do Backend** (Core 220 + Claude 600 + Caddy ~30 + sonda/node_exporter ~40 +
sistema ~120) dá ~1 GB: é o nó mais apertado. Os tetos são máximos, não uso típico; o `MemoryHigh=480M`
do Claude faz o kernel apertar antes. **Não** adicione serviços ao Backend.

### 4.0 Topologia de 3 aparelhos, só com 2 Raspberry Pi 3B (sem nó de storage)

| Pi | Roda | Não rodar ali |
|---|---|---|
| Backend | Core, Caddy, Claude Code + ttyd, sonda, node_exporter | Prometheus, Docker, Chromium |
| Display | Chromium (kiosk), sonda, node_exporter | Prometheus, Docker, backup |

Sem um terceiro aparelho não há Prometheus, monitor de internet nem backup fora do cartão SD do
Backend; o Core sobe mesmo assim e o painel mostra "não configurado" nessas fontes (DEPLOY.md →
"Hoje: só 2 Raspberry Pi 3B"). Prometheus + Docker + restic precisam de um nó próprio: na topologia
de hoje é a **máquina principal (T110 II)**; na antiga, um 3º Pi, um Wyse 3040 ou um mini PC. Somados
ao Chromium ou ao Claude, não cabem com folga em 1 GB.

### 4.1 Nó de storage com 1 GB (o caso mais apertado)

| Processo | Teto configurado | Uso típico esperado |
|---|---|---|
| Sistema base + Docker | — | ~200 MB |
| Prometheus | 320 MB (`CHARLES_MEM_PROMETHEUS`) | 100–200 MB (poucas centenas de séries, 15 dias) |
| Caddy | 96 MB | ~30 MB |
| blackbox | 64 MB | ~15 MB |
| sonda + node_exporter | — | ~30 MB |
| restic (backup) | 300 MB (`MemoryMax`) | só de madrugada, ~100–200 MB |

A **soma dos tetos passa de 1 GB** — de propósito: teto é o máximo que cada um pode usar antes de
ser contido, não o uso normal. Os tetos impedem que um processo descontrolado derrube os outros;
o backup roda de madrugada, com prioridade baixa. Os números são estimativas e **pontos de
partida**: valide com `sudo docker stats` no hardware escolhido. Num nó de 2 GB ou mais, aumente
os tetos no `cluster.env`.

### 4.2 Máquina principal (T110 II, 8 GB)

Estimativas de uso residente — **não medidas** no hardware real:

| Processo | RAM aprox. | Teto |
|---|---|---|
| Sistema base (Debian) + Docker | ~0,5 GB | — |
| Charles Core + Caddy + sonda + node_exporter | ~0,2 GB | Core 220 MB |
| Prometheus + blackbox | 0,2–0,5 GB | Prometheus 1 GB, blackbox 64 MB (`cluster.env`) |
| Sessão do Claude do painel (+ ttyd/tmux) | 0,3–0,6 GB | `MemoryHigh=1536M`, `MemoryMax=2G` |
| code-server | 0,5–1 GB | — |
| Cada agente (Claude Code) | 0,4–0,6 GB, mais builds e testes | — |
| restic (de madrugada) | 0,1–0,3 GB | `MemoryMax=300M` |

Com 3 agentes soma ~4–5 GB: cabe em 8 GB; 16 GB deixam folga (o T110 II aceita até 32 GB DDR3 ECC
UDIMM). O restic roda com prioridade baixa de CPU e disco, de madrugada. Os tetos das units de 480/600 MB
do Claude são de um Pi; na máquina principal um *drop-in* os sobe (`deploy/principal/charles-claude-memory.conf`).

## 5. Registro de decisões (ADRs)

**ADR-01 — Prometheus no nó de storage, não no Pi Backend.**
O Prometheus grava dados continuamente e guarda séries na memória. No backend, isso gastaria o
cartão SD (que tem vida útil limitada de escrita) e disputaria a RAM do Pi com o Claude Code, o
processo mais importante dali. No nó de storage ele escreve no disco de dados e tem a RAM só para
o stack de métricas. *Custo:* sem o nó de storage, não há métricas — o painel continua
funcionando e mostra "sem dados" (e o Core avisa que a fonte está indisponível).

**ADR-02 — Sem Grafana.**
O painel próprio consulta o Prometheus direto. Economiza ~150 MB, mantém um visual único e cada
painel existe porque responde uma pergunta. *Custo:* gráficos históricos longos ficam para o
Prometheus (que tem interface própria em `/prometheus`).

**ADR-03 — Kanban dentro do Core (não Planka/Vikunja).**
Leve, integrado ao MCP (o Claude gerencia suas tarefas) e com a regra de **limite de foco**:
no máximo 3 tarefas em "Fazendo" (configurável). Foi pensado para o problema de se espalhar em
muitos projetos ao mesmo tempo.

**ADR-04 — Backend e Display sem Docker; storage com Docker.**
O Docker custa 60–100 MB de RAM. No backend (onde roda o Claude) e no Display (onde roda o
Chromium) essa RAM faz falta; ali, serviços nativos com sandbox do systemd dão o mesmo isolamento
(nota de exposição 1.4 no Core, numa escala em que 10 é "sem proteção"). No storage — mesmo que
seja um Pi — o Compose compensa: as imagens oficiais fixam versão, e o stack (Caddy, Prometheus,
blackbox) não divide a máquina com o Claude. Cada container tem teto de memória.

**ADR-16 — Workspace dentro do Core, e o Claude Code como Supervisor (por enquanto).**
Projetos, registros e atividade são tabelas do SQLite do Core, expostas por API e MCP. O
"supervisor" que interpreta pedidos e planeja é o Claude Code que já roda no backend, usando essas
ferramentas. *Descartados agora:* um orquestrador próprio ou o Hermes Agent no Pi (≥ 250 MB a mais,
não cabe em 1 GB) e banco vetorial (sem RAM; a busca da Etapa 3 usa FTS5, que já vem no SQLite).
O plano para orquestração fora do Pi está em [ROADMAP.md](ROADMAP.md).

**ADR-15 — Sem Gitea: o git fica no GitHub.**
O Gitea custava ~150 MB de RAM e mais um serviço para atualizar e fazer backup, para guardar algo
que o GitHub do Daniel já guarda (com histórico fora de casa, o que é melhor para um backup).
Removê-lo é o que viabiliza um nó de storage de 1 GB. *Custo:* o painel não mostra mais a
atividade recente de repositórios.

**ADR-05 — Uma autoridade certificadora interna por host (Caddy `tls internal`).**
Renovação automática sem intervenção. A confiança é estabelecida uma vez: o certificado raiz é
copiado via SSH e conferido pela impressão digital. *Descartado:* CA offline com OpenSSL
(renovação manual anual — fácil de esquecer).

**ADR-06 — Sonda autenticada por HMAC, não TLS.**
A sonda não tem certificado; a assinatura com carimbo de tempo e nonce impede uso por quem não
tem a chave e impede reenvio de requisição capturada. *Risco aceito:* a resposta (lista de
conexões) trafega em texto na LAN — dado de baixo impacto.

**ADR-07 — Claude em tmux + ttyd por socket UNIX + `forward_auth`.**
O tmux mantém a conversa viva sem ninguém conectado. O ttyd não abre porta TCP: só o Caddy (via
grupo) alcança o socket, e só depois de o Core confirmar sessão válida e desbloqueada. Bloquear a
tela remove o terminal da página e passa a recusar o acesso no servidor.

**ADR-08 — Globo em canvas 2D, não WebGL.**
A GPU do Pi 3B engasga com WebGL rodando 24 h por dia. A projeção ortográfica em 2D tem a mesma
leitura (pontos, arcos, contornos) com custo baixo.

**ADR-09 — SQLite.**
Um usuário, poucas escritas: SQLite é o banco certo. Backup consistente pela API de backup do
próprio SQLite.

**ADR-10 — Domínio `home.arpa`.**
Reservado pela RFC 8375 para redes domésticas: nunca colide com um site real.

**ADR-11 — Dependências travadas com hash.**
`requirements.lock` com hashes SHA-256; a instalação usa `pip --require-hashes`. Todas as
dependências têm versão pré-compilada para ARM64 (verificado para Python 3.11 e 3.13): o Pi não
precisa compilar nada.

**ADR-12 — Avisos pelo Telegram, só de saída.**
Um bot do Telegram é grátis, chega no celular com notificação e não exige abrir porta nenhuma em
casa (só HTTPS de saída). O bot **só envia**: não lê comandos, então ninguém controla o Charles
pelo Telegram. *Custo:* as mensagens passam pelos servidores do Telegram (chat de bot não tem
criptografia de ponta a ponta) — por isso elas levam o mínimo: resumo do alerta, sem detalhes de
falhas de login e, por padrão, sem títulos de tarefas. *Descartados:* e-mail (exigiria conta SMTP
e cai no spam), ntfy auto-hospedado (mais um serviço no Pi de 1 GB; fica como alternativa).

**ADR-13 — Monitor de internet com blackbox_exporter no nó de storage.**
Ferramenta padrão do Prometheus, ~15 MB de RAM, no nó que já tem Docker e o Prometheus. O diagnóstico
(casa × operadora × DNS) fica no Core, testável sem rede. *Descartado:* teste de velocidade
periódico — consome dados da franquia, depende de servidor de terceiros e mede mal a qualidade
do dia a dia (latência e perda dizem mais).

**ADR-14 — Reinício de serviços: lista fechada em dois lugares.**
O Core precisa reiniciar o terminal/sonda/ele mesmo sem virar root. Uma regra do polkit permite
ao usuário `charles-core` **só** o verbo `restart` em 4 units; a mesma lista existe no código, e
um teste garante que as duas batem (e executa a regra). Mesmo um bug no Core não dá poder sobre
outras units.

**ADR-16 — Atualização ao vivo por SSE, não WebSocket.**
A bancada só precisa *ouvir* (servidor → janela); as ações continuam sendo requisições HTTP comuns,
com CSRF, escopos e auditoria de sempre. SSE é HTTP puro: passa pelo Caddy e pelo `forward_auth`
sem nada especial, reconecta sozinho e cabe no Core atual (1 processo, sem Redis). O evento só diz
*o que* mudou; a janela relê pela API, então uma tela bloqueada nunca recebe dado que não poderia
ler. *Descartado:* WebSocket (bidirecional, mais um protocolo para proteger) e consultas a cada 1 s
(carga no Pi para nada mudar).

**ADR-17 — Agentes e editor fora dos Pis; o Core continua no Pi Backend.** *(Na topologia
`principal`, o Core também vai para a máquina x86: ADR-22.)*
Cada agente é um Claude Code inteiro (200–400 MB) e o code-server pede ainda mais: não cabem no Pi
Backend de 1 GB nem no Pi 3B do display. Eles rodam numa máquina própria e só *relatam* ao Core por
HTTPS, o que é leve. O Pi Display continua como kiosk web somente leitura. Acesso de fora de casa
só por VPN (o Caddy já recusa IPs fora das faixas privadas).

**ADR-19 — Decidir pela bancada com o hook síncrono do Claude Code, PIN a cada decisão.**
O Claude Code já tem o mecanismo oficial: um hook `PermissionRequest` pode responder allow/deny. Em
vez de controlar o terminal do agente (tmux, injeção de teclas), o hook espera a decisão no Core.
Nada de porta nova: o hook só faz HTTPS de saída. Cada decisão pede o PIN porque aprovar um comando
de um agente é tão sensível quanto abrir o terminal; o escopo não existe em token, para que nenhum
agente aprove a si mesmo. *Descartado:* aprovar pelo Telegram (o bot só envia, ADR-12) e aprovar
sem PIN (uma tela destrancada num monitor qualquer aprovaria `rm -rf`).

**ADR-20 — App de tela cheia em Electron, como cliente leve.**
Reaproveita a bancada web inteira (nada é reescrito), controla em qual monitor cada janela abre e
reorganiza quando um monitor liga ou desliga. A página roda sem Node, isolada e em sandbox; as
janelas só navegam no endereço do Charles; o HTTPS interno é aceito pela autoridade raiz (nunca
pelo certificado do site, que o Caddy renova). As regras ficam em `app/lib/plano.js`, testadas sem
Electron. *Descartado:* Tauri (usaria o WebView do sistema, diferente em cada PC) e trocar o shell
do Windows (risco de deixar o PC sem área de trabalho).

**ADR-21 — Editor: code-server na máquina dos agentes, atrás do Caddy.**
VS Code completo (com terminais) sem escrever um editor. Fica na mesma origem (`/editor/`), então
a CSP estrita continua valendo, e passa pela mesma checagem de sessão do terminal do Claude (Caddy
`forward_auth`); a porta do code-server só aceita o Pi Backend (firewall) e tem senha própria. Os
Pis não rodam o editor. *Custo:* cursores dos agentes dentro do editor e aceitar/rejeitar por
trecho ficam de fora: cada agente no seu branch, e você revisa o diff.

**ADR-22 — Máquina principal x86 (Dell T110 II): backend, storage, agentes e editor numa só.**
*Contexto:* os Pis de 1 GB não comportam agentes nem editor (ADR-17), o nó de storage ainda não existia
e o dono tem um T110 II (8 GB, SSD de 240 GB, HDD de 4 TB). *Decisão:* uma segunda topologia,
`principal`, em que essa máquina roda Core, Caddy, a sessão do Claude, Prometheus, blackbox, backup,
agentes e code-server; o Pi Display continua só mostrando o painel. Consequências no desenho:
(a) o Caddy do storage **não sobe** (a 443 é do Caddy do painel) e o Core fala com o Prometheus por
HTTP em `127.0.0.1`, sem senha nem certificado do storage — não há rede entre os dois, só mais peças;
(b) o backup lê o banco **do disco** (`LOCAL_DB_DIR`) em vez de puxá-lo por SSH+rsync (que seria a
máquina chamando a si mesma), sem a conta `charles-backup` para SSH; mesma política COMPLETO /
PARCIAL / FALHOU; (c) os agentes rodam no usuário `agentes`, sem `sudo`, sem os segredos do Core e
sem o HDD de backup (só do root): um agente com permissão ampla não alcança o backup; (d) SSD para
sistema e dados vivos, HDD só para backup: o bootstrap já exige discos físicos diferentes; (e) o
firewall abre só o painel e o SSH, e o Prometheus, a sonda, o node_exporter e o code-server escutam em
`127.0.0.1`; (f) SMART dos discos vira métrica e alerta (um HDD usado de backup é o ponto fraco);
(g) o Pi que sobra (o antigo Pi Backend) vira a **sentinela**: um `charles-sentinela` (Python, só
biblioteca padrão, ~64 MB) pede o `/healthz` do painel a cada minuto, confere o certificado do Charles
e, depois de 3 falhas seguidas, avisa no Telegram (diz se o roteador responde, para separar "a máquina
caiu" de "a rede de casa caiu"), lembra a cada 6 h e avisa quando volta; as mensagens que não saem
esperam numa fila. Ela também é um nó do painel (sonda + node_exporter), então os dois se vigiam.
Os mesmos scripts atendem às duas topologias (`CHARLES_TOPOLOGY`); o `prometheus.yml.tmpl` é um só
(`{{CHARLES_PROM_NODES}}`) e o `core.toml` da principal é um modelo à parte, com teste que o compara
ao de 3 aparelhos nas seções que não são de topologia. *Custo:* **ponto único de falha** — se a
máquina cair, painel, monitoramento, backup e avisos do Core caem juntos. Mitigação: a sentinela (g),
que roda em outro aparelho e outra tomada; sem ela, só o resumo das 8 h do Telegram (se não chegar, a
máquina caiu). A sentinela só sabe se o painel responde (o `/healthz` é do Core, então um Core
travado também é percebido); se a máquina está de pé mas, por exemplo, o backup falhou, quem avisa é o
próprio Core. E se a energia da casa cai, a sentinela cai junto (daí o nobreak).
*Descartado:* manter o Core no Pi Backend (o painel e os avisos sobreviveriam a uma queda do T110, mas
o Pi de 1 GB continuaria no limite, haveria mais um aparelho para manter e as conversas do dia a dia
cruzariam a rede; do que isso protegia, a sentinela cobre o essencial); rodar os três papéis antigos em IPs
iguais (brigam pela porta 443 e pela 9101); Kubernetes/Proxmox (peso demais para uma máquina só).

**ADR-18 — Etapas na ordem: ver → decidir → app → editor.**
1) painéis independentes e fila somente leitura; 2) chat e Aprovar/Negar atrás de PIN/2FA (nunca no
modo vitrine); 3) casca de app em tela cheia (Electron) com hub e satélites; 4) editor
(code-server) e terminais; 5) só depois, sessão dedicada no Linux. Cada etapa é útil sozinha e a
mais arriscada (aprovar comandos pelo painel) só vem depois de a leitura estar provada. *Descartado:*
escrever um editor ou um SO próprios.

**ADR-23 — V3: PARAR por pausa cooperativa no hook, não por matar o processo.**
*Contexto:* o Daniel precisa parar qualquer agente na hora, de qualquer janela, e o Charles ainda não
controla o processo do Claude Code (o runtime em tmux é da etapa 4). *Decisão:* o Core guarda o
comando por agente (`seguir|pausar|encerrar`, migração 009); um hook **síncrono e leve** em
`PreToolUse` (`charles_hook.py --pausa`, 1,5 s de limite) pergunta antes de cada ferramenta e, se
pausado, recusa a ferramenta com uma mensagem clara; o `Stop` mantém o agente parado. Se o Core cair,
o hook **não trava** o agente (mesma filosofia da V2). Quando houver runtime real, ele também manda
`Esc`/`C-c` para parada imediata. *Custo:* uma chamada HTTP local por ferramenta (latência a medir no
hardware) e a pausa vale na **próxima** ferramenta, não no meio de uma. *Descartado:* `kill` do
processo (perde o contexto da sessão) e consultar só no `Stop` (o agente pode fazer muita coisa antes).

**ADR-24 — V3: nomes Missão/Cabine/Oficina só na interface; telas como manifestos declarativos.**
*Contexto:* 3 sistemas × 2 edições (1 tela e 3 telas, esta com 3 telas cada) = 12 telas diferentes,
num front sem build. *Decisão:* (a) a API, o banco e o `core.toml` continuam com
`autonomo|copiloto|manual` (compatibilidade com o hook, o MCP e a V2); o mapeamento para os nomes
fica num lugar só (`web/js/shell/edicao.js`); (b) cada tela é um **manifesto** (objeto ES: grade,
componentes por área, visões do palco, densidade) e um **motor** (`shell/layout.js` + `motor.js`)
só interpreta; um teste em Node valida os 12 manifestos (áreas, componentes conhecidos, painéis da V2
no máximo uma vez por janela). A grade escolhe cheia/compacta/estreita pela largura do **contêiner**;
abaixo de 1200 px o palco fica sozinho e os outros painéis abrem por cima (a única "gaveta"). A V3
inteira e cada manifesto entram por `import()` só quando ligados (`?ui=v3` ou preferência `ui`).
*Descartado:* um app por sistema (6× o código e as correções), framework de front com build (quebra a
regra de CSP/sem build e aumenta a cadeia de dependências).

**ADR-25 — V3: caixa-preta no SQLite, encadeada por hash, podada por dias e linhas.**
*Contexto:* a atividade da V2 vive só na memória (300 linhas) e some ao reiniciar; para supervisionar
agentes "por exceção" o Daniel precisa do histórico depois. *Decisão:* uma tabela `caixa_preta`
(migração 011) recebe cada linha da atividade, já sanitizada; cada registro guarda o hash do anterior
(SHA-256 sobre JSON canônico) e o encadeamento é feito na mesma transação `BEGIN IMMEDIATE`; a poda
(menor entre 30 dias e 50 000 linhas, configurável) roda na partida e a cada 500 registros. *Custo:*
uma escrita SQLite por evento de agente (poucos por segundo; o banco já é WAL). *Limite:* detecta
alteração acidental ou de quem não sabe recalcular a cadeia; não é prova contra quem tem o arquivo.
*Descartado:* arquivo de log separado (mais um lugar para fazer backup e girar), assinatura com chave
(a chave ficaria na mesma máquina, sem ganho real).

**ADR-26 — V3: busca universal com um índice FTS5 só, mantido por gatilhos.**
*Contexto:* o Daniel precisa achar "aquela decisão de semana passada" ou "o que o agente api fez com o
banco" sem lembrar onde está. *Decisão:* uma tabela virtual `busca` (FTS5, migração 012, tokenizador
`unicode61 remove_diacritics 2` para "migracao" achar "migração") indexa decisões, mensagens, caixa-preta
e auditoria; gatilhos `AFTER INSERT/UPDATE/DELETE` em cada tabela de origem mantêm o índice, então
nenhum código precisa lembrar de indexar; o `rowid` é `id * 8 + fonte`, para a poda da caixa-preta
apagar do índice por chave e não por varredura. O texto digitado nunca vai cru para o `MATCH`: cada
palavra vira `"termo"*` (prefixo, todas obrigatórias), o que impede erro ou injeção de sintaxe FTS5.
A auditoria (logins, IPs) só aparece para a sessão do painel, nunca para um token. Na saída, cada
pedaço passa de novo por `ocultar_segredos` (pega o que foi gravado antes de uma regra nova). *Custo:*
o texto fica duplicado no índice (no pior caso, 50 000 linhas × 2 KB da caixa-preta ≈ 100 MB; o
normal é bem menos) e cada escrita de origem faz uma escrita a mais no índice. *Mudança de apoio:* o
separador de migrações passou a usar `sqlite3.complete_statement` para não cortar o corpo de um gatilho
no primeiro `;` (o `executescript` faria COMMIT sozinho e quebraria a migração atômica). *Descartado:*
tabelas FTS com `content=` externo, uma por fonte (sem duplicar texto, mas cinco consultas com `UNION`
e gatilhos mais frágeis); indexar no código Python (fácil de esquecer um caminho de escrita).

**ADR-27 — V3: regras ensinadas como camada por cima da política, que só restringe.**
*Contexto:* o Daniel quer ensinar "isso nunca" e "isso sempre me pergunte" sem abrir brecha para a
IA decidir risco (R2). *Decisão:* `domain/regras.py` tem só dois efeitos (`perguntar`, `negar`; o
banco tem `CHECK`), e `combinar(politica(...), regra)` é a única junção: com regra, o resultado é
`ESPERAR` ou `NEGAR`, nunca `APROVAR`. O `AgentesService` recebe a avaliação por injeção
(`ligar_regras`), como já faz com controle e caixa-preta. O motivo da negação volta ao hook num
campo novo (`motivo`) da resposta de `/agentes/eventos`; o formato de saída para o Claude Code não
muda. *Descartado:* regras dentro de `politica()` (misturaria dado do banco com regra pura);
classificador por modelo (proibido por R2).

**ADR-28 — V3: agendador mínimo próprio, com dois formatos e estado no banco.**
*Contexto:* resumos diário/semanal agora e missões recorrentes depois precisam de "rodar às 8h",
num Core de 1 processo em hardware pequeno (R12) e sem dependência nova (R8). *Decisão:*
`domain/agenda.py` aceita só `diario HH:MM` e `semanal <dia> HH:MM` (regex fechada) e decide de
forma pura se a ocorrência mais recente já rodou; `application/agenda.py` é um laço de 30 s que só
compara horários. A última execução fica em `agentes_config` (chave `agenda:<nome>`), marcada
**antes** de rodar: uma tarefa que falha não repete a cada 30 s, e reiniciar não repete nem perde a
do dia. Atraso vira **uma** execução ao voltar. O laço só existe se houver tarefa ligada. Tarefas
são internas do Charles; nada de comando arbitrário. *Descartado:* `croniter`/APScheduler
(dependência para dois formatos); timer do systemd (o estado ficaria fora do Core e da demo).

**ADR-29 — V3: Git das worktrees pela linha de comando, com ambiente isolado e recusa por config.**
*Contexto:* a Cabine mostra o diff do agente e aceita/rejeita por trecho; a Oficina terá Git
completo. A worktree é do agente, e ele consegue escrever no `.git/config` dela. Chaves como
`core.fsmonitor`, `filter.*.clean`, `diff.*.textconv`, `include.path` ou `alias.*` fazem um
simples `git status`/`git diff` rodado pelo Core **executar comandos** — com o usuário do Core.
*Decisão:* `infrastructure/git_cli.py` chama o `git` com ambiente zerado (sem config do sistema nem
global, `HOME` inexistente, sem `GIT_DIR` herdado), `-c` desligando hooks e fsmonitor, `--no-ext-diff
--no-textconv`, e **antes de cada operação** lê a config do repositório (`git config --list` não
executa nada) e recusa o repositório se houver chave perigosa (lista em `domain/git.py`, falha
fechada). O diff é separado em trechos no domínio (`ler_diff`), cada trecho com id pelo conteúdo:
aceitar/rejeitar um id velho dá conflito em vez de mexer no lugar errado. Rejeitar = `git apply
--reverse` do patch de **um** trecho, com `--check` antes (aplica inteiro ou nada). Checkpoints =
`git stash create` + `update-ref refs/charles/checkpoints/<agente>/<n>`: não mexe na worktree, no
índice nem na lista de stashes do Daniel. Nada aqui faz commit, push, merge ou troca de branch (R10).
*Descartado:* `pygit2`/`dulwich` (dependência nativa nova e o diff do git real é o que o Daniel vê
no terminal); confiar em `safe.directory` (protege só contra dono diferente, não contra o próprio
agente que é dono da worktree).

**ADR-30 — V3: verificações da Cabine só com troca de usuário obrigatória.**
*Contexto:* CAB-05 pede testes, lint e tipos acionados pelo Daniel na worktree do agente. Esse
código (Makefile, conftest, scripts do `package.json`) é escrito pelo agente; rodá-lo com o
usuário do Core daria ao agente o banco, as sessões e os segredos do Core — uma escalada pela
porta da frente. *Decisão:* `ExecutorPort` com um adaptador real que exige `executor_prefixo`
(ex.: `sudo -n -u agentes --`); sem ele, `disponivel = False` e a rota explica por quê. Os
comandos são listas fixas do `core.toml`, escolhidas pelo nome (sem shell, sem argumento vindo do
painel). Uma por vez no Core, tempo limite com morte do grupo de processos, saída sanitizada e
últimas 400 linhas. *Descartado:* rodar direto como o Core "só na demo/só com confirmação"
(confirmação não muda quem roda o código); rodar dentro do tmux do agente (o runtime é da etapa 4
e misturaria a saída com o terminal dele — pode virar o adaptador real depois, atrás da mesma porta).

**ADR-31 — V3: runtime dos agentes em tmux, como o usuário dos agentes, de lista fechada.**
*Contexto:* a Oficina inicia agentes (OFI-03), assume e devolve (OFI-04); o limite de simultâneos
precisa recusar de verdade (NUC-15). *Decisão:* a porta `RuntimeAgentes` ganhou `iniciar`,
`enviar_texto` e `sessoes`. O adaptador real (`runtime_tmux.py`) roda **tudo** com o mesmo
`executor_prefixo` do ADR-30: `git worktree add -b agent/<nome>` e `tmux new-session -s
charles-<nome>` saem como o usuário dos agentes (a worktree nasce com o dono certo, e o Claude Code
nunca roda como o Core). Repositório só da lista `[agentes] repositorios`; worktree só em
`[agentes] worktrees/<nome>`, que precisa estar dentro de `raizes_git` (o mesmo lugar onde a Cabine
roda git). O prompt é um modelo fixo + campos do Daniel (R11), sempre com "peça permissão para
risco; não contorne a fila"; o comando é montado e testado no domínio e nunca leva
`--dangerously-skip-permissions` (R13). Ensaio (NUC-08) = `--permission-mode plan`. Texto enviado
à sessão vai com `send-keys -l` (literal: nenhum nome de tecla escondido no texto). *Descartado:*
`claude -p` sem terminal (o Daniel perde o "assumir"); criar a worktree como o Core e dar `chown`
(precisaria de root). Tudo isso é NÃO VALIDADO até rodar com tmux, sudo e Claude Code reais.

**ADR-32 — V3: missões por um maestro em cima da Oficina, com portão de plano e só pausas.**
*Contexto:* o sistema MISSÃO (MIS-01…07) precisa que um agente planeje, espere o Daniel, execute e
entregue, sem nunca decidir risco (R2) nem fazer push/merge (R10). *Decisão:* `domain/missoes.py`
tem as regras puras (8 estados, transições, PIN em aprovar plano e reverter, coleira, detector de
laço/trava/orçamento, ciclos de dependência, tarefa por modelo fixo — R11). O maestro
(`application/missoes.py`) **reusa a Oficina**: planejar = iniciar o agente `missao-<id>` em modo
`plan`; o `Stop` do agente (observado por um gancho novo do AgentesService) marca "plano pronto";
aprovar copia o TodoWrite para `missao_plano`, **encerra a sessão do plano e abre outra** em modo
`default` na mesma worktree (`RuntimeAgentes.continuar`). Reverter guarda antes a ponta da branch
e o `stash create` em `refs/charles/missoes/<id>/` e só então apaga worktree e branch
(`RuntimeAgentes.descartar`, que recusa qualquer branch fora de `agent/missao-*`). O detector roda
dentro da trava do AgentesService e por isso só **pausa** pela via sem trava do ControleService; a
"trava" (sem evento) é conferida quando alguém lista as missões, sem laço de fundo (R12).
Escopos: `missoes:read` (token pode, o MCP usa) e `missoes:write` (só painel). Migração 017.
*Descartado:* sair do modo plan pelo `ExitPlanMode` (comportamento do Claude Code não confirmado);
uma tabela de "agente da missão" (o nome fixo `missao-<id>` já liga os dois); detector em laço
de fundo. NÃO VALIDADO com o Claude Code real.

**ADR-33 — V3: componentes de tela carregados sob demanda.**
*Contexto:* R12 pede que cada sistema/edição baixe só o próprio código; os componentes V3 já passam
de 80 KB e eram importados todos de uma vez. *Decisão:* `componentes/index.js` só tem
carregadores (`() => import(...)`); o shell chama `carregar(nomes do manifesto)` antes de montar e
o motor continua síncrono. Um teste em Node impede import estático de volta e confere que catálogo
e carregadores batem. *Descartado:* motor assíncrono (mudaria todos os componentes e o motor sem
ganho real); um pacote por sistema (exigiria etapa de build, proibida pelo R7).

## 6. Como testamos

| Nível | O que cobre |
|---|---|
| Concorrência | 2FA (mesmo desafio/código em paralelo, dois "workers"), limite WIP (criações e movimentos simultâneos), reinício simultâneo |
| Backup (script real) | restic e sqlite3 reais: completo + restauração, backend fora, sem chave, rsync falhando, banco ausente/antigo/corrompido, restic falhando, retenção preservada, recuperação |
| Unitário (domínio/aplicação) | regras de saúde, limite de foco, prazos, escopos, TOTP (vetor do RFC 6238), sessões, PIN, diagnóstico de internet, contagem de quedas, quando avisar (silêncio, carência, fila sem internet) |
| API (TestClient) | cookies, CSRF, cabeçalhos, bloqueio de tela, terminal, tokens, limites, reinício de serviços |
| Integração | sonda real ↔ cliente do Core (HMAC); MCP real ↔ API real; regra do polkit executada; ciclo de avisos dentro do app |
| Regras de alerta | `promtool test rules`: operadora fora, roteador fora, só DNS, lenta + perda, perda sem falso "sem internet", blackbox parado |
| Front-end | Playwright/Chromium (`make smoke`, 28 passos: inclui aprovar com PIN errado e certo, responder pergunta, trocar o modo e o chat): endereço antigo redireciona, login (senha errada, painel fixo), bancada ao vivo, todos os painéis preenchidos, tarefas (limite de foco, prazo, filtro, edição), projetos (contexto, subtarefa, registros, cronograma, link perigoso recusado sem perder o digitado), terminal, histórico do nó e pelo cluster 3D, reinício de serviço com confirmação, internet (quedas, 7 dias), dica do globo, satélite, bloqueio propagado a todas as janelas, desbloqueio que volta para o satélite, `?voltar=` externo ignorado, notebook e celular em todas as visões sem rolagem lateral, nenhum "null/undefined/NaN", zero erros de console/CSP |
| App (Electron) | `node --test app/test/*.test.js` (no `make test`): monitores → janelas, configuração inválida, navegação só no Charles, certificado pela raiz |
| Deploy | ShellCheck, `systemd-analyze verify/security`, `caddy validate`, `make deploy-check` (`promtool`, blackbox `--config.check`, `docker compose config`) |
| Ponta a ponta | Core em modo produção + Prometheus/Caddy/blackbox reais em Docker + sonda real + backup real com restic |
| Sentinela | regra de aviso (limite de falhas, lembrete, volta, oscilação isolada), fila quando o Telegram está fora, token nunca no log, HTTPS contra um painel local de verdade (certificado certo, errado, erro 500), configuração inválida |
| Topologia principal | `CHARLES_TOPOLOGY` e seus erros, papel × topologia, `core.toml` da principal (valida e concorda com o de 3 aparelhos), alvos do Prometheus, serviços do Compose sem o Caddy do storage, backup lendo o banco local (completo, pasta ausente, cópia antiga, corrompida), regra de SMART (`promtool`) |

**Ainda não validado em hardware real** (depende dos Pis e do T110): os scripts de
bootstrap completos (inclusive os papéis `principal` e `sentinela`, o coletor SMART e o code-server), o kiosk na tela física, o desempenho do Claude Code num Pi de 1 GB e os
limites de memória (tetos dos containers, `MemoryHigh`, `NODE_OPTIONS`, `gpu_mem`).
