# Bancada — mockup do novo layout do Charles

Prévia **somente visual** (nada aqui é ligado ao Core). Serve de referência para a implementação.

**Estado da implementação** (a bancada é a tela principal da V2, em `web/`; guia dos agentes em [docs/AGENTES.md](../../AGENTES.md)):

| Etapa | O quê | Estado |
|---|---|---|
| 1 | Painéis independentes; agentes, plano, atividade e fila "Esperando você" **somente leitura**; cluster 3D e globo | ✅ feito |
| 2 | Chat e Aprovar/Negar com PIN (nunca no modo vitrine); trocar o modo pelo painel | ✅ feito |
| 3 | App em tela cheia (Electron) com hub e satélites por monitor | ✅ feito (validar no PC) |
| 4 | Editor (code-server) e terminais | ✅ feito (instalar na máquina dos agentes) |
| 5 | Sessão dedicada no Linux / imagem própria | algum dia |

Ainda não implementado da tela abaixo: árvore de arquivos, editor com cursores dos agentes e
"Assumir controle"/"Travar arquivo" (etapa 4). O terminal do Claude, o chat e os botões de decisão
já existem.

- `bancada.html` — mockup autossuficiente (HTML + CSS + JS inline, sem dependências). Abra no navegador em 1920×1080.
- `bancada.png` — captura em 3840×2160 do mesmo arquivo.

Todos os dados são de exemplo (agentes, arquivos, métricas).

## O que o mockup define

- **Visual:** grafite quente com fundo pontilhado; verde `#7be05a` como cor principal; âmbar só para
  atenção/espera; vermelho para risco/queda. Sem ciano, cantoneiras ou estética de filme.
- **3D mantido:** cluster isométrico (SVG, borda iluminada pelo status, brilho de calor): hoje, a torre
  da máquina principal (Dell T110 II) com as placas do Pi Display e da sentinela empilhadas em cima
  (o mockup original tinha 3 placas de Raspberry Pi; o desenho foi atualizado) e globo ortográfico de conexões (use `web/assets/world-110m.json`).
- **Layout:** barra de ícones; árvore de arquivos com o agente que mexe em cada um; editor central com
  cursores ao vivo dos agentes, Aceitar/Rejeitar por trecho e "Assumir controle"/"Travar arquivo";
  terminais lado a lado; fila "Esperando você" (aprovar/negar/pergunta); lista de agentes com plano e
  worktree; chat com `@agente` e `/comandos`; barra de status.
- **Seletor de modo:** Autônomo / Co-piloto / Manual.

## Requisitos que o desenho ainda não mostra

- Vários monitores: o central é o **hub** (bancada completa); os outros são **satélites** com painéis
  soltos. Cada painel é uma rota/janela independente com estado compartilhado pelo servidor.
- Será um **app em tela cheia** (recomendação: Electron), não uma aba de navegador.
- Arquitetura cliente-servidor: o Core, os agentes, o editor (code-server) e os terminais rodam no
  servidor; o PC só acessa. O Pi Backend (1 GB) e o Pi Display (3B) não comportam agentes nem editor.
- Aprovar/Negar fica atrás de PIN/2FA e nunca aparece no modo vitrine.

Fonte de verdade das decisões: memória do repositório (nota `project-workbench-redesign`).
