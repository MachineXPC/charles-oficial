// OFI-14: regras puras das macros e o ouvinte do registro de ações.
import { test } from "node:test";
import assert from "node:assert/strict";

import { criarRegistro } from "../../web/js/shell/acoes.js";
import { MACROS_MAX, PASSOS_MAX, comMacro, criarGravador, passoPermitido, rodarMacro, semMacro } from "../../web/js/shell/macros.js";

test("passos permitidos espelham o servidor", () => {
  for (const ok of ["tema", "visao.3", "agente.web.pausar", "modo.oficina"]) assert.ok(passoPermitido(ok), ok);
  for (const ruim of ["modo.missao", "panico", "bloquear", "paleta", "macro.0", "Tema", "", 3]) assert.ok(!passoPermitido(ruim), String(ruim));
});

test("gravador anota só ligado, ignora proibidas e para no teto", () => {
  const g = criarGravador();
  assert.equal(g.anotar("tema"), false); // desligado
  g.iniciar();
  assert.ok(g.gravando());
  g.anotar("visao.1");
  g.anotar("panico");
  g.anotar("macro.2");
  assert.deepEqual(g.passos(), ["visao.1"]);
  for (let i = 0; i < 20; i++) g.anotar("tema");
  assert.equal(g.passos().length, PASSOS_MAX);
  assert.equal(g.parar().length, PASSOS_MAX);
  assert.ok(!g.gravando());
  assert.deepEqual(g.passos(), []);
});

test("guardar, substituir pelo nome, limites e apagar", () => {
  const um = comMacro([], { nome: " manhã ", passos: ["visao.1"] });
  assert.deepEqual(um, { lista: [{ nome: "manhã", passos: ["visao.1"] }], erros: [] });
  const dois = comMacro(um.lista, { nome: "noite", passos: ["tema"] }).lista;
  assert.deepEqual(dois.map((m) => m.nome), ["noite", "manhã"]);
  assert.deepEqual(comMacro(dois, { nome: "manhã", passos: ["tema", "visao.2"] }).lista[0].passos, ["tema", "visao.2"]);
  assert.equal(comMacro([], { nome: "", passos: ["tema"] }).erros.length, 1);
  assert.equal(comMacro([], { nome: "x", passos: [] }).erros.length, 1);
  assert.equal(comMacro([], { nome: "x", passos: ["panico"] }).erros.length, 1);
  const cheia = Array.from({ length: MACROS_MAX }, (_, i) => ({ nome: `m${i}`, passos: ["tema"] }));
  const r = comMacro(cheia, { nome: "nova", passos: ["tema"] });
  assert.equal(r.erros.length, 1);
  assert.equal(r.lista, cheia);
  assert.deepEqual(semMacro(dois, "noite").map((m) => m.nome), ["manhã"]);
});

test("rodar: audita antes, falha fechada com passo faltando, para no erro", async () => {
  const feito = [];
  const reg = criarRegistro();
  reg.registrar({ id: "a", titulo: "A", executar: () => feito.push("a") });
  reg.registrar({ id: "b", titulo: "B", executar: () => { throw new Error("cancelado"); } });
  reg.registrar({ id: "c", titulo: "C", executar: () => feito.push("c") });
  const auditadas = [];
  const deps = { obter: (id) => reg.obter(id), auditar: async (m) => auditadas.push([...feito, m.nome]) };

  const falta = await rodarMacro({ nome: "x", passos: ["a", "sumiu"] }, deps);
  assert.match(falta.erro, /sumiu/);
  assert.deepEqual(feito, []);
  assert.equal(auditadas.length, 0); // nada rodou, nada auditado

  const ok = await rodarMacro({ nome: "ok", passos: ["a", "c"] }, deps);
  assert.deepEqual(ok, { feitos: 2, erro: null });
  assert.deepEqual(auditadas[0], ["ok"]); // auditou antes do primeiro passo

  feito.length = 0;
  const parou = await rodarMacro({ nome: "p", passos: ["a", "b", "c"] }, deps);
  assert.equal(parou.feitos, 1);
  assert.match(parou.erro, /passo 2 \(b\)/);
  assert.deepEqual(feito, ["a"]); // c não rodou

  const semAuditoria = await rodarMacro({ nome: "s", passos: ["a"] }, { ...deps, auditar: async () => { throw new Error("offline"); } }).catch((e) => e);
  assert.equal(semAuditoria.message, "offline");
});

test("registro avisa os ouvintes só quando o Daniel executa", async () => {
  const reg = criarRegistro();
  const vistos = [];
  reg.registrar({ id: "tema", titulo: "Tema", executar: () => "ok" });
  const tirar = reg.aoExecutar((id) => vistos.push(id));
  assert.equal(await reg.executar("tema"), "ok");
  assert.equal(reg.executar("nao-existe"), undefined);
  reg.obter("tema").executar(); // direto (como a macro faz): não avisa
  tirar();
  reg.executar("tema");
  assert.deepEqual(vistos, ["tema"]);
});
