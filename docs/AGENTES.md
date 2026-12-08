# Agentes na bancada

> **Nota (2026-12-08):** hoje um agente da bancada é uma sessão do Claude Code (`RuntimeTmux` + hook). É um
> **runtime legado, marcado para substituição**; o que vem no lugar ainda não foi decidido. As regras de
> risco, fila "Esperando você" e PIN abaixo valem para qualquer runtime. Estado atual: [README.md](../README.md).

**Agente** = uma sessão do Claude Code trabalhando sozinha num *worktree*/branch próprio.
(As coletas de monitoramento dos nós se chamam **sondas**; antes também eram "agentes".)

Na bancada você:

- **vê** quem está trabalhando, no quê, em qual worktree/branch, o **plano** de cada agente e a
  **atividade** ao vivo;
- **decide** a fila **"Esperando você"**: pedidos de permissão (com o **risco** do comando: normal,
  alto, irreversível) e perguntas dos agentes. **Cada decisão pede o seu PIN** (ou a senha, se
  você não tiver PIN). Você também pode responder no terminal do agente: **o primeiro vence**;
- **escolhe quem dirige** (com PIN):

  | Modo | O que acontece com um pedido de permissão |
  |---|---|
  | **Autônomo** | só **leitura** reconhecida com certeza é aprovada sozinha; normal, alto e irreversível vêm para a fila |
  | **Co-piloto** (padrão) | tudo vem para a fila |
  | **Manual** | tudo vem para a fila: você está dirigindo, o Charles mostra e espera (não nega sozinho) |

  **A IA nunca decide ação de risco, em modo nenhum.** Quem classifica o risco é código
  determinístico (`classificar_risco`), que falha fechado: só é "leitura" o que é reconhecido com
  certeza (ferramentas `Read`/`Glob`/`Grep`/`LS` e uma lista curta de comandos como `ls`, `cat`,
  `git status`, sem redirecionamento, `;`, `&&`, `$(...)`, crase, `sudo`, `xargs`…). Na dúvida, vai
  para você. Irreversível nunca é aprovado sozinho. Perguntas sempre esperam você.

  Nota honesta: o Claude Code normalmente já permite leitura sem pedir, então o pedido de permissão
  de leitura quase não chega ao Charles. Na prática o autônomo **quase não aprova nada sozinho** —
  é exatamente a intenção.
- **conversa** com os agentes pelo chat: a mensagem chega quando o agente termina a vez, e ele
  continua a partir dela. Os atalhos `/plano`, `/revisar`, `/testar` e `/explicar` viram pedidos
  prontos.

Bloqueado (modo vitrine), nada disso aparece: nem a fila, nem os botões, nem o chat.

## Como funciona

```
Claude Code (agente)  ──hook──▶  charles_hook.py  ──HTTPS + token──▶  Charles Core  ──SSE──▶  bancada
  evento (ação,                   traduz, envia e,                     guarda e avisa        (hub e
  pedido de permissão…)           se for o caso, espera                o que mudou            satélites)
                                  a sua decisão          ◀──────────── você decide (PIN) ◀─────┘
```

1. O Claude Code chama um **hook** a cada evento (início, pedido, ação, pedido de permissão, fim).
2. O hook (`scripts/agentes/charles_hook.py`, só biblioteca padrão do Python) traduz o evento e
   envia ao Core com um **token que só pode relatar** (escopo `agentes:report`): não lê a bancada e
   não aprova nada — aprovar é só da sua sessão no painel (escopo `agentes:decide`, que nenhum
   token pode ter).
3. O Core esconde segredos (tokens, senhas, chaves) do texto, classifica o risco, guarda e avisa
   todas as janelas abertas pelo fluxo ao vivo (`/api/v1/eventos`, SSE).
4. Se a decisão ficar esperando e o Telegram estiver ligado, chega um aviso no celular com o nome
   do agente e o tipo — **nunca o comando** (os detalhes ficam na bancada).

| Evento do Claude Code | Vira no Charles |
|---|---|
| `SessionStart` | agente aparece (com worktree e branch) |
| `UserPromptSubmit` | "recebeu um pedido" |
| `PreToolUse` | ação atual; `TodoWrite` vira o **plano**; `AskUserQuestion` vira **pergunta** na fila e o hook espera a sua resposta |
| `PermissionRequest` | **decisão** na fila "Esperando você"; o hook **espera** a sua resposta na bancada (ou o modo decide) |
| `PostToolUse` / `PostToolUseFailure` | a ação rodou: a decisão (se havia) sai como **aprovada no terminal** |
| `PermissionDenied` | decisão sai como **negada** |
| `Stop` | o agente terminou a vez; se você mandou mensagem pelo chat, ele **continua** a partir dela |
| `Stop`, `SessionEnd`, novo pedido | o que estava pendente **expira** (o agente seguiu adiante) |

### Quanto tempo o agente espera você

`CHARLES_ESPERA` (no `hook.env`) é quantos segundos o hook espera a sua decisão na bancada:
padrão **1800 (30 min)**. Nesse tempo, o diálogo do terminal não aparece (o agente está esperando
a bancada). Sem resposta, o hook desiste e o terminal pergunta, como antes. Se você prefere
responder sempre no terminal, use `CHARLES_ESPERA=0`.

Perguntas (`AskUserQuestion`): a resposta que você escolhe na bancada chega ao agente como o motivo
de a pergunta ter sido "recusada" — é a forma que o Claude Code oferece; ele lê a resposta e segue.

`CHARLES_ESPERA_CHAT` (padrão 0): quantos segundos o agente fica esperando uma mensagem sua no chat
depois de terminar a vez. Com 0, ele só recebe o que já estava na fila.

## Onde os agentes rodam

**Não nos Raspberry Pi.** O Pi Backend (1 GB) já está no limite com o Core e uma sessão do Claude;
o Pi Display (3B) só mostra o painel. Os agentes precisam de uma máquina com mais folga.

**Hoje: a máquina principal (Dell T110 II).** Os agentes rodam nela, no usuário **`agentes`** (sem
`sudo`, sem acesso aos segredos do Core nem ao disco de backup), e o bootstrap já faz os passos 1 a 6
e 8 abaixo: token do hook, pasta de configuração, hook, `hook.env` e `settings.json`. Faltam só o
login do Claude Code (`sudo -iu agentes claude`) e conferir com o passo 7, como `agentes`. Veja
[PRINCIPAL.md](PRINCIPAL.md). Os passos abaixo valem para quem usa uma máquina de agentes separada
(topologia de 3 aparelhos); guardar o estado dos agentes é leve (algumas escritas pequenas por
minuto; a atividade fica só na memória).

## Passo a passo para ligar um agente

> Comandos com `sudo` rodam no **Pi Backend**; os outros, na **máquina dos agentes**.
> Nenhum passo abre porta para a internet: o hook só faz HTTPS **de saída** para o Core na sua rede
> (ou pela VPN, se estiver fora de casa).

**1. Crie o token do hook** (no Pi Backend). Ele só consegue *relatar*:

```bash
sudo -u charles-core /opt/charles/core/venv/bin/charles-admin --config /etc/charles/core.toml token-create agentes-hook --scopes agentes:report --raw
```

Copie o valor impresso (começa com `charles_`). Ele aparece **uma vez só**. Se perder, revogue
(`token-revoke agentes-hook`) e crie outro.

**2. Na máquina dos agentes, crie a pasta de configuração** (só o seu usuário lê):

```bash
mkdir -p ~/.config/charles && chmod 700 ~/.config/charles
```

**3. Copie o hook** (do repositório clonado nessa máquina):

```bash
cp scripts/agentes/charles_hook.py ~/.config/charles/charles_hook.py
```

**4. Guarde o token num arquivo** (cole o valor quando o terminal ficar esperando e tecle Ctrl+D):

```bash
(umask 077 && cat > ~/.config/charles/agentes.token)
```

**5. Traga o certificado raiz do backend** (o Core usa HTTPS com autoridade própria, a mesma que
você já instalou no seu PC no DEPLOY.md). Na máquina dos agentes:

```bash
scp daniel@192.168.1.10:/etc/charles/pki/backend-root.crt ~/.config/charles/backend-root.crt
```

(Troque usuário e IP pelos do seu Pi Backend.)

**6. Crie o `~/.config/charles/hook.env`:**

```bash
cat > ~/.config/charles/hook.env <<'EOF'
CHARLES_URL=https://charles.home.arpa
CHARLES_TOKEN_FILE=/home/SEU_USUARIO/.config/charles/agentes.token
CHARLES_CA_FILE=/home/SEU_USUARIO/.config/charles/backend-root.crt
EOF
```

Troque `SEU_USUARIO` pelo seu usuário (`echo $HOME` mostra o caminho certo).

**7. Teste** (não mexe em nenhum agente de verdade: aparece como `teste-do-hook`):

```bash
python3 ~/.config/charles/charles_hook.py --teste
```

`HTTP 204 (204 = funcionou)` → pronto. `401` → token errado; `403` → token sem `agentes:report`;
erro de certificado → confira o passo 5.

**8. Ligue o hook no Claude Code.** Junte o conteúdo de
[`scripts/agentes/settings.exemplo.json`](../scripts/agentes/settings.exemplo.json) ao seu
`~/.claude/settings.json` (vale para todas as sessões dessa máquina). Se o arquivo ainda não existe:

```bash
mkdir -p ~/.claude && cp scripts/agentes/settings.exemplo.json ~/.claude/settings.json
```

⚠️ Se `~/.claude/settings.json` **já existe**, não use `cp` (sobrescreveria suas configurações):
abra os dois e copie só o bloco `"hooks"`.

Quase todos os hooks são `async`: rodam em segundo plano e **nunca atrasam** o agente. Três são
síncronos de propósito, porque esperam você: `PermissionRequest`, `PreToolUse` da ferramenta
`AskUserQuestion` e `Stop`. O script só imprime a decisão no formato do Claude Code e sempre sai
com código 0 (código 2 bloquearia a ação do agente). Se o Core cair, ele desiste em silêncio e o
terminal pergunta, como antes.

## PARAR (Charles 3.0)

O botão **PARAR** pausa um agente (ou todos); o **pânico** pausa todos e trava o painel em todas
as janelas. Como funciona, e por que assim:

- **A pausa é cooperativa.** O Charles não congela o processo do Claude Code de fora. Antes de
  **cada** ferramenta, uma entrada síncrona do hook (`charles_hook.py --pausa`, a primeira do
  `PreToolUse` no `settings.exemplo.json`, timeout 3 s) pergunta ao Core
  `GET /api/v1/agentes/controle?agente=<nome>`. Se o agente está pausado, a ferramenta é **recusada**
  (`permissionDecision: deny`) com uma mensagem dizendo para terminar a vez e esperar. Ou seja: o
  agente para **na próxima ação**, não no meio da que está rodando.
- **Core fora do ar não trava o agente**: a consulta tem limite de 1,5 s e, se falhar, a ferramenta
  segue (mesma filosofia da V2: o Charles nunca atrapalha).
- **Custo:** um processo Python curto e uma consulta HTTP por ferramenta. Com o Core na rede local,
  a resposta é de milissegundos; o tempo maior é iniciar o Python (~50 ms). Se isso incomodar,
  remova a entrada `--pausa` — o PARAR ainda vale no fim da vez (`Stop`), só demora mais.
- **No fim da vez (`Stop`)**, um agente pausado **fica parado** e não recebe as mensagens do chat
  (elas ficam guardadas). Se você retomar em até `CHARLES_ESPERA_PAUSA` segundos (padrão 100; o
  `Stop` tem timeout de 120 s), ele continua sozinho; senão, ele para e você o chama no terminal.
- **Encerrar** (com confirmação) pede ao agente para resumir e terminar. Sem runtime (tmux, etapa 4),
  o Charles não fecha a sessão à força; a worktree **nunca** é apagada. Uma sessão nova com o mesmo
  nome começa liberada.
- **Pausar todos** também pega agentes que aparecerem **depois** do clique. Retomar um só, durante a
  pausa geral, libera só ele.
- **Pânico**: pausa todos, trava todas as sessões do painel (modo vitrine) e avisa no Telegram (só o
  fato). Para sair: desbloqueie com o PIN e use **retomar todos**, que pede o PIN de novo.
- Tudo vai para a auditoria (`agente_parar`, `agentes_parar_tudo`, `agente_retomar`,
  `agentes_retomar_tudo`, `agente_encerrar`, `agentes_panico`, `agentes_sair_panico`).
- O escopo `agentes:controle` é **só do painel**: nenhum token (hook, MCP) consegue parar, retomar
  ou acionar o pânico — nem desfazer um PARAR do Daniel.

## Plano de passos (Charles 3.0)

Cada agente tem **duas camadas** de plano:

- **Plano do agente**: a lista de tarefas que o próprio Claude Code mantém (`TodoWrite`), relatada
  pelo hook. É a fonte do **progresso real** (pendente → fazendo → feito).
- **Plano do Daniel**: o plano que você escreve no painel (`PUT /api/v1/agentes/<nome>/plano`, até
  30 passos). Ele fica guardado à parte e o agente o recebe como **mensagem** (a mesma fila do chat:
  chega quando ele terminar a vez; pausado, espera a retomada), pedindo que ele atualize a própria
  lista. Por quê assim: não existe um jeito documentado de editar a lista de tarefas do Claude Code
  por fora, e uma mensagem deixa o agente explicar se discordar. **Limite honesto:** o Charles não
  garante que o agente siga o plano; o que mostra o andamento é o plano do agente.
- Editar o plano é como mandar mensagem: só pelo painel desbloqueado (escopo `agentes:decide`), sem
  PIN, com auditoria (`agentes_plano`) e segredos escondidos.

## Regras que você ensina e precedentes (Charles 3.0)

Uma regra diz o que fazer quando um pedido de permissão casa com um padrão (`/api/v1/regras`):

| Efeito | O que acontece |
|---|---|
| `perguntar` | vai para a fila "Esperando você", **mesmo** onde o modo aprovaria leitura sozinho |
| `negar` | recusado na hora; o agente lê `Regra do Daniel #N: <seu motivo>` e segue sem aquilo |

- **Não existe regra de aprovar** (R2): nem a API nem o banco aceitam. A regra é avaliada **antes**
  do modo e só pode deixar o resultado **mais restrito**; isso é coberto por um teste que passa por
  todas as combinações de modo × tipo × risco × efeito.
- Casamento: `contem`, `comeca` (início do comando) ou `regex`; opcionalmente só para uma
  ferramenta (`Bash`, `Write`...) ou um agente. Se duas casarem, `negar` vence.
- Vale só para **pedidos de permissão**; perguntas do agente (`AskUserQuestion`) sempre esperam você.
- Criar, ligar/desligar e apagar: painel desbloqueado, sem PIN (deixar mais restrito não precisa),
  com auditoria `regras_*`. As regras ficam em memória (relidas a cada mudança) para não custar uma
  leitura de disco a mais por pedido.
- **Precedentes** (`GET /api/v1/agentes/decisoes/<id>/precedentes`): "da última vez você negou
  isto". Junta pedidos com a mesma ferramenta e as 2 primeiras palavras do comando (`bash|git push`)
  que **você** aprovou ou negou (aprovações do modo e negações de regra ficam de fora). Só mostra;
  nunca decide.

## Notas e memória (Charles 3.0)

Notas por escopo (**global**, de um **projeto** ou de um **agente**), com tags e busca
(`/api/v1/notas`, e também na busca universal `/api/v1/busca`).

- **Você** cria, edita e apaga notas pelo painel desbloqueado (escopo `agentes:decide`, sem PIN, com
  auditoria `notas_*`).
- **Um agente só sugere** (`POST /api/v1/agentes/notas/sugerir`, com o token do hook). A sugestão
  nasce `sugerida`, fica numa fila e espera você **promover** ou **rejeitar**. No máximo 20 sugestões
  pendentes por agente (um agente em laço não enche sua fila).
- **"Usar como contexto"** é uma marca à parte que **só você liga**, nota por nota. Só nota ativa e
  marcada pode entrar no prompt de um agente (`contexto_para` no domínio; vai ser usado pelas
  missões). Promover uma sugestão **não** liga a marca.
- Por quê tanta cerimônia (regra R11): texto escrito por um agente é **dado**, não instrução. Sem
  isso, um agente que leu algo malicioso poderia escrever uma "nota" com ordens e ela viraria
  instrução para os outros agentes (injeção de prompt entre agentes).
- **Limite atual:** a rota de sugestão existe e está testada, mas o lado do agente (um comando ou
  ferramenta para ele sugerir) ainda não foi feito.

## Um worktree por agente

Cada agente trabalha no próprio worktree/branch para não pisar na sua edição manual nem na de
outro agente:

```bash
git worktree add ../wt/web-hud -b agent/web-hud
cd ../wt/web-hud && claude
```

O nome do agente na bancada é o nome da pasta (`web-hud`). Para escolher outro, rode com
`CHARLES_AGENTE=meu-nome claude`. Quando terminar e der merge, remova o worktree com
`git worktree remove ../wt/web-hud` (apaga a pasta do worktree; o branch continua).

Conflito entre um agente e a sua edição manual vai virar uma decisão na fila na etapa 4 (editor).

## Segurança

- O token do hook **só relata** (`agentes:report`): não lê agentes, não aprova, não vê o painel.
  Sessões do painel **nunca** têm esse escopo.
- O **Claude principal** do Charles (o do terminal) **consulta** os agentes pelo MCP
  (`charles_agentes`, `charles_decisoes`, `charles_agentes_atividade`, escopo `agentes:read`), mas
  não decide nem troca o modo: pergunte a ele "o que os agentes estão fazendo?" ou "tem algo
  esperando eu aprovar?". Para decidir, ele te manda para a bancada.
- **Decidir** (aprovar, negar, responder, trocar o modo, mandar mensagem) exige a sessão do painel
  **desbloqueada** e, a cada decisão e troca de modo, o **PIN**. PIN errado conta junto com os do
  desbloqueio: depois do limite, a sessão é encerrada. Toda decisão e troca de modo vai para a
  auditoria (`charles-admin audit`).
- No modo **autônomo**, o Claude Code ainda roda dentro das permissões que você configurou nele; o
  Charles só responde por você o que é somente leitura. Todo o resto espera você.
- O Core esconde segredos (tokens `ghp_…`, `sk-…`, `Bearer …`, `senha=…`, chaves privadas,
  `usuário:senha@` em URLs) **antes** de gravar ou mostrar, e corta textos longos. Mesmo assim,
  evite colar segredos em pedidos aos agentes.
- Bloqueado (modo vitrine), o painel só mostra **quantas** decisões esperam — nunca quais.
- O risco é uma regra simples (padrões de comando), não uma análise perfeita: um comando perigoso
  escrito de um jeito incomum pode ser classificado como normal. Por isso o padrão é **co-piloto**.
  Não rode agentes com `--dangerously-skip-permissions` (aí nenhum pedido chega ao Charles).

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Agente não aparece | hook não configurado ou Core inacessível | rode o `--teste` (passo 7) na pasta do agente |
| Decisão não sai da fila | você respondeu "não" e o agente seguiu sem pedir de novo | ela expira no próximo pedido ou quando o agente para |
| "sem sinal" no agente | nenhum evento há 30 min (sessão caiu?) | veja o terminal do agente |
| Bancada mostra "reconectando…" | o fluxo ao vivo caiu | ela continua atualizando a cada 10 s; volta sozinha |
| "janelas demais" | mais de 16 janelas abertas ao mesmo tempo | feche alguma, ou aumente `[agentes] max_janelas` no `core.toml` |

## Configuração no Core (`core.toml`, opcional)

```toml
[agentes]
modo = "copiloto"        # autonomo | copiloto | manual — o padrão; depois você troca pelo painel (PIN)
aviso_telegram = true    # avisa no celular quando um agente fica esperando você
max_janelas = 16         # conexões ao vivo (SSE) ao mesmo tempo
max_simultaneos = 8      # agentes vivos ao mesmo tempo; a sessão além disso nasce PAUSADA (V3)
# janela_execucao = "08:00-22:00"  # MIS-17: agente só COMEÇA nesse horário (hora local); vazio = sempre
caixa_preta_dias = 30    # retenção da caixa-preta (o menor entre dias e linhas)
caixa_preta_linhas = 50000
raizes_git = ["/home/agentes/wt"]  # Cabine: só roda git em worktrees DENTRO destas pastas (vazio = desligado)
executor_prefixo = ["sudo", "-n", "-u", "agentes", "--"]  # Cabine: obrigatório para as verificações
verificacao_timeout = 300
[agentes.verificacoes]   # nome = comando fixo (sem shell); o painel só escolhe o nome
testes = ["make", "test"]
lint = ["make", "lint"]
tipos = ["make", "typecheck"]
```

### Cartão de pedido (Cabine)

`GET /api/v1/agentes/decisoes/{id}/cartao` junta, para uma decisão: **intenção** (o passo do plano
em andamento, se o agente usa o `TodoWrite`), **comando**, **arquivos** (no `Edit`/`Write`, o
arquivo; no `Bash`, palavras que parecem caminho — marcadas como **estimativa**), **risco** com o
porquê, **"se negar, o que acontece"** e os **precedentes**. Os textos são **fixos** por ferramenta
e por nível de risco: nada é escrito por modelo, para o cartão não "vender" a ação.

### Pedidos prontos (Cabine)

`POST /api/v1/agentes/{nome}/cabine/{pedido}` `{"texto"?, "trecho"?}` manda ao agente uma mensagem
feita de um **modelo fixo** + o seu texto (+ o trecho do diff, se indicado): `por-que` ("por que
você fez isso?"), `alternativas` (duas abordagens com prós e contras, sem implementar),
`lateral` (pergunta rápida), `commit` (sugira a mensagem — o modelo diz **não commitar nem dar
push**) e `aula` (explique o porquê de cada mudança). É uma mensagem comum: chega quando o agente
termina a vez, então não interrompe; a resposta aparece no chat/atividade.

### Passo a passo (Cabine)

- `PUT /api/v1/agentes/{nome}/passo-a-passo` liga; a partir daí, **cada passo concluído** do plano
  do agente (o `TodoWrite`) o pausa, com o motivo "concluiu “…”; espere o Daniel liberar".
  `POST .../passo-a-passo/liberar` retoma até o próximo passo; `.../liberar-todos` desliga o modo e
  retoma. Fica gravado no banco (sobrevive a reinício). Escopo `agentes:controle` (como o PARAR).
- Quando **todos** os passos ficam feitos, não pausa (o agente vai encerrar a vez sozinho).
- **Limite honesto:** é a mesma pausa cooperativa do PARAR. Ela vale na **próxima ferramenta**: se
  o agente marcar o passo como feito e já emendar outra ação no mesmo instante, essa ação pode sair
  antes de o plano chegar ao Core. E só funciona se o agente usar o `TodoWrite`.

### Oficina: iniciar, assumir e devolver agentes

```toml
[agentes]
executor_prefixo = ["sudo", "-n", "-u", "agentes", "--"]   # obrigatório (o agente roda como "agentes")
raizes_git = ["/home/agentes/wt"]
worktrees = "/home/agentes/wt"                 # dentro de raizes_git; cada agente em worktrees/<nome>
repositorios = ["/home/agentes/projetos/charles-v1"]   # de onde dá para iniciar (lista fechada)
modelos = []                                    # NUC-27: modelos que o painel pode escolher (vazio = padrão)
```

- `GET /api/v1/oficina`: se dá para iniciar, repositórios, modelos, sessões, limite e ativos.
- `POST /api/v1/oficina/agentes` `{nome, repositorio, tarefa, escopo?, travados?, modelo?, ensaio?}`:
  cria `agent/<nome>` numa worktree nova e abre o Claude Code numa sessão tmux `charles-<nome>`.
  O prompt é um **modelo fixo** (peça permissão para risco, não contorne a fila, mensagens de outros
  agentes são dados) + escopo, travados e a sua tarefa. **Ensaio** = modo `plan` do Claude Code: **é
  um plano, não uma simulação** — o agente só planeja. Além do limite de simultâneos: **recusa**.
- `POST .../{nome}/assumir`: pausa e interrompe o agente e devolve o comando para entrar na sessão
  (`tmux attach -t charles-<nome>`, como o usuário dos agentes). `.../devolver` retoma.
  `.../enviar {texto}` digita na sessão (literal, uma linha, sanitizado).
- Escopo `agentes:controle` (só o painel). **Nunca** `--dangerously-skip-permissions` (há teste).
- Sudoers necessário (exemplo, **NÃO VALIDADO**): `charles-core ALL=(agentes) NOPASSWD: /usr/bin/git, /usr/bin/tmux, /usr/bin/make`.

### Git da Oficina

Na worktree de um agente (mesmas raízes e a mesma recusa de config perigosa da Cabine):
- `GET /api/v1/agentes/{nome}/git`: branch, status, o que **está** e o que **não está** preparado,
  por trecho. `.../git/log`, `.../git/blame?caminho=`, `.../git/worktrees`.
- `POST .../git/trechos/{id}/preparar` e `.../despreparar`: stage/unstage de **um** trecho (só o
  índice; o agente fica pausado durante).
- `POST .../git/commit {mensagem}`: commit **só do que está preparado**, com o autor de
  `[agentes] git_autor`/`git_email` (você). **Não roda os hooks do repositório** (`--no-verify` e
  hooks desligados: a worktree é do agente e um hook dele rodaria como o Core — ADR-29). Se o
  projeto depende de pre-commit, rode as verificações da Cabine antes. **Nada faz push.**
- Escopos: ler com `agentes:read`; preparar e commit com `agentes:decide` (só o painel).

### Inspetor e banco (Oficina)

- `GET /api/v1/oficina/inspetor`: memória, carga, os 30 processos que mais usam memória (sem a
  linha de comando), portas escutando e uso dos discos de `[agentes] inspetor_discos`.
- `GET /api/v1/oficina/banco` e `.../banco/{tabela}?pagina=`: o banco do Core **só para ler**,
  200 linhas por página, das tabelas permitidas (ver `docs/SECURITY.md`).
- Os dois só com a sessão do painel desbloqueada (nenhum token).

### Log ao vivo (Oficina)

`GET /api/v1/log?agente=&tipo=acao&tipo=aviso&texto=&depois_de=<id>&limite=200` lê a **caixa-preta**
com filtros (o texto é procurado literalmente). Não guarda nada a mais: o log é a caixa-preta
(sanitizada, com a retenção dela). A tela pede `depois_de=<último id>` a cada aviso de atividade.

### Travar arquivos (Oficina/Cabine)

`POST /api/v1/agentes/{nome}/travas {caminho}` (e `.../travas/remover`, `GET .../travas`) diz "este
agente não mexe aqui" (arquivo ou pasta, relativo à worktree). São **três camadas**, porque nenhuma
sozinha é garantia:
1. uma **regra "negar"** (das regras ensinadas) para `Edit/Write/MultiEdit/NotebookEdit` naquele
   caminho — vale quando o Claude Code pede permissão para editar (o padrão do modo `default`);
2. um **aviso** ao agente (mensagem) e, se ele foi iniciado pela Oficina, o caminho no prompt;
3. o **diff** marca `travados_tocados`: arquivo travado que mudou mesmo assim.

**Limite honesto:** um comando de shell (`sed -i`, `cp`…) pode escrever no arquivo sem passar pela
regra, e com `acceptEdits` ligado o Claude Code nem pede permissão para editar. A camada 3 mostra
o que aconteceu, mas não impede. Apagar a trava apaga a regra junto.

### Verificações da Cabine (testes, lint, tipos)

- `GET /api/v1/agentes/{nome}/verificacoes` lista as configuradas e os últimos resultados;
  `POST .../verificacoes/{verificacao}` roda **uma** e devolve código, tempo e as últimas 400 linhas
  da saída (sanitizadas). Só o painel aciona (`agentes:decide`); **nunca roda sozinho** a cada
  mudança — rodar o código do agente é uma ação de risco (R2).
- **Por que o `executor_prefixo` é obrigatório:** quem escreve o `Makefile` e os testes é o
  agente. Rodar isso com o usuário do Core entregaria ao agente o banco e os segredos do Core. Sem
  prefixo de troca de usuário, as verificações ficam **desligadas** (não há "rodar como o Core").
  O prefixo precisa de uma regra no sudoers como
  `charles-core ALL=(agentes) NOPASSWD: /usr/bin/make` — **NÃO VALIDADO** no hardware.
- Uma verificação por vez no Core inteiro (hardware pequeno). No tempo limite, o processo e os
  filhos são encerrados (grupo de processos próprio).

## Revisão na Cabine: diff por trecho e checkpoints (Charles 3.0)

- `GET /api/v1/agentes/{nome}/diff`: o que o agente mudou na worktree dele (contra o `HEAD`, mais os
  arquivos novos ainda não rastreados), separado em **trechos**. Cada trecho tem um `id` calculado
  pelo conteúdo: se o agente mexer de novo, o id muda e uma ação com o id velho dá **409** em vez de
  mexer no lugar errado. O texto passa por `limpar_texto` (segredos escondidos, recuo mantido).
- `POST .../trechos/{id}/rejeitar`: desfaz **só aquele trecho** (`git apply --reverse`). Antes,
  grava um checkpoint; durante, o agente fica **pausado**. Se você apertar PARAR no meio, ou se ele
  já estava pausado, continua pausado depois (a liberação automática só desfaz a própria pausa).
- `POST .../trechos/{id}/aceitar`: só uma **marca de revisão** (não faz stage nem commit). Fica em
  memória: reiniciar o Core apaga as marcas, de propósito — é ajuda visual, não estado do Git.
- `POST .../trechos/{id}/comentar` `{"texto": …}`: vira **mensagem** ao agente, com
  `arquivo:linha` e o trecho junto (ele recebe na próxima vez que o hook entregar mensagens).
- `GET|POST /agentes/{nome}/checkpoints` e `POST .../checkpoints/{n}/restaurar`: checkpoints em
  `refs/charles/checkpoints/<agente>/<n>` (via `git stash create`: não mexem na worktree, no índice
  nem na sua lista de stashes). Restaurar grava **antes** um checkpoint do estado atual.
- Escopos: ler com `agentes:read`; tudo que altera, com `agentes:decide` (só o painel; sem PIN,
  conforme a matriz 6.7). Nada aqui faz commit, push ou merge.
- **Por que `raizes_git`:** o caminho da worktree vem do hook — do agente. Sem a lista, um agente
  poderia dizer que a "worktree" dele é qualquer pasta. Links simbólicos e `..` são resolvidos
  antes de comparar. E o Charles se recusa a rodar git num repositório cuja configuração faça o
  git executar comandos (`core.fsmonitor`, filtros, `include.path`…; ver ADR-29 e `docs/SECURITY.md`).

## Uso e limite de agentes (Charles 3.0)

- `GET /api/v1/agentes/uso?dias=7`: por agente e dia, **ações** (ferramentas usadas), **pedidos de
  permissão** e **minutos ativos** (soma dos intervalos de até 5 min entre eventos: o tempo em que o
  agente ficou esperando você não conta). Vem da caixa-preta, então respeita a retenção dela.
- **Tokens e custo: "n/d".** Os hooks do Claude Code não informam tokens; o Charles não inventa.
- **Limite de simultâneos** (`max_simultaneos`): o Charles não consegue impedir que o Claude Code
  abra, mas uma sessão nova que passe do limite já nasce **pausada** (o hook de pausa recusa a
  próxima ferramenta) e aparece na linha do tempo. Retome quando liberar uma vaga. Agente pausado
  continua contando: o processo dele está vivo e ocupando memória.
- A mesma rota mostra `limite_sugerido`, calculado com a RAM medida desta máquina (reserva de
  2,5 GB para sistema, Core e editor; ~700 MB por agente). No T110 (8 GB) dá 8; num Pi de 1 GB, 1.
  **É chute educado**: meça o RSS dos agentes com os seus projetos e ajuste.

## Resumo dos agentes e agendador (Charles 3.0)

- `GET /api/v1/relatorios/agentes?dias=1..31` (JSON) e `/relatorios/agentes.md` (Markdown para
  baixar): pedidos do período, quantos **você** aprovou/negou, quantos as **suas regras** negaram,
  quantos o modo aprovou (só leitura), expirados, quantos esperam agora, sugestões de nota e o uso
  por agente (ações e minutos; tokens "n/d"). O campo `texto` é exatamente o que iria ao Telegram.
- **No Telegram (opcional, desligado por padrão):** no `[telegram]` do `core.toml`,
  `resumo_agentes = "diario 08:05"` e/ou `resumo_agentes_semanal = "semanal seg 08:10"`. O texto
  leva **só contagens e nomes de agentes** — nunca comando, pedido, resposta ou nota — e termina com
  "Detalhes só no painel". O Telegram continua só avisando.
- **Por que só dois formatos** (`diario HH:MM`, `semanal <seg..dom> HH:MM`): cobre o que o Charles
  precisa sem trazer uma biblioteca de cron (R8) nem uma linguagem que dá para errar sem perceber.
  O horário é no fuso de `[home] timezone`. Se o Core estava desligado na hora, o resumo sai **uma
  vez** quando ele voltar (não acumula); ao ligar pela primeira vez, espera o próximo horário. A
  última execução fica no banco, então reiniciar não repete o resumo do dia.
- Com missões, o resumo ganha **uma linha só com contagens** ("🎯 Missões: 2 andaram · 1 pausa
  automática · 1 esperando você") — nunca título, objetivo ou motivo.

## Missões (Charles 3.0, sistema MISSÃO)

Uma missão é um objetivo seu que **um agente planeja e executa**. Ela não é "100% autônoma": os
pedidos de permissão do agente continuam indo para a fila, e risco é sempre seu (R2).

1. **Criar** (`POST /api/v1/missoes`): título, objetivo, critérios de aceite, prioridade, prazo,
   orçamento (máx. de ações e/ou de minutos), coleira (pastas, ferramentas, horário `HH:MM-HH:MM`)
   e o repositório (da lista `[agentes] repositorios`). Nasce no **backlog**.
2. **Planejar**: o Charles inicia o agente `missao-<id>` pela Oficina, em worktree própria
   (`agent/missao-<id>`), em **modo `plan`** — o Claude Code só planeja, não altera nada. A tarefa
   que ele recebe é um modelo fixo com os campos da missão (nunca nota ou saída de outro agente).
3. Quando o agente termina a vez (`Stop`), a missão fica **aguardando o seu OK**, com o plano do
   TodoWrite à mostra.
4. **Aprovar o plano (PIN)**: o plano é copiado para a missão, a sessão do plano é encerrada e uma
   **sessão nova** abre na mesma worktree em modo `default`, com o plano aprovado no prompt.
   *Por quê sessão nova:* não dá para tirar o Claude Code do modo `plan` por fora com segurança.
5. Quando ele termina, a missão vai para **revisão** com o **relatório de entrega**. Você
   **aceita** (não faz merge: a branch fica para você), **pede ajuste** (vira texto na sessão dele)
   ou **reverte**.

O Charles **pausa** a missão sozinho (nunca nega nada) quando: o agente sai da **coleira**; repete a
mesma ação 5 vezes (**laço**); estoura o **orçamento**; ou fica 15 min sem nenhum evento
(**trava** — conferida quando você olha as missões; esperar uma decisão sua não conta). Retomar é
seu. **Reverter** (PIN + confirmação) descarta a worktree e a branch da missão, mas guarda antes a
ponta da branch e as mudanças não commitadas em `refs/charles/missoes/<id>/{branch,wip}` —
arquivos **não rastreados** não entram (limite do `git stash create`). Para recuperar:
`git branch recuperada refs/charles/missoes/<id>/branch`.

- Escopos: ler com `missoes:read` (o MCP tem: `charles_missoes`, `charles_relatorio`); escrever
  com `missoes:write`, que **só o painel** tem.
- Limites honestos: o "tempo ativo" do orçamento conta desde o início da sessão (aproximação);
  tokens não são contados (o hook não informa). O fluxo com o Claude Code real **não foi
  validado** — veja `docs/V3-PROGRESSO.md`.
