# Novidades

## Charles 3.0 — em andamento (branch `danieli/charles-v3`)

> A interface V3 fica atrás de `?ui=v3` (ou da preferência `ui`) até rodar no navegador: a V2
> continua sendo o padrão. Guia: [docs/V3.md](docs/V3.md); progresso e o que falta validar:
> [docs/V3-PROGRESSO.md](docs/V3-PROGRESSO.md).

- **Etapa 0 — a IA nunca decide risco.** Nova classe `leitura` (migração `008_risco_leitura.sql`).
  O modo autônomo só aprova sozinho o que é somente leitura reconhecido com certeza (falha
  fechada); risco normal passa a esperar você. O modo manual **não nega mais sozinho**: mostra e
  espera. Matriz e testes de burla (`ls; rm`, `cat > x`, `$(…)`, `| xargs`…) em `core/tests`.
- **Etapa 1 — fundação.** Versão 3.0.0; uma paleta só (`tokens.css`, contraste 4,5:1 testado);
  shell com barra global em toda janela (PARAR, pânico, chat do Charles que só propõe, Ctrl+K, fila,
  selo); 3 sistemas (Missão/Cabine/Oficina = autônomo/co-piloto/manual) × 2 edições por manifestos
  declarativos; `tela.html`; PARAR por pausa cooperativa no hook; preferências no servidor.
- **Etapa 2 — dados e conhecimento.** Plano do Daniel, caixa-preta com cadeia de hash, busca
  universal FTS5, notas com R11, regras ensinadas (só perguntar/negar) e precedentes, uso por
  agente e limite de simultâneos, agendador mínimo e resumo no Telegram, consulta da auditoria.
- **Etapa 3 — Cabine.** Diff por trecho (rejeitar = `apply --reverse` com o agente pausado),
  comentários que viram instrução, checkpoints em `refs/charles/`, passo a passo, verificações só
  pelo Daniel e como o usuário dos agentes, cartão de pedido, atalhos J/K/A/N/R/E com PIN.
- **Etapa 4 — Oficina.** Chamar/assumir/devolver agente (tmux, worktree nova, nunca
  `--dangerously-skip-permissions`), travas de arquivo, Git com stage por trecho e commit do Daniel
  (sem hooks, sem push), log ao vivo, inspetor, banco somente leitura, console da API (só GET),
  caixa de ferramentas local. Macros (OFI-14): sequências de ações da paleta, cada execução na
  auditoria; nada que peça PIN entra numa macro.
- **Etapa 5 — Missão.** Missões com portão de plano (PIN), coleira, pausa automática por laço,
  trava ou orçamento, relatório de entrega (`.md`), aceitar sem merge, reverter guardando refs,
  dependências sem ciclo, resumo da manhã, MCP só leitura (`charles_missoes`, `charles_relatorio`,
  escopo `missoes:read` — rode o bootstrap de novo para reemitir o token). Migração 017.
  Missões recorrentes (`diario`/`semanal`): cada vez só cria uma cópia no backlog, e pula se a
  anterior não terminou. Migração 018. Modo Foco: o Telegram só traz bloqueios e risco.
- **Etapa 7 — app.** Edições 1/3 telas no Electron: atribuição de monitores pela geometria
  (testada), preload mínimo só leitura, pergunta antes de trocar de edição.
- **Etapa 8 (parcial).** Componentes da tela carregados sob demanda; fila com `aria-live`.
- **Ainda não:** etapa 6 (infra extras) e a virada para a V3 como padrão.

## Máquina principal (Dell T110 II) — 2026-11-27

O Charles ganha uma segunda topologia: **uma máquina x86 faz o papel do Pi Backend e do nó de
storage** e ainda hospeda os agentes e o editor. A de 3 aparelhos continua igual.

- `CHARLES_TOPOLOGY=principal` no `cluster.env` (modelo: `deploy/cluster.principal.env.example`) e
  `sudo ./scripts/bootstrap.sh principal [--install-claude] [--install-editor]`. Guia:
  [docs/PRINCIPAL.md](docs/PRINCIPAL.md); decisão: ADR-22.
- **Tudo na mesma máquina, nada exposto além do painel:** Core, Prometheus, sonda e code-server só em
  `127.0.0.1`; o Caddy do storage não sobe (a 443 é do Caddy do painel); o Core fala com o
  Prometheus em HTTP local, sem senha nem certificado do storage.
- **Agentes isolados:** usuário `agentes` sem `sudo`, sem acesso aos segredos do Core nem ao HDD de
  backup. O bootstrap cria o token do hook (só relata), o `hook.env` e os hooks do Claude Code.
- **Backup sem rede:** `charles-backup` lê o banco do disco (`LOCAL_DB_DIR`) em vez de rsync por SSH.
  Mesma política COMPLETO / PARCIAL / FALHOU, com testes novos.
- **Saúde dos discos:** smartmontools + coletor SMART do node_exporter e dois alertas novos
  (`DiskSmartFailing`, `DiskBadSectors`), com testes de regra.
- Papel de nó novo no Core: `principal` (o cluster 3D o põe na base). O modelo `core.toml` da
  máquina principal é testado contra o da topologia de 3 aparelhos para os dois não se afastarem.
- **Sentinela** (`sentinela/`, `sudo ./scripts/bootstrap.sh sentinela`): o antigo Pi Backend vira o
  vigia do T110. Pede o `/healthz` do painel a cada minuto (HTTPS, conferindo o certificado do Charles)
  e, depois de 3 falhas seguidas, avisa no Telegram, dizendo se o roteador responde (máquina ou rede
  de casa?); lembra a cada 6 h e avisa quando volta; mensagens que não saem esperam numa fila. É
  também um nó do painel. Só biblioteca padrão, 30 testes (inclusive HTTPS de verdade).
  `CHARLES_SENTINELA_IP` e `CHARLES_SENTINELA_CHAT_ID` no `cluster.env`.
- **Cluster 3D novo:** a máquina principal é uma torre (baias de disco, LED de estado, brilho no topo
  pela temperatura) e as placas dos Pis ficam empilhadas em cima. A demonstração mostra a topologia
  de hoje (T110 II, Pi Display e sentinela, com SSD, HDD e cartão SD); prints e mockup atualizados.
- Corrigido: a lista de serviços do nó e o histórico pelo Claude (MCP) só aceitavam o nome `backend`;
  agora funcionam com `principal` e `sentinela`. Textos que falavam em "mini PC" passaram a falar do
  servidor.
- Nada foi rodado ainda num T110 de verdade.

## Charles V2 — 2026-11-27

A V2 transforma o Charles de um painel que só *mostra* o homelab numa **bancada** para trabalhar
junto com vários agentes de IA. Prontas as etapas 1 (ver), 2 (decidir), 3 (app em tela cheia) e 4 (editor); só a 5 fica para depois.

### Novo

- **Bancada, a tela nova** em `/` (substitui o HUD da V1, que foi apagado): grafite quente, verde como cor principal, âmbar só para atenção,
  vermelho para risco. Cluster 3D isométrico dos Pis (cor pelo estado, brilho pela temperatura) e
  globo de conexões. Uma barra de visões troca o centro entre Bancada, Terminal, Tarefas, Projetos
  e Infra; **todas as funções da V1 continuam**, com o visual novo (login com 2FA, PIN e modo
  vitrine, terminal do Claude, kanban, projetos, nós com histórico e reinício de serviços,
  internet, armazenamento, alertas, conexões).
- **Agentes**: quem está trabalhando, no quê, em qual worktree/branch e o plano de cada um.
- **Fila "Esperando você"**: pedidos de permissão e perguntas dos agentes, com o risco do comando
  (normal, alto, irreversível). **Você aprova, nega ou responde pela bancada, com o PIN a cada
  decisão** (ou no terminal; o primeiro vence). O hook do agente espera a sua resposta.
- **Modos Autônomo / Co-piloto / Manual** (troca com PIN): autônomo aprova sozinho o risco normal,
  manual nega, irreversível sempre espera você. Decisões e trocas de modo vão para a auditoria.
- **Chat com os agentes**: a mensagem chega quando o agente termina a vez e ele continua a partir
  dela; atalhos `/plano`, `/revisar`, `/testar`, `/explicar`.
- **Atividade ao vivo** e **aviso no Telegram** quando um agente fica esperando você (sem o comando).
- **Vários monitores**: cada painel abre sozinho numa janela (`/painel.html?p=<painel>`) e cada visão tem endereço (`/#infra`);
  todas ficam em sincronia pelo servidor (SSE). Bloquear numa janela põe todas em modo vitrine.
- **Hook dos agentes** (`scripts/agentes/charles_hook.py`): o Claude Code relata o que faz ao Core
  com um token que só pode relatar. Guia: [docs/AGENTES.md](docs/AGENTES.md).
- API: `/api/v1/agentes`, `/api/v1/agentes/decisoes`, `/api/v1/agentes/atividade`,
  `/api/v1/agentes/resumo`, `/api/v1/agentes/eventos` (hook) e `/api/v1/eventos` (SSE).
- **App em tela cheia** (`app/`, Electron): hub no monitor principal e satélites nos outros;
  reorganiza ao ligar/desligar monitor; atalhos globais; HTTPS interno conferido pela autoridade
  raiz. Guia: [docs/APP.md](docs/APP.md).
- **Editor** (visão nova): code-server da máquina dos agentes em `/editor/`, atrás da mesma checagem
  do terminal; "Abrir no editor" abre o worktree de cada agente. Guia: [docs/EDITOR.md](docs/EDITOR.md).
- `make smoke`: roteiro de 28 passos no Chromium cobrindo todas as funções.
- **O Claude principal enxerga os agentes** (MCP, só leitura): `charles_agentes` (modo, estado,
  branch, plano), `charles_decisoes` (a fila "Esperando você", com o risco) e
  `charles_agentes_atividade`. Escopo novo no token do MCP: `agentes:read` (o bootstrap reemite o
  token). Aprovar, negar e trocar o modo continuam só seus, com PIN.
- **Workspace (Projetos)**: projetos de qualquer tipo com objetivos, contexto e situação; registros
  tipados (anotação, decisão, pesquisa, referência, hipótese, experimento, resultado, problema,
  etapa, ideia); tarefas ligadas ao projeto e subtarefas; histórico de atividade; indicadores; e o
  resumo "continuar de onde parei", que o Claude lê antes de trabalhar num projeto. Módulo
  **Projetos** na bancada, escopos `projects:read`/`projects:write` e 7 ferramentas novas no MCP.
- **Plano de evolução** em [docs/ROADMAP.md](docs/ROADMAP.md), já com a bancada encaixada (seção 3.1).

### Mudou

- **O HUD da V1 foi apagado** (`hud.css`, `app.js`, o reator, as cantoneiras e o ciano). A bancada
  virou a página principal; `/bancada/...` redireciona para `/`. O Pi Display (kiosk) passa a
  mostrar a bancada, que bloqueada vira a vitrine.

- **"Agente" agora é a IA.** A coleta de cada nó passou a se chamar **sonda**: pasta `sonda/`,
  serviço `charles-sonda`, usuário `charles-sonda`, `/etc/charles/sonda.env`, chaves `sonda-key*`,
  `sonda_url`/`sonda_key_secret` no `core.toml` e o serviço reiniciável `sonda` (antes `agent`).
- Nome do projeto: Charles V1 → **Charles V2**; versão dos pacotes `2.0.0`.
- Caddy: o fluxo ao vivo (`/api/v1/eventos`) não é comprimido nem fica em buffer.
- Dependências: Prometheus v3.16.0, blackbox-exporter v0.29.1, Caddy 2.11 (storage);
  actions/checkout v7 e actions/setup-python v7 (CI); httpx ≥ 0.28.1 e setuptools ≥ 84.2.1 (MCP).
- Banco: três migrações novas, aplicadas sozinhas ao subir o Core — `005_agentes.sql`,
  `006_workspace.sql` e `007_decisoes_pelo_painel.sql` (só acrescentam tabelas e colunas; rótulos de
  projeto viram projetos).

### Atualizar uma instalação da V1

Faça uma cópia do banco antes (OPERATIONS.md → "Atualizar"). Os nomes antigos continuam aceitos onde
importa, então não há passo manual obrigatório:

- `agent_url` e `agent_key_secret` no `core.toml` ainda funcionam.
- Ao rodar o bootstrap de novo (`sudo ./scripts/bootstrap.sh <papel>`), ele desliga e remove o
  serviço antigo `charles-agent` (libera a porta 9101) e renomeia as chaves `agent-key*` para
  `sonda-key*`, sem gerar chaves novas. Atualize primeiro display/storage e o backend por último
  (OPERATIONS.md → "Atualizar").
- O protocolo entre Core e sondas (`/v1/snapshot`, assinatura `charles-resp-v1`) **não mudou**:
  Core V2 conversa com sondas da V1 e vice-versa.
- O bootstrap do backend reemite o token do MCP se faltarem os escopos de projetos.
- O 2FA continua valendo. Só quem cadastrar o código de novo verá "Charles V2" no app autenticador.
- O usuário de sistema antigo `charles-agent` fica no nó (sem uso). Se quiser, remova com
  `sudo userdel charles-agent` depois de conferir que o `charles-sonda` está rodando.

### Próximas etapas

1. ~~Painéis independentes, agentes e fila somente leitura~~ ✅
2. ~~Chat e Aprovar/Negar atrás de PIN (nunca no modo vitrine); trocar o modo pelo painel~~ ✅
3. ~~App em tela cheia (Electron) com hub e satélites por monitor~~ ✅ (validar no seu PC)
4. ~~Editor (code-server) e terminais~~ ✅ (instalar na máquina dos agentes)
5. Sessão dedicada no Linux / imagem própria — de propósito para depois

## Charles V1

Primeira versão: HUD estilo JARVIS com Core (FastAPI) no Pi Backend, sessão persistente do
Claude Code (tmux + ttyd), MCP, monitoramento dos nós, monitor de internet, avisos no Telegram,
kanban, backup com restic e segurança em camadas.
