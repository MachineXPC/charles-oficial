// Regras puras dos componentes da Cabine (etapa 3f).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  agenteDaCabine,
  classeLinha,
  decisaoDoCartao,
  progressoPlano,
  resumoDiff,
  situacaoVerificacao,
} from "../../web/js/componentes/revisao/regras.js";

test("classe de cada linha do diff", () => {
  assert.equal(classeLinha("+novo"), "diff__add");
  assert.equal(classeLinha("-velho"), "diff__del");
  assert.equal(classeLinha(" igual"), "diff__ctx");
  assert.equal(classeLinha("\\ No newline at end of file"), "diff__meta");
  assert.equal(classeLinha(""), "diff__ctx");
});

test("agente da Cabine: selecionado com worktree, senão quem espera, senão o primeiro", () => {
  const agentes = [
    { nome: "a", worktree: "/w/a", estado: "trabalhando" },
    { nome: "b", worktree: "/w/b", estado: "aguardando" },
    { nome: "c", worktree: null, estado: "aguardando" },
    { nome: "../x", worktree: "/w/x", estado: "aguardando" },
  ];
  assert.equal(agenteDaCabine("a", agentes), "a");
  assert.equal(agenteDaCabine("c", agentes), "b"); // sem worktree: não dá para revisar
  assert.equal(agenteDaCabine(null, agentes), "b");
  assert.equal(agenteDaCabine(null, [agentes[0]]), "a");
  assert.equal(agenteDaCabine(null, []), null);
  assert.equal(agenteDaCabine(null, undefined), null);
});

test("resumo do diff", () => {
  const d = { arquivos: [{ trechos: [{ adicionadas: 2, removidas: 1 }, { adicionadas: 1, removidas: 0 }] }, { trechos: [] }] };
  assert.equal(resumoDiff(d), "2 arquivos · 2 trechos · +3 −1");
  assert.equal(resumoDiff({ arquivos: [{ trechos: [{ adicionadas: 1, removidas: 1 }] }] }), "1 arquivo · 1 trecho · +1 −1");
  assert.equal(resumoDiff(null), "0 arquivos · 0 trechos · +0 −0");
});

test("situação de uma verificação", () => {
  assert.deepEqual(situacaoVerificacao(null), { tom: "n", texto: "não rodou" });
  assert.equal(situacaoVerificacao({ ok: true, segundos: 1.234, codigo: 0 }).texto, "passou em 1.2 s");
  assert.equal(situacaoVerificacao({ ok: false, segundos: 1, codigo: 2 }).tom, "r");
  assert.equal(situacaoVerificacao({ ok: false, tempo_esgotado: true, segundos: 300, codigo: null }).tom, "a");
});

test("progresso do plano e decisão do cartão", () => {
  const p = progressoPlano([{ estado: "feito" }, { estado: "fazendo" }, { estado: "pendente" }]);
  assert.deepEqual(p, { feitos: 1, total: 3, atual: 1 });
  assert.deepEqual(progressoPlano(undefined), { feitos: 0, total: 0, atual: -1 });
  const pend = [
    { id: 3, agente: "b", criada_em: "2026-11-28T10:00:00Z" },
    { id: 1, agente: "a", criada_em: "2026-11-28T11:00:00Z" },
    { id: 2, agente: "a", criada_em: "2026-11-28T09:00:00Z" },
  ];
  assert.equal(decisaoDoCartao(pend, "a").id, 2);
  assert.equal(decisaoDoCartao(pend, "z").id, 2); // ninguém desse agente: a mais antiga de todas
  assert.equal(decisaoDoCartao([], "a"), null);
});
