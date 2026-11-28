// Regras puras dos componentes da Oficina (etapa 4f).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { consultaDaAuditoria, fraseVerificacao } from "../../web/js/componentes/auditoria/regras.js";
import { avisoDoStatus, enderecoEditor, pastasDosAgentes } from "../../web/js/componentes/oficina/embutidos.js";

import {
  CAMINHOS_MAX,
  SNIPPETS_MAX,
  comSnippet,
  consultaDoLog,
  filtrarSnippets,
  juntarLog,
  listaDeCaminhos,
  mb,
  pedidoDeInicio,
  rotuloStatus,
  semSnippet,
} from "../../web/js/componentes/oficina/regras.js";

test("snippets: novo no topo, título repetido substitui, limites, apagar e filtrar", () => {
  const um = comSnippet([], { titulo: " logs ", texto: "journalctl -n 50  \n" });
  assert.deepEqual(um, { lista: [{ titulo: "logs", texto: "journalctl -n 50" }], erros: [] });
  const dois = comSnippet(um.lista, { titulo: "disco", texto: "df -h" }).lista;
  assert.deepEqual(dois.map((s) => s.titulo), ["disco", "logs"]);
  const trocado = comSnippet(dois, { titulo: "logs", texto: "journalctl -f" }).lista;
  assert.deepEqual(trocado.map((s) => s.texto), ["journalctl -f", "df -h"]);
  assert.equal(comSnippet([], { titulo: "", texto: "x" }).erros.length, 1);
  assert.equal(comSnippet([], { titulo: "a\nb", texto: "x" }).erros.length, 1);
  assert.equal(comSnippet([], { titulo: "x", texto: "y".repeat(1001) }).erros.length, 1);
  const cheia = Array.from({ length: SNIPPETS_MAX }, (_, i) => ({ titulo: `s${i}`, texto: "x" }));
  const r = comSnippet(cheia, { titulo: "novo", texto: "x" });
  assert.equal(r.erros.length, 1);
  assert.equal(r.lista, cheia); // com erro, não muda nada
  assert.equal(comSnippet(cheia, { titulo: "s0", texto: "y" }).erros.length, 0); // substituir cabe
  assert.deepEqual(semSnippet(dois, "logs").map((s) => s.titulo), ["disco"]);
  assert.deepEqual(filtrarSnippets(dois, "DF").map((s) => s.titulo), ["disco"]);
  assert.equal(filtrarSnippets(dois, "  ").length, 2);
});

test("lista de caminhos: vírgula ou linha, sem barra final, sem repetir, com teto", () => {
  assert.deepEqual(listaDeCaminhos("docs/, core/a.py\n  docs/"), ["docs", "core/a.py"]);
  assert.deepEqual(listaDeCaminhos(""), []);
  assert.deepEqual(listaDeCaminhos(undefined), []);
  const muitos = Array.from({ length: 30 }, (_, i) => `p${i}`).join(",");
  assert.equal(listaDeCaminhos(muitos).length, CAMINHOS_MAX);
});

test("pedido de início: confere nome, repositório e tarefa", () => {
  const ok = pedidoDeInicio({ nome: " doc-fix ", repositorio: "/r/a", tarefa: " arrumar ", escopo: "docs/", travados: "", ensaio: 1 });
  assert.deepEqual(ok.erros, []);
  assert.deepEqual(ok.pedido, { nome: "doc-fix", repositorio: "/r/a", tarefa: "arrumar", escopo: ["docs"], travados: [], ensaio: true });
  assert.equal("modelo" in ok.pedido, false); // vazio = padrão do servidor

  const ruim = pedidoDeInicio({ nome: "../x", repositorio: "", tarefa: "  " });
  assert.equal(ruim.erros.length, 3);
  assert.equal(pedidoDeInicio({ nome: "A", repositorio: "r", tarefa: "t" }).erros.length, 1); // maiúscula
  assert.equal(pedidoDeInicio({ nome: "a", repositorio: "r", tarefa: "t", modelo: "sonnet" }).pedido.modelo, "sonnet");
});

test("rótulo do status do git", () => {
  assert.equal(rotuloStatus("?", "?"), "novo (não rastreado)");
  assert.equal(rotuloStatus("M", " "), "preparado: alterado");
  assert.equal(rotuloStatus(" ", "D"), "mudou: apagado");
  assert.equal(rotuloStatus("A", "M"), "preparado: novo · mudou: alterado");
  assert.equal(rotuloStatus(" ", " "), "sem mudança");
});

test("consulta do log: só o que foi preenchido, vários tipos, depois_de", () => {
  assert.equal(consultaDoLog(), "limite=200");
  const q = new URLSearchParams(consultaDoLog({ agente: "a", tipos: ["acao", "negada"], texto: "  rm  ", depois: 42 }));
  assert.equal(q.get("agente"), "a");
  assert.deepEqual(q.getAll("tipo"), ["acao", "negada"]);
  assert.equal(q.get("texto"), "rm");
  assert.equal(q.get("depois_de"), "42");
  assert.equal(new URLSearchParams(consultaDoLog({ texto: "   " })).has("texto"), false);
});

test("juntar log: novas por cima, sem repetir id, com teto", () => {
  const atuais = [{ id: 3 }, { id: 2 }, { id: 1 }];
  assert.deepEqual(juntarLog(atuais, [{ id: 5 }, { id: 4 }, { id: 3 }]).map((l) => l.id), [5, 4, 3, 2, 1]);
  assert.deepEqual(juntarLog(atuais, [{ id: 4 }], 2).map((l) => l.id), [4, 3]);
});

test("megabytes legíveis", () => {
  assert.equal(mb(512), "512 MB");
  assert.equal(mb(2048), "2.0 GB");
});

test("NUC-05/09: consulta da auditoria e frase da caixa-preta", () => {
  const q = new URLSearchParams(consultaDaAuditoria({ evento: "login", texto: "  ip novo ", desde: "2026-11-01", ate: "", antes_de: 40 }));
  assert.equal(q.get("evento"), "login");
  assert.equal(q.get("texto"), "ip novo");
  assert.ok(q.get("desde").endsWith("Z") && !q.has("ate"));
  assert.equal(q.get("antes_de"), "40");
  assert.equal(q.get("limite"), "100");
  assert.equal(new URLSearchParams(consultaDaAuditoria({ texto: "x".repeat(300) })).get("texto").length, 100);
  assert.equal(fraseVerificacao({ ok: true, conferidos: 12 }), "Cadeia íntegra: 12 registro(s) conferido(s).");
  assert.match(fraseVerificacao({ ok: false, quebra_em: 7, motivo: null }), /QUEBRADA no registro #7/);
});

test("tarefas/projetos/infra: a cópia da marcação na tela.html é igual à do index.html", () => {
  const ler = (f) => readFileSync(new URL(`../../web/${f}`, import.meta.url), "utf8");
  const blocos = (html) => {
    const pega = (ini, fim) => {
      const i = html.indexOf(ini);
      assert.ok(i >= 0, ini);
      return html.slice(i, html.indexOf(fim, i) + fim.length).replace(/\s+/g, " ");
    };
    return [
      pega('<section class="panel panel--tasks"', "</section>"),
      pega('<section class="panel panel--ws"', '<section id="ws-detail" class="ws__detail" aria-live="polite"></section>'),
      pega('<dialog id="task-dialog"', "</dialog>"),
      // Infra (sondas e alertas da V3) e os diálogos de histórico.
      pega('<section class="panel panel--nodes"', '<p class="credit">'),
      pega('<dialog id="node-dialog"', "</dialog>"),
      pega('<dialog id="net-dialog"', "</dialog>"),
    ];
  };
  assert.deepEqual(blocos(ler("tela.html")), blocos(ler("index.html")));
});

test("OFI-01/02: editor e terminal embutidos — endereço, pastas e avisos", () => {
  assert.equal(enderecoEditor(""), "/editor/");
  assert.equal(enderecoEditor("/wt/a b"), "/editor/?folder=%2Fwt%2Fa%20b");
  const ags = [
    { nome: "a", estado: "trabalhando", worktree: "/wt/a" },
    { nome: "b", estado: "encerrado", worktree: "/wt/b" },
    { nome: "c", estado: "ocioso", worktree: "/wt/a" },
    { nome: "d", estado: "ocioso", worktree: null },
  ];
  assert.deepEqual(pastasDosAgentes(ags), ["/wt/a"]);
  assert.equal(avisoDoStatus("editor", 200), null);
  assert.equal(avisoDoStatus("terminal", 200), null);
  assert.match(avisoDoStatus("terminal", 403).titulo, /Bloqueado/);
  assert.match(avisoDoStatus("terminal", 404).texto, /Caddy/);
  assert.match(avisoDoStatus("terminal", 502).texto, /charles-ttyd/);
  assert.match(avisoDoStatus("editor", 502).texto, /CHARLES_EDITOR_UPSTREAM/);
  assert.match(avisoDoStatus("editor", 200, { demo: true }).texto, /demo/); // demo nunca abre iframe
});
