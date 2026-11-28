"use strict";
// Etapa 7: atribuição de monitores às telas da edição 3 telas (regras puras, sem Electron).
const test = require("node:test");
const assert = require("node:assert/strict");
const { atribuirTelas, decidirTroca, emOrdem, janelasTresTelas, lerEdicao, resumoParaPagina } = require("../lib/telas");

const tela = (id, x, primary = false, y = 0) => ({ id, primary, bounds: { x, y, width: 1920, height: 1080 } });
const ids = (a) => [a.esquerda?.id, a.centro?.id, a.direita?.id];

test("1 e 2 monitores: 1 tela no principal (auto e 3telas sem monitores suficientes)", () => {
  for (const edicao of ["auto", "3telas", "1tela", null]) {
    assert.deepEqual(atribuirTelas([tela(1, 0, true)], { edicao }), { edicao: "1tela", principal: tela(1, 0, true) });
    const dois = atribuirTelas([tela(1, 0), tela(2, 1920, true)], { edicao });
    assert.equal(dois.edicao, "1tela");
    assert.equal(dois.principal.id, 2);
  }
  assert.deepEqual(atribuirTelas([]), { edicao: "1tela", principal: null });
});

test("3 monitores: esquerda→direita pela geometria, em qualquer ordem que o sistema devolva", () => {
  const telas = [tela(7, 3840), tela(5, -1920), tela(6, 0, true)];
  const a = atribuirTelas(telas, { edicao: "auto" });
  assert.equal(a.edicao, "3telas");
  assert.deepEqual(ids(a), [5, 6, 7]);
  // Config antiga (sem "edicao"): 3 monitores também viram 3 telas.
  assert.deepEqual(ids(atribuirTelas(telas, { edicao: null })), [5, 6, 7]);
  // Fixa em 1 tela: tudo no principal.
  assert.equal(atribuirTelas(telas, { edicao: "1tela" }).edicao, "1tela");
});

test("4 monitores: os 3 em volta do principal; principal na ponta fica com os 3 da ponta", () => {
  const quatro = (p) => [tela(1, 0, p === 1), tela(2, 1920, p === 2), tela(3, 3840, p === 3), tela(4, 5760, p === 4)];
  assert.deepEqual(ids(atribuirTelas(quatro(2))), [1, 2, 3]);
  assert.deepEqual(ids(atribuirTelas(quatro(3))), [2, 3, 4]);
  assert.deepEqual(ids(atribuirTelas(quatro(1))), [1, 2, 3]);
  assert.deepEqual(ids(atribuirTelas(quatro(4))), [2, 3, 4]);
});

test("monitores empilhados: ordem estável (esquerda→direita, depois cima→baixo)", () => {
  const telas = [tela(1, 0, true, 0), tela(2, 0, false, 1080), tela(3, 1920)];
  assert.deepEqual(emOrdem(telas).map((t) => t.id), [1, 2, 3]);
  assert.deepEqual(ids(atribuirTelas(telas)), [1, 2, 3]);
});

test("monitor desligado no meio: sobram 2, volta para 1 tela e o app pergunta", () => {
  const antes = atribuirTelas([tela(1, 0), tela(2, 1920, true), tela(3, 3840)]);
  const depois = atribuirTelas([tela(1, 0), tela(3, 3840, true)]);
  assert.equal(antes.edicao, "3telas");
  assert.equal(depois.edicao, "1tela");
  assert.equal(decidirTroca(antes.edicao, depois.edicao, "auto"), "perguntar");
  assert.equal(decidirTroca(antes.edicao, depois.edicao, "3telas"), "perguntar"); // fixa, mas impossível
  assert.equal(decidirTroca("1tela", "3telas", "1tela"), "manter"); // fixa em 1 tela: nunca troca
  assert.equal(decidirTroca("1tela", "1tela", "auto"), "manter");
});

test("override do usuário: índices da esquerda para a direita; inválido cai no automático", () => {
  const telas = [tela(1, 0, true), tela(2, 1920), tela(3, 3840), tela(4, 5760)];
  const { telas: o } = lerEdicao({ edicao: "3telas", telas: { esquerda: 4, centro: 1, direita: 2 } });
  assert.deepEqual(ids(atribuirTelas(telas, { edicao: "3telas", telas: o })), [4, 1, 2]);
  // Índice de um monitor que não existe: ignora o override.
  const fora = lerEdicao({ telas: { esquerda: 1, centro: 2, direita: 7 } }).telas;
  assert.deepEqual(ids(atribuirTelas(telas, { edicao: "3telas", telas: fora })), [1, 2, 3]);
  // Repetido ou faltando: nem lê.
  assert.equal(lerEdicao({ telas: { esquerda: 1, centro: 1, direita: 2 } }).telas, null);
  assert.equal(lerEdicao({ telas: { esquerda: 1, centro: 2 } }).telas, null);
  assert.deepEqual(lerEdicao({ edicao: "4telas" }), { edicao: null, telas: null });
  assert.deepEqual(lerEdicao(null), { edicao: null, telas: null });
});

test("janelas da edição 3 telas: hub no centro, tela.html nos lados, sistema conferido", () => {
  const a = atribuirTelas([tela(1, 0), tela(2, 1920, true), tela(3, 3840)]);
  const js = janelasTresTelas(a, "https://c.home.arpa", "missao");
  assert.deepEqual(js.map((j) => [j.nome, j.tela.id, j.url]), [
    ["esquerda", 1, "https://c.home.arpa/tela.html?s=missao&t=esquerda"],
    ["centro", 2, "https://c.home.arpa/"],
    ["direita", 3, "https://c.home.arpa/tela.html?s=missao&t=direita"],
  ]);
  assert.match(janelasTresTelas(a, "https://c", "../x")[0].url, /s=cabine&/);
});

test("a página só fica sabendo quantos monitores e a edição", () => {
  const telas = [tela(1, 0, true), tela(2, 1920), tela(3, 3840)];
  assert.deepEqual(resumoParaPagina(telas, atribuirTelas(telas)), { quantidade: 3, edicao: "3telas" });
});
