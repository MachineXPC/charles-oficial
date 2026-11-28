# App em tela cheia (etapa 3)

O app (`app/`) é um **cliente leve** em Electron: abre o Charles em tela cheia, como o Steam Big
Picture, com o **hub** no monitor principal e **satélites** nos outros. O Charles continua rodando
no servidor; desligar o PC não para nada (os agentes seguem e as decisões ficam na fila, com aviso
no Telegram).

| Monitor | O que abre (padrão) |
|---|---|
| principal | o hub: a bancada completa (`/`) |
| 2º | a fila "Esperando você" (`/painel.html?p=decisoes`) |
| 3º | os agentes (`/painel.html?p=agentes`) |

Notebook sozinho? Abre só o hub. Ligou ou desligou um monitor? As janelas se reorganizam sozinhas.
O botão ⧉ de qualquer painel abre mais um satélite numa janela do app.

**Atalhos:** `Ctrl+Alt+C` traz o Charles para a frente · `F11` tela cheia ou janela · `Ctrl+Alt+Q` sai.

## Segurança

- A página é a mesma da web, sem acesso ao seu PC: sem Node.js nela, isolada e em sandbox.
- As janelas só navegam dentro do endereço do Charles. Links para fora (só `https://`) abrem no seu
  navegador.
- HTTPS interno: o app aceita o certificado do Caddy se a autoridade estiver instalada no sistema
  (DEPLOY.md) **ou** se você informar a impressão digital dela (`raiz_sha256`, abaixo). Qualquer
  outro certificado é recusado.
- Fora de casa, só pela VPN (nada de porta aberta para a internet).

## Instalar e rodar (no seu PC)

Precisa do **Node.js 20+** (https://nodejs.org). Na pasta do repositório:

```bash
cd app
```

```bash
npm install
```

(Baixa o Electron, ~100 MB, só na primeira vez.)

```bash
npm start
```

Na primeira vez, o app cria o arquivo de configuração e abre `https://charles.home.arpa`. Para usar
a demo do seu PC, rode `CHARLES_URL=http://127.0.0.1:8700 npm start` (no Windows/PowerShell:
`$env:CHARLES_URL="http://127.0.0.1:8700"; npm start`).

## Configuração

O arquivo `charles-app.json` fica na pasta de dados do app:

| Sistema | Pasta |
|---|---|
| Windows | `%APPDATA%\charles-app\` |
| Linux | `~/.config/charles-app/` |
| macOS | `~/Library/Application Support/charles-app/` |

```json
{
  "url": "https://charles.home.arpa",
  "raiz_sha256": "",
  "satelites": [
    { "monitor": 2, "painel": "decisoes" },
    { "monitor": 3, "visao": "infra" }
  ],
  "iniciar_com_o_sistema": true
}
```

- `satelites`: `painel` é um de `decisoes`, `chat`, `agentes`, `atividade`, `cluster`, `globo`;
  `visao` abre o hub numa visão (`bancada`, `terminal`, `editor`, `tarefas`, `projetos`, `infra`).
  Monitores contados da esquerda para a direita, com o principal como 1.
- `raiz_sha256`: só se você **não** instalou a autoridade do Caddy no sistema. Para obter (com o
  `backend-root.crt` que você copiou no DEPLOY.md):

  ```bash
  openssl x509 -noout -fingerprint -sha256 -in backend-root.crt
  ```

  Cole o valor (`AB:CD:...`) em `raiz_sha256`.
- `iniciar_com_o_sistema`: abre o Charles ao entrar no Windows/macOS. No Linux, veja abaixo.
- `edicao` (Charles 3.0): `auto` (padrão), `1tela` ou `3telas`. Veja a seção abaixo. Sem esse
  campo (config da V2), o app se comporta como `auto`.
- `telas`: opcional, para escolher à mão quais monitores são esquerda, centro e direita:
  `{ "esquerda": 1, "centro": 2, "direita": 3 }` — índices contados **da esquerda para a direita
  pela posição na tela** (não pelo "monitor principal"). Inválido ou com monitor que não existe:
  o app ignora e usa o automático.

## Edições 1 tela e 3 telas (Charles 3.0)

**Por quê:** cada sistema (Missão, Cabine, Oficina) tem dois desenhos — um contínuo para um
monitor (ultrawide primeiro) e outro com uma tela inteira por monitor. Quem sabe quantos monitores
existem é o app, então é ele que escolhe e abre as janelas.

- **`auto`**: 3 monitores ou mais → `3telas`; menos → `1tela`.
- **`3telas`**: esquerda e direita abrem `tela.html?s=<sistema>&t=<tela>`; o centro é o hub (`/`).
  Monitores ordenados pela posição (`bounds.x`, depois `y` para monitores empilhados). Com 4 ou
  mais, usa os 3 em volta do principal. Com menos de 3, não dá: fica em `1tela`.
- **`1tela`**: o hub no monitor principal e, se configurados, os `satelites` da V2 nos outros.
- **Monitor ligou/desligou**: com `auto` (ou `3telas` sem monitores suficientes), o app
  **pergunta** antes de trocar ("Trocar para 3 telas?"). Ele nunca troca sozinho, porque você pode
  ter um texto não enviado aberto. Agentes, fila, chat e preferências ficam no servidor: trocar só
  recarrega as janelas. "Agora não" vale até os monitores mudarem de novo.
- **Trocar de sistema** (modo) recarrega as telas no sistema novo — quem faz isso é a própria
  página, seguindo o modo do servidor.
- **Preload mínimo** (`app/preload.js`): a página só fica sabendo **quantos monitores** existem e
  a **edição** que o app escolheu (`window.charlesApp.telas()`), e só se for uma página do próprio
  Charles. Sem Node na página, contexto isolado e sandbox continuam valendo.

### Como testar com 3 monitores (passo a passo)

1. Com os 3 monitores ligados, `edicao: "auto"`, rode `npm start` em `app/`.
2. Confira: monitor da esquerda mostra a tela "esquerda" do sistema atual; o do meio, o hub com a
   barra global; o da direita, a tela "direita". PARAR, chat, "N esperando você" e o selo aparecem
   nos três.
3. Troque o modo pelo seletor da barra (ex.: Cabine → Oficina): as três janelas mudam de sistema.
4. Desligue (ou desconecte) um monitor: o app pergunta se quer trocar para 1 tela. Responda
   "Agora não" e confira que não pergunta de novo a cada segundo; religue e confira que volta a
   perguntar só se a sugestão mudar.
5. Teste `telas` com uma ordem diferente e `edicao: "1tela"` (não deve perguntar nada).
6. Anote o que falhar no `docs/V3-PROGRESSO.md` (seção NÃO VALIDADO).

## Linux: abrir ao entrar (e uma sessão só do Charles)

Abrir ao entrar na sua sessão normal (cria um atalho de inicialização):

```bash
mkdir -p ~/.config/autostart && printf '[Desktop Entry]\nType=Application\nName=Charles\nExec=sh -c "cd %s/app && npm start"\n' "$PWD/.." > ~/.config/autostart/charles.desktop
```

(Rode dentro da pasta `app/`. Para desfazer: apague `~/.config/autostart/charles.desktop`.)

Uma **sessão dedicada** (etapa 5: entrar direto no Charles pela tela de login, sem área de
trabalho) fica para depois, de propósito: exige mexer no gerenciador de login e só vale a pena
depois de o app estar validado no seu dia a dia. **No Windows, não troque o shell do sistema** pelo
app: um erro ali pode deixar o PC sem área de trabalho.

## O que foi testado

As regras do app (qual janela vai para qual monitor, edições 1/3 telas com 1, 2, 3 e 4 monitores,
monitores empilhados, monitor desligado no meio, override da config, configuração inválida,
navegação só dentro do Charles, conferência do certificado pela raiz) têm testes automáticos (`make test`, que roda
`node --test app/test/*.test.js`). A janela do Electron em si **precisa ser validada no seu PC**:
o ambiente onde o app foi escrito não tem tela nem permite baixar o Electron.
