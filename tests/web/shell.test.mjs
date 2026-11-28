// Regras puras do shell V3 (sem navegador): paleta, atalhos, edições, chat do Charles, motor de layout.
import { test } from "node:test";
import assert from "node:assert/strict";

import { buscar, criarRegistro, lembrar, pontuar } from "../../web/js/shell/acoes.js";
import { combinar, detectorEscDuplo, normalizarTecla, teclaDoEvento } from "../../web/js/shell/atalhos.js";
import { interpretar } from "../../web/js/shell/comandos.js";
import { densidade, enderecoTela, lerTela, resolverEdicao, SISTEMA_DO_MODO } from "../../web/js/shell/edicao.js";
import { escolherGrade, validarManifesto } from "../../web/js/shell/layout.js";
import { escolherVisao, visaoPorNumero } from "../../web/js/shell/roteador.js";

// ------------------------------------------------------------------ paleta
test("busca difusa ignora acento e caixa e prefere início de palavra", () => {
  assert.ok(pontuar("missao", "Trocar para Missão") > 0);
  assert.equal(pontuar("xyz", "Pausar todos"), 0);
  assert.ok(pontuar("pt", "Pausar todos") > pontuar("pt", "captar"));
  const acoes = [
    { id: "a", titulo: "Pausar todos os agentes", executar() {} },
    { id: "b", titulo: "Abrir a paleta", executar() {} },
    { id: "c", titulo: "Só na oficina", sistemas: ["oficina"], executar() {} },
  ];
  assert.deepEqual(buscar("pausar", acoes).map((a) => a.id), ["a"]);
  assert.deepEqual(buscar("", acoes, { sistema: "cabine" }).map((a) => a.id).sort(), ["a", "b"]);
  assert.equal(buscar("", acoes, { recentes: ["b"] })[0].id, "b", "recente vem primeiro sem consulta");
});

test("recentes: sem repetir, o último na frente, no máximo 20", () => {
  assert.deepEqual(lembrar(["a", "b", "c"], "b"), ["b", "a", "c"]);
  const muitos = Array.from({ length: 25 }, (_, i) => `x${i}`);
  assert.equal(lembrar(muitos, "novo").length, 20);
});

test("registro recusa id fora do formato que o servidor aceita", () => {
  const r = criarRegistro();
  r.registrar({ id: "parar.pausar", titulo: "x", executar() {} });
  assert.throws(() => r.registrar({ id: "Com Espaço", titulo: "x", executar() {} }));
  assert.equal(r.todas().length, 1);
});

// ------------------------------------------------------------------ atalhos
test("tecla do evento usa a posição física (Shift+. continua '.')", () => {
  assert.equal(teclaDoEvento({ code: "Period", key: ">", ctrlKey: true, shiftKey: true }), "Ctrl+Shift+.");
  assert.equal(teclaDoEvento({ code: "KeyK", key: "k", ctrlKey: true }), "Ctrl+K");
  assert.equal(teclaDoEvento({ code: "Digit3", key: "3", metaKey: true }), "Ctrl+3");
  assert.equal(teclaDoEvento({ code: "Escape", key: "Escape" }), "Escape");
});

test("atalhos personalizados substituem o padrão; inválidos são ignorados", () => {
  const { porTecla, porAcao } = combinar({ paleta: "Alt+P", panico: "<script>" });
  assert.equal(porTecla["Alt+P"], "paleta");
  assert.equal(porAcao.panico, "Ctrl+Shift+P");
  assert.equal(porTecla["Ctrl+Shift+."], "parar.pausar");
  assert.equal(normalizarTecla("Shift+Ctrl+k"), "Ctrl+Shift+K");
});

test("Esc duas vezes seguidas = PARAR; outra tecla no meio desfaz", () => {
  const esc = detectorEscDuplo(700);
  assert.equal(esc("Escape", 0), false);
  assert.equal(esc("Escape", 300), true);
  assert.equal(esc("Escape", 400), false, "o par já foi usado");
  assert.equal(esc("a", 500), false);
  assert.equal(esc("Escape", 600), false);
  assert.equal(esc("Escape", 2000), false, "longe demais");
});

// ------------------------------------------------------------------ edições
test("edição: auto vira 3 telas só com 3+ monitores conhecidos", () => {
  assert.equal(resolverEdicao("auto", null), "1tela");
  assert.equal(resolverEdicao("auto", 2), "1tela");
  assert.equal(resolverEdicao("auto", 3), "3telas");
  assert.equal(resolverEdicao("3telas", 1), "3telas");
  assert.equal(resolverEdicao("lixo", 4), "3telas");
});

test("tela.html aceita só sistemas e telas conhecidos", () => {
  assert.deepEqual(lerTela("?s=cabine&t=direita"), { sistema: "cabine", tela: "direita" });
  for (const ruim of ["?s=autonomo&t=centro", "?s=cabine&t=meio", "?s=__proto__&t=centro", ""]) assert.equal(lerTela(ruim), null, ruim);
  assert.equal(enderecoTela("missao", "esquerda"), "/tela.html?s=missao&t=esquerda");
  assert.throws(() => enderecoTela("x", "centro"));
});

test("nomes da interface mapeiam os modos da API sem mudar a API (R6)", () => {
  assert.deepEqual(SISTEMA_DO_MODO, { autonomo: "missao", copiloto: "cabine", manual: "oficina" });
  assert.equal(densidade("missao", "1tela"), "baixa");
  assert.equal(densidade("cabine", "3telas"), "alta");
  assert.equal(densidade("oficina", "1tela", "baixa"), "baixa");
});

// ------------------------------------------------------------------ chat do Charles
const AG = ["web-hud", "homelab-docs"];
test("chat só PROPÕE: mensagem e ações viram propostas com rótulo", () => {
  assert.deepEqual(interpretar("@web-hud olhe o css", AG), { tipo: "mensagem", agente: "web-hud", texto: "olhe o css", rotulo: "Enviar para @web-hud?" });
  assert.equal(interpretar("/testar @web-hud", AG).texto.startsWith("Rode os testes"), true);
  assert.equal(interpretar("/parar @web-hud", AG).acao, "parar");
  assert.equal(interpretar("/parar", AG).acao, "parar-tudo");
  assert.equal(interpretar("/retomar", AG).acao, "retomar-tudo");
  assert.equal(interpretar("/pânico", AG).acao, "panico");
  assert.equal(interpretar("/encerrar", AG, "web-hud").agente, "web-hud");
  assert.equal(interpretar("oi", AG, "homelab-docs").agente, "homelab-docs");
});

test("chat recusa agente desconhecido, comando desconhecido e falta de destino", () => {
  assert.equal(interpretar("@ninguem oi", AG).tipo, "erro");
  assert.equal(interpretar("/rm -rf", AG).tipo, "erro");
  assert.equal(interpretar("oi", AG).tipo, "erro");
  assert.equal(interpretar("/encerrar", AG).tipo, "erro");
  assert.equal(interpretar("@web-hud", AG).tipo, "erro");
  assert.equal(interpretar("x".repeat(2001), AG).tipo, "erro");
  assert.equal(interpretar("   ", AG).tipo, "vazio");
  assert.equal(interpretar("/ajuda", AG).tipo, "ajuda");
});

// ------------------------------------------------------------------ motor de layout
const SISTEMAS = ["missao", "cabine", "oficina"];
const manifestos = [];
for (const s of SISTEMAS) {
  manifestos.push((await import(`../../web/js/sistemas/${s}/manifesto.1tela.js`)).default);
  const tres = await import(`../../web/js/sistemas/${s}/manifesto.3telas.js`);
  for (const t of ["esquerda", "centro", "direita"]) manifestos.push(tres[t]);
}

test("os 12 manifestos (3 sistemas × 1 tela + 3 telas) são válidos", () => {
  assert.equal(manifestos.length, 12);
  for (const m of manifestos) assert.deepEqual(validarManifesto(m), [], `${m.sistema}.${m.edicao}.${m.tela}`);
});

test("cada sistema tem um título por tela, e nenhuma tela de 3 telas repete outra", () => {
  for (const s of SISTEMAS) {
    const titulos = manifestos.filter((m) => m.sistema === s && m.edicao === "3telas").map((m) => m.titulo);
    assert.equal(new Set(titulos).size, 3, s);
  }
});

test("validação pega erros comuns de manifesto", () => {
  const base = structuredClone(manifestos[0]);
  assert.deepEqual(validarManifesto(base), []);
  const semPalco = { ...base, areas: { ...base.areas } };
  delete semPalco.areas.palco;
  assert.ok(validarManifesto(semPalco).some((e) => e.includes("palco")));
  const repetido = structuredClone(base);
  repetido.areas.tempo.componentes.push({ c: "chat" });
  assert.ok(validarManifesto(repetido).some((e) => e.includes("uma vez por janela")));
  const desconhecido = structuredClone(base);
  desconhecido.areas.tempo.componentes = [{ c: "nao-existe" }];
  assert.ok(validarManifesto(desconhecido).some((e) => e.includes("desconhecido")));
  const torta = structuredClone(base);
  torta.grade.areas = ["radar radar", "palco"];
  assert.ok(validarManifesto(torta).length);
});

test("grade segue a largura do contêiner: cheia, compacta e estreita (só o palco)", () => {
  const m = manifestos[0];
  assert.equal(escolherGrade(m, 3440).tipo, "cheia");
  assert.equal(escolherGrade(m, 1366).tipo, "compacta");
  assert.deepEqual(escolherGrade(m, 1000).grade.areas, ["palco"]);
});

test("roteador: endereço, atual, primeira; Ctrl+N", () => {
  const ids = ["a", "b", "c"];
  assert.equal(escolherVisao("#b", ids), "b");
  assert.equal(escolherVisao("#x", ids, "c"), "c");
  assert.equal(escolherVisao("", ids), "a");
  assert.equal(visaoPorNumero(2, ids), "b");
  assert.equal(visaoPorNumero(9, ids), null);
});
