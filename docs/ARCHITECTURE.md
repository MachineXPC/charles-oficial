# Arquitetura do Charles V1

Este documento explica **como o Charles é montado e por quê**. Cada decisão importante tem um
registro (ADR) no fim, com o motivo e o que foi descartado.

## 1. Visão geral

Três aparelhos, cada um com um papel só:

| Nó | Hardware | Papel | Como roda |
|---|---|---|---|
| **Pi Backend** | Raspberry Pi 3B (1 GB) + microSD | Cérebro: API, painel, sessão do Claude | serviços nativos (systemd) |
| **Pi Display** | Raspberry Pi 3B (1 GB) + microSD + monitor | Cara: mostra o painel em tela cheia | X mínimo + Chromium kiosk |
| **Mini PC Storage** | qualquer x86 usado + 3 SSDs | Memória: métricas, git, backup (e o drive, depois) | Docker Compose |

```mermaid
flowchart LR
    subgraph casa["Rede da casa (LAN) — nada exposto à internet"]
        PC["Seu PC / celular<br/>(navegador)"]
        subgraph display["Pi Display"]
            K["Chromium kiosk"]
            AD["agente"]
        end
        subgraph backend["Pi Backend"]
            CAD["Caddy :443<br/>(HTTPS)"]
            CORE["Charles Core<br/>API + HUD"]
            TTYD["ttyd<br/>(socket UNIX)"]
            TMUX["tmux → Claude Code"]
            MCP["charles-mcp"]
            AB["agente"]
            DB[("SQLite")]
        end
        subgraph storage["Mini PC Storage"]
            CAS["Caddy :443"]
            PROM["Prometheus"]
            GIT["Gitea"]
            RES[("restic<br/>SSD de backup")]
            AS["agente"]
        end
    end
    K -- HTTPS --> CAD
    PC -- HTTPS --> CAD
    PC -- HTTPS --> CAS
    CAD --> CORE
    CAD -- "forward_auth" --> CORE
    CAD --> TTYD --> TMUX
    TMUX --> MCP -- "token de escopo mínimo" --> CORE
    CORE --> DB
    CORE -- "HTTPS + senha" --> CAS --> PROM
    CAS --> GIT
    CORE -- "HMAC" --> AB
    CORE -- "HMAC" --> AD
    CORE -- "HMAC" --> AS
    PROM -- "coleta :9100" --> backend
    PROM -- "coleta :9100" --> display
    TMUX -. "API da Anthropic" .-> NET(("internet"))
```

**Fluxo típico:** o Chromium do Display pede `https://charles.home.arpa`. O Caddy do Backend termina
o HTTPS e repassa ao Core. O HUD consulta a API a cada poucos segundos; o Core junta dados do
Prometheus (no mini PC), dos agentes de cada nó e do Gitea, e devolve tudo pronto para desenhar.
O terminal do HUD é um `iframe` para o ttyd, que está preso dentro do tmux onde o Claude Code roda.

## 2. Componentes

### 2.1 Charles Core (`core/`)

API HTTP em Python (FastAPI) que também serve o HUD. Organizado em **camadas** (arquitetura
limpa / hexagonal): as setas de dependência só apontam para dentro.

```
api/              ← HTTP: rotas, validação de entrada, cookies, cabeçalhos de segurança
application/      ← casos de uso: o que o sistema faz (login, visão geral, tarefas, internet, avisos...)
  ports.py        ← CONTRATOS (interfaces) que a infraestrutura precisa cumprir
domain/           ← regras puras: saúde dos nós, limite de foco, escopos, validações
infrastructure/   ← detalhes: SQLite, Prometheus, agentes, GeoIP, Gitea, Argon2, TOTP, systemd, Telegram
bootstrap.py      ← raiz de composição: o ÚNICO lugar que liga contratos a implementações
```

Por que isso importa na prática:

- **Testável sem hardware.** As regras (domínio) e os casos de uso são testados com dublês; não é
  preciso Pi, Prometheus nem rede. São 182 testes rodando em segundos.
- **Trocar uma peça não espalha mudança.** O "modo demo" é só outro conjunto de adaptadores
  ligado no `bootstrap.py` — nenhuma regra de negócio sabe que ele existe.
- **Falha parcial não derruba o painel.** Se o Prometheus ou um agente cair, o caso de uso
  devolve dados parciais e marca a fonte como degradada (o HUD mostra "fonte indisponível").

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

### 2.2 Agente (`agent/charles_agent.py`)

Um arquivo, **só biblioteca padrão do Python**, rodando em cada nó como usuário sem privilégio.
Responde uma pergunta (`GET /v1/snapshot`), somente leitura:

- conexões TCP estabelecidas (lidas de `/proc/net/tcp` e `tcp6`), com direção entrada/saída;
- bloqueios do fail2ban (arquivo que uma ação do fail2ban escreve);
- se há um processo `claude` do usuário configurado, e desde quando.

Cada requisição exige assinatura **HMAC-SHA256** de `método + caminho + carimbo de tempo + nonce`.

### 2.3 Servidor MCP (`mcp/`)

Processo que o Claude Code inicia (stdio). Expõe 12 ferramentas: status, histórico de um nó,
internet, rede, armazenamento, listar/criar/editar/mover/concluir tarefa, listar e reiniciar
serviços. Fala com o Core usando um token com escopos
`status:read, network:read, tasks:read, tasks:write, services:restart` — **sem** terminal, sem
administração e sem apagar tarefas. O Claude não pode reiniciar a própria sessão (só uma pessoa,
pelo painel).

### 2.4 HUD (`web/`)

HTML + CSS + JavaScript puro (módulos ES), **sem etapa de build e sem nada de terceiros**:
nada para baixar da internet e compatível com uma CSP estrita. Painéis: reator de status, nós
(barras + mini-gráfico de CPU; clique abre o histórico), alertas, internet, terminal, globo de
conexões + tabela, kanban com projetos e prazos, armazenamento/backup/Gitea. Telas de login (com
2FA) e de bloqueio (PIN). Bloqueado, o painel vira **vitrine**: status continua visível, o resto
some da página (não só da vista). Gráficos em SVG próprio (`charts.js`), com dica, teclado e
tabela equivalente.

O globo é uma **projeção ortográfica desenhada em canvas 2D** (contornos Natural Earth, 55 KB),
limitada a ~15 quadros/s, pausada quando a aba some ou a tela bloqueia.

### 2.5 Infraestrutura de apoio

- **Caddy** (backend e storage): HTTPS com autoridade certificadora interna, renovação
  automática, restrição à LAN, e no backend o `forward_auth` do terminal.
- **Prometheus** + regras de alerta (19, com testes `promtool`) + **node_exporter** em cada nó,
  com coletores de atualizações pendentes (`apt`) e um coletor próprio de subtensão do Raspberry Pi.
- **blackbox_exporter** no mini PC: ping no roteador, ping e HTTPS lá fora, DNS do roteador e da
  Cloudflare, a cada 30 s (menos de 1 MB por dia de tráfego).
- **Gitea** (rootless) com SQLite. Git só por HTTPS.
- **restic**: backup criptografado e deduplicado, no SSD separado.

## 3. Discos do mini PC

| SSD | Montado em | Guarda |
|---|---|---|
| 120 GB | `/` | sistema, Docker, dados do Prometheus |
| 480 GB | `/srv/data` | Gitea (e o drive pessoal no futuro) |
| 240 GB | `/srv/backup` | repositório restic (backup de tudo) |

> **Mudança em relação ao conceito:** no planejamento, o SSD de 240 GB guardaria o Gitea *e* o
> backup. Isso foi corrigido: backup no mesmo disco dos dados não protege contra a falha desse
> disco. O script de instalação se recusa a seguir se `/srv/data` e `/srv/backup` estiverem no
> mesmo dispositivo.

## 4. Orçamento de memória (Pi Backend, 1 GB)

Estimativas de uso residente, para mostrar que cabe — e onde está o aperto:

| Processo | RAM aprox. |
|---|---|
| Sistema base (Raspberry Pi OS Lite) | ~120 MB |
| Claude Code | 200–400 MB (maior variação) |
| Charles Core (Python) | 60–90 MB (teto: 220 MB) |
| Caddy | ~30 MB |
| agente + node_exporter + ttyd + tmux | ~40 MB |

Mitigações: zram (swap comprimido na RAM), tetos de memória nos serviços (`MemoryMax`), Prometheus
fora do Pi, sem Docker nos Pis. **Risco conhecido:** se o Claude Code crescer muito, o Pi 3B fica no
limite; o painel mostrará "memória alta" antes de virar problema.

## 5. Registro de decisões (ADRs)

**ADR-01 — Prometheus no mini PC, não no Pi Backend.**
O Prometheus grava dados continuamente; num cartão SD isso encurta a vida útil e disputa RAM com
o Claude. No mini PC ele usa SSD e memória de sobra. *Custo:* sem o mini PC, não há métricas
(o painel continua funcionando, mostrando "sem dados").

**ADR-02 — Sem Grafana.**
O HUD próprio consulta o Prometheus direto. Economiza ~150 MB, mantém um visual único e cada
painel existe porque responde uma pergunta. *Custo:* gráficos históricos longos ficam para o
Prometheus (que tem interface própria em `/prometheus`).

**ADR-03 — Kanban dentro do Core (não Planka/Vikunja).**
Leve, integrado ao MCP (o Claude gerencia suas tarefas) e com a regra de **limite de foco**:
no máximo 3 tarefas em "Fazendo" (configurável). Foi pensado para o problema de se espalhar em
muitos projetos ao mesmo tempo.

**ADR-04 — Pis sem Docker; mini PC com Docker.**
O Docker custa 60–100 MB de RAM no Pi. Nos Pis, serviços nativos com sandbox do systemd dão o
mesmo isolamento (nota de exposição 1.4 no Core, numa escala em que 10 é "sem proteção"). No mini
PC, o Compose simplifica atualizar Gitea/Prometheus.

**ADR-05 — Uma autoridade certificadora interna por host (Caddy `tls internal`).**
Renovação automática sem intervenção. A confiança é estabelecida uma vez: o certificado raiz é
copiado via SSH e conferido pela impressão digital. *Descartado:* CA offline com OpenSSL
(renovação manual anual — fácil de esquecer).

**ADR-06 — Agente autenticado por HMAC, não TLS.**
O agente não tem certificado; a assinatura com carimbo de tempo e nonce impede uso por quem não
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

**ADR-13 — Monitor de internet com blackbox_exporter no mini PC.**
Ferramenta padrão do Prometheus, ~15 MB de RAM, no nó que já tem Docker e SSD. O diagnóstico
(casa × operadora × DNS) fica no Core, testável sem rede. *Descartado:* teste de velocidade
periódico — consome dados da franquia, depende de servidor de terceiros e mede mal a qualidade
do dia a dia (latência e perda dizem mais).

**ADR-14 — Reinício de serviços: lista fechada em dois lugares.**
O Core precisa reiniciar o terminal/agente/ele mesmo sem virar root. Uma regra do polkit permite
ao usuário `charles-core` **só** o verbo `restart` em 4 units; a mesma lista existe no código, e
um teste garante que as duas batem (e executa a regra). Mesmo um bug no Core não dá poder sobre
outras units.

## 6. Como testamos

| Nível | O que cobre |
|---|---|
| Unitário (domínio/aplicação) | regras de saúde, limite de foco, prazos, escopos, TOTP (vetor do RFC 6238), sessões, PIN, diagnóstico de internet, contagem de quedas, quando avisar (silêncio, carência, fila sem internet) |
| API (TestClient) | cookies, CSRF, cabeçalhos, bloqueio de tela, terminal, tokens, limites, reinício de serviços |
| Integração | agente real ↔ cliente do Core (HMAC); MCP real ↔ API real; regra do polkit executada; ciclo de avisos dentro do app |
| Regras de alerta | `promtool test rules`: operadora fora, roteador fora, só DNS, lenta + perda, perda sem falso "sem internet", blackbox parado |
| Front-end | Playwright/Chromium (`make hud-smoke`, 16 passos): login, painel, tarefas/projetos/prazos, histórico, serviços, internet, globo, vitrine, 3 tamanhos de tela, nenhum "null/undefined/NaN" na tela, zero erros de console/CSP |
| Deploy | ShellCheck, `systemd-analyze verify/security`, `caddy validate`, `make deploy-check` (`promtool`, blackbox `--config.check`, `docker compose config`) |
| Ponta a ponta | Core em modo produção + Prometheus/Gitea/Caddy/blackbox reais em Docker + agente real + backup real com restic |

**Ainda não validado em hardware real** (depende dos Pis e do mini PC): os scripts de bootstrap
completos, o kiosk na tela física e o desempenho do Claude Code no Pi 3B.
