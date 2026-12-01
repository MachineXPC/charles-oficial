// Regras puras dos componentes de conhecimento (etapa 8d+): plano, busca, notas, regras, precedentes.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  PASSOS_MAX,
  agenteDoPlano,
  NOME_CHECKLIST,
  comChecklist,
  consultaDaBusca,
  itensDoTexto,
  progressoChecklist,
  frasePrecedente,
  gruposDeNotas,
  passosDoTexto,
  pedidoDeNota,
  pedidoDeRegra,
  rotaDaBusca,
  tagsDoTexto,
  textoDosPassos,
} from "../../web/js/componentes/conhecimento/regras.js";

test("agente do plano: selecionado, senão quem espera, senão o primeiro; nunca encerrado", () => {
  const ag = [
    { nome: "a", estado: "trabalhando" },
    { nome: "b", estado: "aguardando" },
    { nome: "c", estado: "encerrado" },
  ];
  assert.equal(agenteDoPlano("a", ag), "a");
  assert.equal(agenteDoPlano(null, ag), "b");
  assert.equal(agenteDoPlano("c", ag), "b");
  assert.equal(agenteDoPlano("x", [{ nome: "a", estado: "ocioso" }]), "a");
  assert.equal(agenteDoPlano(null, []), null);
  assert.equal(agenteDoPlano(null, undefined), null);
  assert.equal(agenteDoPlano(null, [{ nome: "../x", estado: "ocioso" }]), null);
});

test("passos do texto: um por linha, sem marcador, sem vazias, com teto e aviso", () => {
  assert.deepEqual(passosDoTexto("- ler\n\n2. testar\n* [ ] revisar\n  [x] fim  ").passos, ["ler", "testar", "revisar", "fim"]);
  assert.deepEqual(passosDoTexto("1.5 GB livres\n-v no comando").passos, ["1.5 GB livres", "-v no comando"]);
  assert.deepEqual(passosDoTexto("").erros.length, 1);
  assert.deepEqual(passosDoTexto("  \n ").passos, []);
  const muitos = passosDoTexto(Array.from({ length: 35 }, (_, i) => `p${i}`).join("\n"));
  assert.equal(muitos.passos.length, PASSOS_MAX);
  assert.equal(muitos.erros.length, 1);
  assert.equal(passosDoTexto("x".repeat(201)).erros.length, 1);
  assert.equal(textoDosPassos([{ texto: "a" }, { texto: "b" }]), "a\nb");
  assert.equal(textoDosPassos(undefined), "");
});

test("consulta da busca: termo obrigatório, fonte e agente só se válidos", () => {
  assert.equal(consultaDaBusca({ q: "  " }), null);
  assert.equal(consultaDaBusca({}), null);
  const q = new URLSearchParams(consultaDaBusca({ q: " deploy ", fonte: "nota", agente: "doc-fix" }));
  assert.equal(q.get("q"), "deploy");
  assert.equal(q.get("fonte"), "nota");
  assert.equal(q.get("agente"), "doc-fix");
  assert.equal(q.get("limite"), "30");
  const ruim = new URLSearchParams(consultaDaBusca({ q: "x", fonte: "tokens", agente: "../a" }));
  assert.equal(ruim.has("fonte"), false);
  assert.equal(ruim.has("agente"), false);
  assert.equal(new URLSearchParams(consultaDaBusca({ q: "y".repeat(500) })).get("q").length, 200);
});

test("rota da busca: índice ou arquivos (literal, mínimo 2 caracteres)", () => {
  assert.equal(rotaDaBusca({ q: "" }), null);
  assert.match(rotaDaBusca({ q: "deploy", fonte: "nota" }), /^\/api\/v1\/busca\?.*fonte=nota/);
  assert.equal(rotaDaBusca({ q: " a ", fonte: "arquivos" }), null);
  const url = new URL(rotaDaBusca({ q: "  def \n politica ", fonte: "arquivos", limite: 10 }), "http://x");
  assert.equal(url.pathname, "/api/v1/busca/arquivos");
  assert.equal(url.searchParams.get("q"), "def politica");
  assert.equal(url.searchParams.get("limite"), "10");
  assert.equal(url.searchParams.has("fonte"), false);
});

test("checklist: itens do texto, trocar uma lista sem mexer nas outras, progresso", () => {
  assert.deepEqual(itensDoTexto(" - a \n\n* b\n• c\nd ").itens, ["a", "b", "c", "d"]);
  assert.equal(itensDoTexto("x".repeat(161)).erros.length, 1);
  assert.equal(itensDoTexto(Array.from({ length: 26 }, (_, i) => `i${i}`).join("\n")).erros.length, 1);
  const base = { seguranca: ["s"], desempenho: ["d"] };
  assert.deepEqual(comChecklist(base, "seguranca", ["s1", "s2"]), { seguranca: ["s1", "s2"], desempenho: ["d"] });
  assert.deepEqual(comChecklist(base, "desempenho", []), { seguranca: ["s"] });
  assert.deepEqual(base, { seguranca: ["s"], desempenho: ["d"] }); // não muda o original
  assert.ok(NOME_CHECKLIST.test("revisao-api") && !NOME_CHECKLIST.test("Revisão"));
  assert.deepEqual(progressoChecklist(["a", "b"], new Set([1])), { texto: "1/2", completo: false });
  assert.deepEqual(progressoChecklist(["a", "b"], new Set([0, 1])), { texto: "2/2", completo: true });
  assert.equal(progressoChecklist([], new Set()).completo, false);
});

test("tags: minúsculas, sem repetir, avisa as inválidas", () => {
  assert.deepEqual(tagsDoTexto("Infra, rede  infra").tags, ["infra", "rede"]);
  assert.equal(tagsDoTexto("ok, não-vale").erros.length, 1);
  assert.equal(tagsDoTexto(Array.from({ length: 12 }, (_, i) => `t${i}`).join(",")).tags.length, 10);
});

test("nota nova: título obrigatório, alvo quando não é global, nunca nasce como contexto (R11)", () => {
  const ok = pedidoDeNota({ titulo: " Backup ", texto: "restic", tags: "infra" });
  assert.deepEqual(ok.erros, []);
  assert.deepEqual(ok.pedido, { titulo: "Backup", texto: "restic", tags: ["infra"], escopo: "global", contexto: false });
  assert.equal(pedidoDeNota({ titulo: "" }).erros.length, 1);
  assert.equal(pedidoDeNota({ titulo: "x", escopo: "agente" }).erros.length, 1);
  assert.equal(pedidoDeNota({ titulo: "x", escopo: "projeto", alvo: "charles" }).pedido.alvo, "charles");
  assert.equal(pedidoDeNota({ titulo: "x", texto: "y".repeat(4001) }).erros.length, 1);
});

test("grupos de notas: sugestões de agente separadas das ativas; rejeitadas somem", () => {
  const g = gruposDeNotas([
    { id: 1, estado: "ativa" },
    { id: 2, estado: "sugerida" },
    { id: 3, estado: "rejeitada" },
  ]);
  assert.deepEqual(g.sugeridas.map((n) => n.id), [2]);
  assert.deepEqual(g.ativas.map((n) => n.id), [1]);
  assert.deepEqual(gruposDeNotas(undefined), { sugeridas: [], ativas: [] });
});

test("regra nova: só perguntar ou negar (R2), nunca aprovar", () => {
  assert.deepEqual(pedidoDeRegra({ efeito: "negar", padrao: " rm ", motivo: " não " }), {
    erros: [],
    pedido: { efeito: "negar", casamento: "contem", padrao: "rm", motivo: "não" },
  });
  assert.ok(pedidoDeRegra({ efeito: "aprovar", padrao: "ls", motivo: "m" }).erros.length >= 1);
  assert.equal(pedidoDeRegra({ efeito: "perguntar", casamento: "regex", padrao: "(", motivo: "m" }).erros.length, 1);
  assert.equal(pedidoDeRegra({ efeito: "negar", padrao: "", motivo: "" }).erros.length, 2);
  const com = pedidoDeRegra({ efeito: "negar", padrao: "x", motivo: "m", ferramenta: "Bash", agente: "a" }).pedido;
  assert.equal(com.ferramenta, "Bash");
  assert.equal(com.agente, "a");
});

test("frase do precedente: data curta e o verbo certo", () => {
  assert.equal(frasePrecedente({ em: "2026-11-12T10:00:00Z", status: "negada", agente: "a", resposta: null }), "Em 12/11 você negou (a)");
  assert.equal(frasePrecedente({ em: "2026-01-05T10:00:00Z", status: "aprovada", agente: "b", resposta: "ok" }), "Em 05/01 você aprovou (b): ok");
  assert.match(frasePrecedente({ em: "lixo", status: "negada", agente: "a" }), /^Em \? /);
});
