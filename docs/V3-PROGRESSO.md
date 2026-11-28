STATUS: V3-EM-ANDAMENTO

# Charles 3.0 — ledger de progresso

Spec: `~/charles-v3-prompt-mestre.md`. Branch: `danieli/charles-v3`.

## 1. Etapa atual e próximo passo exato

- **Etapa 0 concluída** (regra de risco sem IA, NUC-06).
- **Etapa 1 em andamento.** Feito: 1a (versão 3.0.0 + PARAR no backend), 1b (preferências no
  servidor), 1c (`web/css/tokens.css` + teste de contraste em Node).
- **Próximo passo exato:** 1d — shell V3 no front (`web/js/shell/`: `acoes.js`, `paleta.js`,
  `barra.js`, `preferencias.js`, `edicao.js`, `layout.js`, `roteador.js`, `selecao.js`,
  `atalhos.js`), `web/css/shell.css`, flag `?ui=v3` no hub, `tela.html` e barra global no
  `painel.html`; depois os manifestos-esqueleto dos 3 sistemas × 2 edições e o smoke da etapa 1.

## 2. Funções

| ID | Nível | Estado | Commit |
|---|---|---|---|
| NUC-06 | ★ | feito (testes automáticos; `make smoke` não rodado) | Etapa 0 |
| NUC-01 | ★ | backend feito (rotas, hook `--pausa`, testes); falta a barra | Etapa 1a |
| NUC-02 | ★ | backend feito (pânico trava sessões, Telegram, PIN para sair); falta a barra | Etapa 1a |
| NUC-07 | ★ | matriz de PIN do modo feita no backend (só ir para o autônomo pede PIN) | Etapa 1a |
| NUC-30 | ★ | backend de preferências feito (lista fechada, SSE) | Etapa 1b |
| R5/tokens | ★ | `tokens.css` + teste de contraste 4,5:1 nos dois temas | Etapa 1c |
| demais | — | pendente | — |

## 3. Decisões tomadas

- 2026-11-27 — A migração do risco `leitura` ficou como **`008_risco_leitura.sql`** (recria `decisoes`
  porque o SQLite não altera `CHECK`). Por isso a migração de controle da etapa 1 é a **009** e a de
  missões será a **010** (a spec as chamava 008/009). Dados antigos preservados (copiados).
- `Risco.peso` agora: leitura 0, normal 1, alto 2, irreversível 3.
- Leitura exagera na cautela: qualquer menção a `.env`, `.ssh`, `token`, `secret`, `/etc/`… tira o
  comando de "leitura". Aspas, curinga e `git diff --output` também (falha fechada).
- `Acao.NEGAR` ficou no enum, reservado às regras ensinadas (etapa 2); nenhum modo o usa.
- 1a — Sem runtime real configurado, o padrão é `SemRuntime` (PARAR vale só pela pausa cooperativa
  do hook); a demo usa `RuntimeFalso`.
- 1c — Teste de contraste lê o próprio `tokens.css` (mudar uma cor sem conferir quebra o teste).
  Testes do front V3 ficam em `tests/web/*.test.mjs` e rodam em `make test`.

## 4. Linha de base

- Antes da V3: 481 testes Python passando, 14 pulados (~28 s); `node --test` 7 passando.
- Após 1c: 502 testes Python passando, 14 pulados (~29 s); `node --test` 12 passando.
- RSS do Core e bytes do hub: **não medidos ainda**.

## 5. NÃO VALIDADO

- `make smoke` (Chromium) não foi rodado após a Etapa 0; textos do modo mudaram em `main.js`.
- Comportamento real do `PermissionRequest` do Claude Code para leitura.
- Hook `--pausa` com o Claude Code real (latência por chamada não medida).

## 6. Sugestões

(nenhuma ainda)

## 7. Bloqueios

- Sessão não interativa: comandos com `python3 - <<EOF`, `pytest` direto e redirecionamentos pedem
  aprovação; usar `make` e as ferramentas de edição.
