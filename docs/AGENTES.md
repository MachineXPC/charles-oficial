# Agentes na bancada (etapa 1: somente leitura)

**Agente** = uma sessão do Claude Code trabalhando sozinha num *worktree*/branch próprio.
(As coletas de monitoramento dos nós se chamam **sondas**; antes também eram "agentes".)

Nesta etapa a bancada só **mostra**:

- quem está trabalhando, no quê, em qual worktree/branch, e o **plano** de cada agente;
- a fila **"Esperando você"**: pedidos de permissão e perguntas dos agentes, com o **risco** do
  comando (normal, alto, irreversível);
- a **atividade** ao vivo.

Quem **aprova ou nega** ainda é você, **no terminal do próprio agente** (o diálogo de permissão do
Claude Code). Assim que você responde lá, a decisão sai da fila em todas as telas. Aprovar/Negar
pelo painel chega na etapa 2, atrás de PIN/2FA e nunca no modo vitrine.

## Como funciona

```
Claude Code (agente)  ──hook──▶  charles_hook.py  ──HTTPS + token──▶  Charles Core  ──SSE──▶  bancada
  evento (ação,                   traduz e envia                       guarda e avisa        (hub e
  pedido de permissão…)           (nunca bloqueia)                     o que mudou            satélites)
```

1. O Claude Code chama um **hook** a cada evento (início, pedido, ação, pedido de permissão, fim).
2. O hook (`scripts/agentes/charles_hook.py`, só biblioteca padrão do Python) traduz o evento e
   envia ao Core com um **token que só pode relatar** (escopo `agentes:report`): não lê nada, não
   aprova nada.
3. O Core esconde segredos (tokens, senhas, chaves) do texto, classifica o risco, guarda e avisa
   todas as janelas abertas pelo fluxo ao vivo (`/api/v1/eventos`, SSE).
4. Se a decisão ficar esperando e o Telegram estiver ligado, chega um aviso no celular com o nome
   do agente e o tipo — **nunca o comando** (os detalhes ficam na bancada).

| Evento do Claude Code | Vira no Charles |
|---|---|
| `SessionStart` | agente aparece (com worktree e branch) |
| `UserPromptSubmit` | "recebeu um pedido" |
| `PreToolUse` | ação atual; `TodoWrite` vira o **plano**; `AskUserQuestion` vira **pergunta** na fila |
| `PermissionRequest` | **decisão** na fila "Esperando você" |
| `PostToolUse` / `PostToolUseFailure` | a ação rodou: a decisão (se havia) sai como **aprovada no terminal** |
| `PermissionDenied` | decisão sai como **negada** |
| `Stop`, `SessionEnd`, novo pedido | o que estava pendente **expira** (o agente seguiu adiante) |

## Onde os agentes rodam

**Não nos Raspberry Pi.** O Pi Backend (1 GB) já está no limite com o Core e uma sessão do Claude;
o Pi Display (3B) só mostra o painel. Os agentes precisam de uma máquina própria (um "servidor dos
agentes": mini PC, PC reaproveitado ou nuvem — ainda em aberto). O Core pode continuar no Pi
Backend: guardar o estado dos agentes é leve (algumas escritas pequenas por minuto; a atividade
fica só na memória).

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

Os hooks são `async`: rodam em segundo plano e **nunca atrasam** o agente. O script nunca imprime
nada e sempre sai com código 0 (código 2 bloquearia a ação do agente).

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
- O Core esconde segredos (tokens `ghp_…`, `sk-…`, `Bearer …`, `senha=…`, chaves privadas,
  `usuário:senha@` em URLs) **antes** de gravar ou mostrar, e corta textos longos. Mesmo assim,
  evite colar segredos em pedidos aos agentes.
- Bloqueado (modo vitrine), o painel só mostra **quantas** decisões esperam — nunca quais.
- O risco ("irreversível") é um **alerta visual**, não uma trava: quem barra é o diálogo de
  permissão do próprio Claude Code. Não rode agentes com `--dangerously-skip-permissions`.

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
modo = "copiloto"        # autonomo | copiloto | manual — nesta etapa só aparece no painel
aviso_telegram = true    # avisa no celular quando um agente fica esperando você
max_janelas = 16         # conexões ao vivo (SSE) ao mesmo tempo
```
