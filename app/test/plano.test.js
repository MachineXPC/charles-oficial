"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { cadeiaConfere, destino, lerConfig, planejarJanelas, validarUrl } = require("../lib/plano");

const tela = (id, x, primary = false) => ({ id, primary, bounds: { x, y: 0, width: 1920, height: 1080 } });

test("só https (http só local), sem usuário/senha", () => {
  assert.equal(validarUrl("https://charles.home.arpa/qualquer"), "https://charles.home.arpa");
  assert.equal(validarUrl("http://127.0.0.1:8700"), "http://127.0.0.1:8700");
  assert.throws(() => validarUrl("http://charles.home.arpa"));
  assert.throws(() => validarUrl("https://eu:senha@charles.home.arpa"));
  assert.throws(() => validarUrl("javascript:alert(1)"));
});

test("configuração inválida cai no padrão, sem quebrar", () => {
  const c = lerConfig({ satelites: [{ monitor: 1, painel: "decisoes" }, { monitor: 2, painel: "rm -rf" }, { monitor: 3, visao: "infra" }], raiz_sha256: "xyz" });
  assert.deepEqual(c.satelites, [{ monitor: 3, painel: null, visao: "infra" }]);
  assert.equal(c.raizSha256, "");
  assert.equal(c.url, "https://charles.home.arpa");
});

test("hub no monitor principal e satélites nos outros, da esquerda para a direita", () => {
  const config = lerConfig({ url: "https://c.home.arpa" });
  const plano = planejarJanelas([tela(7, 1920), tela(5, 0, true), tela(9, -1920)], config);
  assert.deepEqual(
    plano.map((p) => [p.papel, p.tela.id, p.url]),
    [
      ["hub", 5, "https://c.home.arpa/"],
      ["satelite", 9, "https://c.home.arpa/painel.html?p=decisoes"],
      ["satelite", 7, "https://c.home.arpa/painel.html?p=agentes"],
    ],
  );
});

test("notebook sozinho: só o hub", () => {
  const plano = planejarJanelas([tela(1, 0, true)], lerConfig({}));
  assert.equal(plano.length, 1);
  assert.equal(plano[0].papel, "hub");
});

test("satélite pedido para um monitor que não existe é ignorado", () => {
  const config = lerConfig({ satelites: [{ monitor: 4, painel: "chat" }, { monitor: 2, visao: "infra" }] });
  const plano = planejarJanelas([tela(1, 0, true), tela(2, 1920)], config);
  assert.deepEqual(plano.map((p) => p.url), ["https://charles.home.arpa/", "https://charles.home.arpa/#infra"]);
});

test("a janela só navega dentro do Charles", () => {
  const c = "https://charles.home.arpa";
  assert.equal(destino(c, "https://charles.home.arpa/#tarefas"), "dentro");
  assert.equal(destino(c, "https://charles.home.arpa/painel.html?p=chat"), "janela");
  assert.equal(destino(c, "https://db-ip.com"), "externo");
  assert.equal(destino(c, "http://exemplo.com"), "bloquear");
  assert.equal(destino(c, "file:///etc/passwd"), "bloquear");
  assert.equal(destino(c, "nada"), "bloquear");
});

test("HTTPS interno: aceita só se a cadeia termina na raiz configurada", () => {
  const raiz = crypto.randomBytes(32);
  const fp = (buf) => `sha256/${buf.toString("base64")}`;
  const cadeia = { fingerprint: fp(crypto.randomBytes(32)), issuerCert: { fingerprint: fp(raiz) } };
  const hex = raiz.toString("hex").toUpperCase();
  assert.equal(cadeiaConfere(cadeia, hex), true);
  assert.equal(cadeiaConfere(cadeia, "AB".repeat(32)), false);
  assert.equal(cadeiaConfere(cadeia, ""), false); // sem raiz configurada: nunca aceita
  assert.equal(cadeiaConfere({ fingerprint: "sha1/xx" }, hex), false);
});
