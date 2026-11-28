STATUS: V3-EM-ANDAMENTO

# Charles 3.0 — ledger de progresso

Spec: `~/charles-v3-prompt-mestre.md`. Branch: `danieli/charles-v3`.

## 1. Etapa atual e próximo passo exato

- **Etapa 0 concluída** (regra de risco sem IA, NUC-06).
- **Próximo passo exato:** Etapa 1 — Fundação V3. Começar por (1) versão 3.0.0
  (`grep -rn "2\.0\.0"`), (2) `web/css/tokens.css` + teste de contraste em Node,
  (3) backend de controle (`domain/controle.py`, migração **009**, rotas parar/retomar/pânico, hook de
  pausa), (4) shell (`barra.js`, `paleta.js`…), (5) `tela.html`, (6) flag `?ui=v3`.

## 2. Funções

| ID | Nível | Estado | Commit |
|---|---|---|---|
| NUC-06 | ★ | feito (testes automáticos; `make smoke` não rodado) | Etapa 0 |
| demais | — | pendente | — |

## 3. Decisões tomadas

- 2026-11-27 — A migração do risco `leitura` ficou como **`008_risco_leitura.sql`** (recria `decisoes`
  porque o SQLite não altera `CHECK`). Por isso a migração de controle da etapa 1 será a **009** e a de
  missões a **010** (a spec as chamava 008/009). Dados antigos preservados (copiados).
- `Risco.peso` agora: leitura 0, normal 1, alto 2, irreversível 3.
- Leitura exagera na cautela: qualquer menção a `.env`, `.ssh`, `token`, `secret`, `/etc/`… tira o
  comando de "leitura". Aspas, curinga e `git diff --output` também (falha fechada).
- `Acao.NEGAR` ficou no enum, reservado às regras ensinadas (etapa 2); nenhum modo o usa.

## 4. Linha de base

- `make check`: 481 testes Python passando, 14 pulados (~28 s); `node --test` 7 passando.
- RSS do Core e bytes do hub: **não medidos ainda** (medir no início da etapa 1).

## 5. NÃO VALIDADO

- `make smoke` (Chromium) não foi rodado após a Etapa 0; textos do modo mudaram em `main.js`.
- Comportamento real do `PermissionRequest` do Claude Code para leitura.

## 6. Sugestões

(nenhuma ainda)

## 7. Bloqueios

- Sessão não interativa: comandos com `python3 - <<EOF`, `pytest` direto e redirecionamentos pedem
  aprovação; usar `make` e as ferramentas de edição.
