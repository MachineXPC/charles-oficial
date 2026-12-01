// CAB-21: atalhos da fila (regra pura). Cada decisão ainda abre o PIN: aqui só se escolhe O QUE abrir.
import { test } from "node:test";
import assert from "node:assert/strict";

import { ehCampo, teclaDaFila } from "../../web/js/decisoes-teclas.js";

const perm = { tipo: "permissao", opcoes: [] };
const perg = { tipo: "pergunta", opcoes: ["Caddy", "nginx"] };
const k = (key, extra = {}) => ({ key, ...extra });

test("J/K navegam sem sair da lista", () => {
  assert.deepEqual(teclaDaFila(k("j"), perm, 0, 3), { mover: 1 });
  assert.deepEqual(teclaDaFila(k("J"), perm, 2, 3), { mover: 2 });
  assert.deepEqual(teclaDaFila(k("k"), perm, 0, 3), { mover: 0 });
  assert.equal(teclaDaFila(k("j"), null, 0, 0), null);
});

test("A/N/R/E conforme o tipo da decisão", () => {
  assert.deepEqual(teclaDaFila(k("a"), perm, 0, 1), { escolha: "aprovar" });
  assert.equal(teclaDaFila(k("a"), perg, 0, 1), null); // pergunta não se "aprova"
  assert.deepEqual(teclaDaFila(k("n"), perm, 0, 1), { escolha: "negar" });
  assert.deepEqual(teclaDaFila(k("n"), perg, 0, 1), { escolha: "negar" });
  assert.deepEqual(teclaDaFila(k("r"), perg, 0, 1), { escolha: "responder", resposta: "Caddy" });
  assert.deepEqual(teclaDaFila(k("e"), perg, 0, 1), { escolha: "responder", resposta: "" });
  assert.equal(teclaDaFila(k("r"), perm, 0, 1), null);
  assert.equal(teclaDaFila(k("e"), perm, 0, 1), null); // o Claude Code não deixa editar o comando
});

test("com modificador ou tecla especial não é atalho", () => {
  for (const ev of [k("a", { ctrlKey: true }), k("a", { altKey: true }), k("a", { metaKey: true }), k("Enter"), k("x"), {}]) {
    assert.equal(teclaDaFila(ev, perm, 0, 1), null);
  }
});

test("campo de texto e janela aberta não recebem atalho", () => {
  assert.ok(ehCampo({ tagName: "INPUT" }));
  assert.ok(ehCampo({ tagName: "TEXTAREA" }));
  assert.ok(ehCampo({ tagName: "DIV", isContentEditable: true }));
  assert.ok(ehCampo({ tagName: "BUTTON", closest: (s) => (s === "dialog" ? {} : null) }));
  assert.ok(!ehCampo({ tagName: "ARTICLE", closest: () => null }));
  assert.ok(!ehCampo(null));
});
