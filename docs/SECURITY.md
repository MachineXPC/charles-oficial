# Segurança do Charles V2

Segurança aqui segue **defesa em camadas**: nenhuma proteção sozinha é suficiente, e cada camada
supõe que a anterior pode falhar.

## 1. O que estamos protegendo

| Ativo | Por que importa |
|---|---|
| Sessão do Claude Code (terminal) | Executa comandos como o usuário `charles` e usa sua conta da Anthropic |
| Login da Anthropic no Pi | Dá acesso à sua assinatura |
| Banco do Core | Hash da senha, segredo do 2FA, PIN, tarefas, auditoria |
| Backups | Cópia de tudo acima |
| Segredos (chaves das sondas, senha do Prometheus, tokens) | Abrem as outras portas |
| Agentes (Claude Code) na máquina principal | Rodam com permissões amplas: precisam ficar longe do banco e do backup |

## 2. De quem

| Ameaça | Exemplo realista |
|---|---|
| Aparelho comprometido na rede | Câmera IP ou TV com malware tentando senhas no SSH |
| Visita / pessoa com acesso físico | Alguém sentando em frente ao painel da sala |
| Conteúdo malicioso lido pelo Claude | Uma página ou arquivo com instruções escondidas (*prompt injection*) |
| Cadeia de suprimentos | Pacote Python ou imagem Docker adulterada |
| Falha de hardware / erro humano | SSD morre, `rm` no lugar errado, cartão SD corrompe |

**Fora do escopo (por decisão):** acesso pela internet. Nada é exposto ao mundo; não abra portas no
roteador. Para acesso de fora no futuro, use uma VPN (ex.: WireGuard/Tailscale), nunca port-forward.

## 3. Camadas

### Rede
- **ufw** em todos os nós: nega toda entrada por padrão. Só passa o necessário, e de quem precisa
  (ex.: métricas `:9100` só a partir do IP do storage; sonda `:9101` só a partir do backend).
- SSH só da LAN e com **limite de taxa** (`ufw limit`).
- Portas internas presas a `127.0.0.1` (Core, Prometheus, blackbox) ou a socket UNIX (ttyd).
- A sonda atende no máximo 8 requisições ao mesmo tempo (acima disso, 503): uma enxurrada de
  conexões não esgota a memória do Pi.
- Caddy recusa qualquer IP fora das faixas privadas (segunda barreira se o roteador falhar).
- No storage, Caddy/Prometheus usam a rede do host justamente para que o **ufw continue valendo**
  (portas publicadas pelo Docker normalmente ignoram o ufw).

### Transporte
- HTTPS em tudo que o navegador toca (Caddy, autoridade interna, renovação automática, HSTS).
- Confiança no certificado raiz estabelecida **via SSH** e conferida pela impressão digital
  (`scripts/install-ca.sh`), nunca baixada por HTTP.
- Sondas: requisições **e respostas** assinadas com HMAC-SHA256 (protocolo abaixo).

#### Protocolo Core ↔ sonda
Mesma chave secreta de 256 bits nos dois lados (`sonda-key`), que nunca trafega.

**Requisição** (Core → sonda), cabeçalhos:
`X-Charles-Timestamp` (Unix, s), `X-Charles-Nonce` (128 bits aleatórios, hex) e
`X-Charles-Signature = HMAC-SHA256(chave, "MÉTODO\nCAMINHO\nTIMESTAMP\nNONCE")`.
A sonda recusa (401) assinatura errada, relógio fora de ±30 s e nonce repetido (anti-replay).

**Resposta** (sonda → Core), só para requisições já autenticadas — a sonda não assina nada para
quem não tem a chave:
`X-Charles-Response-Timestamp` e
`X-Charles-Response-Signature = HMAC-SHA256(chave, "charles-resp-v1\nMÉTODO\nCAMINHO\nNONCE-DA-REQUISIÇÃO\nSTATUS\nTIMESTAMP\nSHA256-HEX-DO-CORPO")`.
O Core lê o corpo (até 2 MB), recalcula e compara com `hmac.compare_digest`, e recusa:
resposta sem assinatura, assinatura errada, corpo ou status alterados, resposta de **outra**
requisição (nonce diferente) e resposta com carimbo fora de ±30 s. Só depois o JSON é lido e validado.
Isso impede que alguém no meio da LAN troque conexões, bloqueios ou o status do Claude sem o Core
perceber (há teste com um intermediário real alterando um byte da resposta da sonda de verdade).
Não há criptografia: o conteúdo (lista de conexões) continua legível na LAN — risco aceito (ADR-06).

**Compatibilidade:** sonda nova + Core antigo funciona (cabeçalhos extras são ignorados); sonda
antigo + Core novo é recusado com "resposta sem assinatura (sonda desatualizada?)". Atualize as
sondas primeiro e o Core por último (OPERATIONS.md → "Atualizar").

### Sistema operacional
- SSH **só com chave**, sem root, `AllowUsers` explícito. O script **se recusa** a desligar a senha
  se você ainda não tiver chave cadastrada (evita te trancar para fora).
- **fail2ban** no SSH, com bloqueio progressivo (1 h → até 1 semana). Bloqueios aparecem no globo.
- **Atualizações de segurança automáticas** (sem reboot automático; o painel avisa).
- `sysctl` endurecido (sem redirects ICMP, `kptr_restrict`, BPF restrito, hardlinks/symlinks protegidos).
  O `ping` sem root (`net.ipv4.ping_group_range`) fica ligado — é o padrão do Debian 13 e é o que
  permite ao monitor de internet rodar como `nobody`, sem capacidade `NET_RAW`.
- Bluetooth desligado nos Pis; serviços de desktop sem uso num servidor (avahi, ModemManager,
  triggerhappy, cups) desligados em todos os nós — menos portas abertas e menos código rodando.
- Tetos de memória (systemd e Docker) em todos os serviços: um processo descontrolado é contido em
  vez de derrubar o nó. O bootstrap avisa se o kernel estiver sem o cgroup de memória.

### Serviços (isolamento)
- **Um usuário por função:** `charles` (Claude), `charles-core` (API), `charles-sonda` (leitura de
  `/proc`), `charles-backup` (só `rsync` de leitura), `kiosk` (só o navegador).
- Sandbox do systemd. Nota de exposição (`systemd-analyze security`, 0 = máximo isolamento):

  | Serviço | Nota |
  |---|---|
  | charles-db-backup | 0.7 |
  | charles-core | 1.4 |
  | charles-sonda | 1.6 |
  | charles-rpi-metrics | 3.8 |
  | charles-claude / charles-ttyd | 4.6 (precisa de JIT e *namespaces* para o próprio sandbox do Claude Code) |

- Containers: sem root (Prometheus e blackbox `65534`), sistema de arquivos
  **somente leitura**, `cap_drop: ALL`, `no-new-privileges`. A imagem do blackbox roda como root
  por padrão; aqui não.
- **Reinício de serviços sem root:** uma regra do polkit (`/etc/polkit-1/rules.d/50-charles.rules`)
  deixa o usuário `charles-core` fazer **só** `restart`, e **só** em 4 units do Charles. Nem `stop`,
  nem `start`, nem outras units. A mesma lista está no código; um teste confere que batem.
- A API de administração do Caddy é um socket com permissão `0600`: o Claude (outro usuário) não
  consegue reconfigurar o Caddy.

### Aplicação (Charles Core)
- Senhas e PIN com **Argon2id** (perfil OWASP, leve o bastante para o Pi).
- **2FA TOTP** opcional (recomendado), com proteção contra reuso do mesmo código. O desafio do 2FA
  fica no **banco** (não na memória do processo) e o consumo é **atômico**: ler o desafio, conferir
  validade/IP/código, avançar o contador do usuário (só para frente) e apagar o desafio acontecem
  numa única transação `BEGIN IMMEDIATE`. Duas requisições simultâneas com o mesmo desafio ou o
  mesmo código abrem **uma** sessão (antes desta correção, 6 requisições paralelas abriam 6 sessões
  com um único desafio — reproduzido em teste). Funciona mesmo com mais de um processo. Cada tentativa
  errada conta uma vez (3 por desafio); desafio de outro IP é destruído; expira em 5 min.
- Mesma resposta e mesmo tempo para "usuário inexistente" e "senha errada" (sem enumeração).
- **Limite de tentativas** por IP e global; 5 erros de PIN encerram a sessão.
- Sessões **no servidor**; o navegador só guarda um token aleatório de 256 bits, e o banco só guarda
  o **SHA-256** dele. Cookie `__Host-`, `HttpOnly`, `Secure`, `SameSite=Strict`.
- **Bloqueio por inatividade validado no servidor** (não depende do JavaScript): após 10 min sem
  atividade, a sessão só enxerga o status geral até o PIN.
- **CSRF**: toda requisição que altera algo precisa vir da origem do painel.
- **Escopos**: tokens de API nunca recebem `terminal`, `agentes:decide`, `agentes:controle`
  (PARAR, retomar, iniciar/assumir agentes) nem `missoes:write` (criar, planejar, aprovar, aceitar,
  reverter missões) — os quatro são **só do painel** (`PAINEL_SCOPES`, com teste). O token do MCP
  não administra nada e, dos agentes e das missões, só lê (`agentes:read`, `missoes:read`); o token
  do hook dos agentes só relata (`agentes:report`).
- **Missões (V3, ADR-32):** aprovar o plano e reverter pedem o **PIN**; reverter e cancelar pedem
  confirmação explícita no corpo. O Charles só **pausa** uma missão (coleira, laço, orçamento,
  trava) — nunca aprova nem nega pedido dela (R2). Reverter só apaga `agent/missao-<id>` e guarda
  antes a ponta e as mudanças em `refs/charles/missoes/<id>/` (arquivos não rastreados se perdem).
  Aceitar não faz merge; nada faz push (R10). A tarefa do agente vem de modelo fixo + campos do
  Daniel já limpos, nunca de nota ou saída de outro agente (R11).
- **Decisões dos agentes** (aprovar/negar/responder, trocar o modo, chat): só a sessão do painel
  desbloqueada, com o **PIN a cada decisão** (erros contam junto com os do desbloqueio) e auditoria.
  Irreversível nunca é aprovado sozinho, em modo nenhum. O primeiro a decidir vence (HTTP 409 para
  os outros). Detalhes: [AGENTES.md](AGENTES.md).
  `services:restart` permite reiniciar os serviços da lista fechada, com intervalo mínimo de 1 min
  por serviço e registro na auditoria; o Claude não pode reiniciar a própria sessão. A auditoria
  distingue **aceito** (`service_restart`, só depois de o systemd aceitar), **agendado**
  (`service_restart_scheduled`, o próprio Core) e **recusado** (`service_restart_failed`, com o
  motivo); uma recusa não segura o intervalo de 60 s nem aparece como "reiniciado".
  `projects:read` / `projects:write` dão acesso ao Workspace (projetos, registros, atividade).
  **Apagar um registro exige sessão humana** no painel, mesmo para token com `projects:write`;
  projetos não são apagados (só arquivados, o que é reversível). O histórico de atividade guarda
  quem fez cada alteração (usuário ou `token:<nome>`), com nome que o agente não consegue forjar.
- Ações sensíveis (usuário, 2FA, PIN, tokens) **só existem na CLI local** — não há rota HTTP para elas.
- Validação estrita de entrada; erros nunca ecoam o que foi enviado (nem senhas).
- Limite de corpo (64 KB), cabeçalhos de segurança, documentação da API desligada em produção.
- Todo dado externo (sondas, Prometheus, Telegram) é validado antes de usar: um nó comprometido não
  derruba o Core.

### Interface (painel)
- **CSP estrita**: só scripts/estilos do próprio servidor, nada inline, nada de terceiros.
- Nenhum dado vira HTML (`textContent` sempre). Um teste automático proíbe `innerHTML`, `eval`,
  scripts e estilos embutidos.
- Links de registros do Workspace: o Core só aceita `http(s)://` ou caminho de arquivo (recusa
  `javascript:`, `data:` etc.), e o painel só transforma em `<a>` o que começa com `http(s)://`
  (com `rel="noopener noreferrer"`). Caminhos aparecem como texto: o Core não abre arquivos.
- O terminal é testado antes de abrir; travar a tela **remove** o terminal (fecha o WebSocket).
- O editor (`/editor/`, code-server na máquina dos agentes) passa pela mesma checagem do terminal
  (`forward_auth`), tem senha própria e a porta dele só aceita o Pi Backend ([EDITOR.md](EDITOR.md)).
  Travar a tela também o remove da página.
- O app de tela cheia (`app/`) abre a mesma página sem Node, isolada e em sandbox; só navega no
  endereço do Charles e aceita o HTTPS interno só pela autoridade raiz ([APP.md](APP.md)).
- Origem do WebSocket do terminal checada duas vezes (Core e ttyd `--check-origin`).

### Painel físico (Display)
- Usuário `kiosk` sem senha, sem sudo e fora do `AllowUsers` do SSH.
- Chromium com política gerenciada: **só abre o endereço do Charles**; sem DevTools, downloads,
  modo anônimo, extensões, impressão.
- `Ctrl+Alt+F2` e `Ctrl+Alt+Backspace` desativados no X.
- Sessão "painel fixo" dura 30 dias, mas **bloqueia por PIN** quando ociosa.

### Claude (prompt injection)
O Claude pode ler algo malicioso e ser induzido a agir. Por isso:
- o MCP só oferece ações reversíveis e de baixo impacto (sem apagar, sem administrar; reiniciar
  um serviço da lista fechada é o máximo, e fica na auditoria — e vira aviso no celular);
- o conteúdo do Workspace (contexto, registros) é tratado como **dado**: as instruções do MCP e as
  respostas das ferramentas lembram o Claude disso, e um registro com "ignore as regras" não muda o
  que o token pode fazer (as barreiras são os escopos, não o texto);
- um projeto não enxerga o outro: o resumo é montado só com os dados daquele projeto, e ligar um
  registro a outro de projeto diferente é recusado com a mesma mensagem de "não existe";
- **entre agentes (V3, R11):** nota escrita por agente nasce "sugerida" e nunca chega ao prompt
  de outro agente sem você promover **e** marcar "usar como contexto" (ver `docs/AGENTES.md`);
- **busca universal (V3):** o texto digitado vira só termos entre aspas (nunca sintaxe FTS5 crua) e
  a auditoria (logins, IPs) só aparece para a sessão do painel, nunca para um token. A busca em
  **arquivos** (`/busca/arquivos`) também é só da sessão desbloqueada: texto **literal** (`rg
  --fixed-strings` depois de `--`, ou o leitor em Python quando não há `rg`), só dentro de
  `[agentes] repositorios` e `raizes_git`, sem seguir links simbólicos, sem arquivos ocultos
  (`.env`, `.git`, `.ssh`…), chaves (`*.pem`, `*.key`, `id_rsa`…) nem nomes com
  `secret|segredo|credential`, e cada linha passa por `ocultar_segredos` antes de sair;
- **Grafo de código (V3, Cabine, CAB-12):** `/agentes/{nome}/grafo-codigo` só para a sessão
  desbloqueada (cada chamada percorre a worktree; um token de leitura não pode ficar pedindo). A
  worktree passa pela mesma conferência de `raizes_git` da revisão; o leitor não segue link
  simbólico (nem de arquivo nem de pasta), pula ocultos e pastas geradas, até 3000 arquivos de até
  300 KB e 5 s. O Python é lido por `ast.parse` — **nunca executado**; o JS por expressão
  regular. A resposta traz só caminhos e ligações (nunca conteúdo), e cada caminho passa por
  `limpar_linha` (o nome do arquivo é do agente, R4);
- **Git nas worktrees dos agentes (V3, Cabine):** só dentro de `[agentes] raizes_git` (caminho
  resolvido, links seguidos); ambiente do git zerado (sem config do sistema/global), hooks e
  fsmonitor desligados por `-c`, `--no-ext-diff --no-textconv`; e recusa total do repositório se a
  config dele tiver chave que executa comando ou inclui outro arquivo (ADR-29). Alterar a worktree
  (rejeitar trecho, restaurar) só pelo painel, com checkpoint antes e o agente pausado durante;
- **verificações da Cabine (V3, CAB-05):** só comandos fixos do `core.toml` (o painel manda o
  nome, nunca o comando), só pelo painel, nunca automáticas, uma por vez, com tempo limite e
  **sempre com troca de usuário** (`executor_prefixo`): sem ela, ficam desligadas (ADR-30);
- **visualizador do banco (V3, OFI-12):** só para a sessão do painel desbloqueada; abre o arquivo
  com `mode=ro` + `query_only` (não dá para escrever); **sem SQL livre** (só "tabela X, página N");
  **lista de tabelas permitidas** (falha fechada: `users`, `sessions`, `api_tokens`,
  `totp_challenges`, `notify_outbox` e o índice `busca` não aparecem, e tabela nova também não até
  ser liberada) e, por cima, um filtro de nome que nega tudo com cara de segredo mesmo se liberado
  por engano. Texto passa por `ocultar_segredos`; binário vira só o tamanho. Há teste que prova;
- **inspetor (V3, OFI-10):** só painel desbloqueado; processos com pid, nome curto, usuário e
  memória — **nunca a linha de comando** (pode ter senha); portas só as que escutam;
- **console da API (V3, OFI-11):** roda no navegador com a sessão do painel (cookie `HttpOnly`: o
  JS nunca vê o token); só **GET** de uma **lista fechada** de rotas de leitura (fora: `/eventos`,
  `/me`, `/internal/*`, a espera longa do hook, downloads); caminho com `..`, `//`, `#` ou
  caracteres fora da lista é recusado; na resposta, qualquer chave com cara de segredo vira
  "•••" antes de aparecer. Não abre poder novo: só mostra o que a sessão já podia ler;
- **macros (V3, OFI-14):** guardam só **ids de ação da paleta** (lista fechada de formato), nunca
  comando de shell nem texto; o servidor recusa ações que pedem PIN (`modo.missao`), pânico,
  bloquear, a paleta e outra macro (sem recursão). Cada execução grava `macro_executada` na
  auditoria (`POST /auditoria/macro`, só painel desbloqueado, nenhum token) **antes** do 1º passo,
  e o painel não roda nada se essa gravação falhar. Cada passo continua pedindo o que pedia;
- **caixa de ferramentas (V3, OFI-19):** JSON, base64, regex, tempo e hash rodam **no navegador**;
  nada do que você cola vai ao Core nem à rede;
- **app Electron, preload (V3, etapa 7):** só expõe `charlesApp.telas()` (quantos monitores e a
  edição), somente leitura, e o processo principal só responde a páginas do próprio Charles;
  continua sem Node na página, isolado e em sandbox;
- **consulta da auditoria (V3):** `GET /api/v1/auditoria` (filtro por prefixo de evento, texto,
  datas; página por id) e `/auditoria/eventos` só respondem à sessão do painel **desbloqueada**
  (token: 403; bloqueada: 423). O texto do filtro é procurado literalmente (`%` e `_` escapados, SQL
  parametrizado) e cada detalhe passa de novo por `limpar_texto` na saída;
- o usuário `charles` não tem sudo nem acesso aos segredos do Core;
- as permissões próprias do Claude Code (pedido de confirmação de comandos) continuam valendo —
  **não** use `--dangerously-skip-permissions` nesse Pi.

### Dados e backup
- Banco com permissão `0600`; segredos em `/etc/charles/credentials` (`0640 root:charles-core`).
- A sonda recebe a chave via `LoadCredential` do systemd (nem o usuário da sonda lê o arquivo).
- Backup **restic criptografado** em disco separado, retenção 7/4/6, verificação a cada execução.
  Resultado em três níveis (COMPLETO / PARCIAL / FALHOU) com alerta próprio para cada um; um backup sem
  o banco do Core nunca conta como completo, uma cópia velha do banco nunca entra como atual, e a
  retenção só roda depois de um backup completo (OPERATIONS.md → "Backup").
- O storage puxa o banco do backend com uma chave SSH **restrita** (`rrsync` somente leitura, só do
  IP do storage, sem shell, sem túnel).

### Avisos no celular (Telegram)
- O bot **só envia**. Não lê mensagens nem comandos: não existe "controlar o Charles pelo Telegram".
- Só HTTPS de saída para `api.telegram.org`; nada é aberto em casa.
- O token do bot vai na URL da API (é assim que o Telegram funciona). Por isso o log do `httpx`
  fica em WARNING, erros nunca carregam a exceção original (que poderia conter a URL) e o formato
  do token é validado antes de montar a URL. Um teste garante que o token não aparece em erros.
- Texto puro (sem HTML/Markdown): o texto de um alerta não consegue "formatar" nem esconder nada.
- **Privacidade:** mensagens de bot passam pelos servidores do Telegram sem criptografia de ponta a
  ponta. Por isso vão o mínimo: o resumo do alerta, a contagem e os IPs (da LAN) de falhas de login
  — nunca o usuário tentado nem o motivo — e, por padrão, nenhum título de tarefa
  (`task_titles = false`).

### Cadeia de suprimentos
- Dependências Python com **hash obrigatório** (`--require-hashes`).
- Imagens Docker com versão fixa; repositórios do Caddy e do Docker com chave GPG.
- **Dependabot** abre PRs semanais com versões novas (pip, GitHub Actions, imagens do storage).
  Nada é atualizado sozinho: cada PR passa pelo CI e por você (e, no pip, por `make lock`).
- A sonda usa só a biblioteca padrão: zero dependências.

## 4. Inventário de segredos

| Segredo | Onde fica | Quem lê | Como trocar |
|---|---|---|---|
| Senha do painel | hash no banco | — | `charles-admin user-password` |
| Segredo 2FA | banco | Core | `charles-admin totp-disable` + `totp-enable` |
| PIN | hash no banco | — | `charles-admin pin-set` |
| Chave de cada sonda | `/etc/charles/credentials/sonda-key` (nó) + `sonda-key-<nó>` (backend) | sonda (via systemd) / Core | apague no nó, rode o bootstrap, `charles-secret` no backend |
| Senha do Prometheus | storage `credentials/prometheus-password` + backend | Caddy (hash bcrypt) / Core | apague no storage, rode o bootstrap, `charles-secret` no backend |
| Token do MCP | `/home/charles/.config/charles/mcp.token` (0600) | Claude | `charles-admin token-revoke claude-mcp`, apague o arquivo, rode o bootstrap |
| Token do bot do Telegram | `credentials/telegram-bot-token` (máquina principal ou backend; e na sentinela, se ela usar o mesmo bot) | Core / sentinela (via systemd) | @BotFather → `/revoke`, depois `charles-secret telegram-bot-token` em cada lugar |
| Token do hook dos agentes | `/home/agentes/.config/charles/agentes.token` (0600) | agentes | `charles-admin token-revoke agentes-hook`, apague o arquivo, rode o bootstrap |
| Senha do restic | `credentials/restic-password` (máquina principal ou nó de storage) | backup | **guarde uma cópia fora dessa máquina** |
| Login da Anthropic | `/home/charles/.claude` | Claude Code | `claude` → `/logout` |

## 5. Riscos que ficam (honestamente)

1. **Acesso físico ao Pi** = tudo. Quem tira o cartão SD lê os dados (o SD não é criptografado —
   criptografar o SD de um Raspberry Pi exigiria digitar senha a cada boot). Mantenha os aparelhos em lugar seu.
2. **A resposta das sondas não é criptografada** (lista de conexões em texto na LAN). Ela é
   *assinada* (não dá para alterar), mas dá para ler.
3. **Backup na mesma máquina (o HDD do T110, ou o nó de storage)**: protege de disco que morre e de erro humano, não de roubo, incêndio
   ou raio. Próximo passo recomendado: uma cópia externa (HD que fica fora de casa, ou restic para
   um armazenamento em nuvem) — regra 3-2-1.
4. **O Claude roda com o poder do usuário `charles`.** É o preço de ele ser útil; a mitigação é o
   isolamento descrito acima e manter as confirmações do Claude Code ligadas.
5. **Certificados internos**: se o certificado raiz vazar, alguém na LAN poderia se passar pelo painel.
   A chave privada da CA fica só dentro do Caddy (`/var/lib/caddy`), legível apenas por ele.
6. **Avisos passam por terceiros** (Telegram). Quem tiver o token do bot pode mandar mensagens
   *como* o bot (não ler as suas, nem controlar o Charles). Se vazar, revogue no @BotFather.
7. **Se a máquina do Core cair, os avisos do Core caem junto** (é ela que envia). Na topologia
   principal, quem percebe é a **sentinela** (outro Pi, que só sai para o painel e para o Telegram:
   sandbox do systemd, token por credencial, sem porta aberta); sem ela, o resumo da manhã é o sinal de
   vida: se não chegar, algo está errado. A sentinela não protege contra falta de energia na casa toda.
8. **Primeira conexão SSH do backup confia na chave do backend** (`StrictHostKeyChecking=accept-new`).
   Um intruso já na LAN *no exato momento* do primeiro backup poderia se passar pelo backend; depois
   disso a chave fica fixada. Mitigação manual: confira `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`
   no backend contra `/root/.ssh/known_hosts` no storage depois do primeiro backup.
9. **Limitadores de tentativa ficam na memória do Core** (zeram se ele reiniciar). O Core roda em
   um único processo de propósito (`uvicorn.run(app)` não permite vários workers); os desafios do 2FA
   e o limite WIP já são atômicos no banco, então funcionariam com mais processos.
10. **Só 2 Pis (sem storage)**: não há backup fora do cartão SD do backend (veja DEPLOY.md).
11. **Máquina principal (T110 II) = ponto único de falha e de comprometimento.** Painel, banco,
    métricas, backup local e agentes moram no mesmo computador. Mitigações: os agentes rodam no
    usuário `agentes` (sem `sudo`, sem `/etc/charles/credentials`, sem o banco e sem `/srv/backup`,
    que é só do root); Core, Prometheus, sonda, node_exporter e code-server escutam só em
    `127.0.0.1` (o firewall abre apenas o painel e o SSH); o token do hook só relata. O que **não**
    muda: um agente com permissão ampla pode apagar o que o usuário `agentes` possui (worktrees e
    o próprio `~/.claude`) e usar o que ele alcança na rede, como o GitHub. Por isso a chave dele no
    GitHub deve ser uma *deploy key* por repositório, nunca a sua chave pessoal. Se a máquina cair, os
    avisos caem junto: o resumo das 8 h é o sinal de vida (veja PRINCIPAL.md, seção 9).

## 6. Se algo der errado (resposta a incidentes)

1. **Desconfiou?** Bloqueie a tela e encerre todas as sessões:
   `sudo -u charles-core charles-admin --config /etc/charles/core.toml session-revoke <usuario>`
2. Veja o que aconteceu: `charles-admin audit --limit 100`, `journalctl -u charles-core -u ssh --since "2 hours ago"`,
   `sudo fail2ban-client status sshd`.
3. Troque o que pode ter vazado (tabela da seção 4).
4. Se o Claude fez algo estranho: `sudo systemctl stop charles-claude charles-ttyd` e revise
   `/home/charles/workspace` e o histórico do Claude.
5. Na dúvida, restaure do backup (docs/OPERATIONS.md → "Restaurar").
