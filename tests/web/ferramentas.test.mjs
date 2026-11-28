// OFI-19: caixa de ferramentas (funções puras, sem rede).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  ENTRADA_MAX,
  FERRAMENTAS,
  compactarJson,
  converterTempo,
  deBase64,
  formatarJson,
  hash,
  paraBase64,
  separarRegex,
  testarRegex,
} from "../../web/js/componentes/ferramentas/regras.js";

test("JSON: formata, compacta e explica o erro", () => {
  assert.deepEqual(formatarJson('{"a":[1,2]}'), { ok: true, saida: '{\n  "a": [\n    1,\n    2\n  ]\n}' });
  assert.deepEqual(compactarJson('{ "a" : 1 }'), { ok: true, saida: '{"a":1}' });
  const r = formatarJson("{a:1}");
  assert.equal(r.ok, false);
  assert.match(r.erro, /^JSON inválido/);
  assert.equal(formatarJson("x".repeat(ENTRADA_MAX + 1)).ok, false);
});

test("base64 com UTF-8 de ida e volta, aceita a variante de URL", () => {
  assert.equal(paraBase64("ação ✓").saida, "YcOnw6NvIOKckw==");
  assert.equal(deBase64("YcOnw6NvIOKckw==").saida, "ação ✓");
  assert.equal(deBase64(paraBase64("a?b>").saida.replace(/\+/g, "-").replace(/\//g, "_")).saida, "a?b>");
  assert.equal(deBase64("%%%").ok, false);
  assert.equal(deBase64("/w==").ok, false); // byte 0xFF não é UTF-8
});

test("regex: casamentos com posição e grupos; erro e flags inválidas", () => {
  assert.equal(testarRegex("(\\d+)-(\\d+)", "", "a 1-2 b 30-4").saida, '@2: "1-2" $1="1" $2="2"\n@8: "30-4" $1="30" $2="4"');
  assert.equal(testarRegex("z", "i", "abc").saida, "Nenhum casamento.");
  assert.equal(testarRegex("(", "", "x").ok, false);
  assert.equal(testarRegex("a", "gx", "a").ok, false);
  // casamento vazio não trava
  assert.equal(testarRegex("", "", "ab").saida.split("\n").length, 3);
  assert.equal(testarRegex("a", "", "a".repeat(150)).saida.split("\n").at(-1), "… (parou em 100)");
  assert.deepEqual(separarRegex("/a(b)+/gi"), ["a(b)+", "gi"]);
  assert.deepEqual(separarRegex("a/b"), ["a/b", ""]);
});

test("tempo: epoch em s ou ms, ISO e vazio = agora", () => {
  const iso = "ISO (UTC): 2026-11-28T14:03:00.000Z\nepoch s: 1795874580\nepoch ms: 1795874580000";
  assert.equal(converterTempo("1795874580").saida, iso);
  assert.equal(converterTempo("1795874580000").saida, iso);
  assert.equal(converterTempo("2026-11-28T14:03:00Z").saida, iso);
  assert.equal(converterTempo("", new Date("2026-11-28T14:03:00Z")).saida, iso);
  assert.equal(converterTempo("ontem").ok, false);
});

test("hash SHA-256 e SHA-1 conhecidos; algoritmo fora da lista recusa", async () => {
  assert.equal((await hash("abc")).saida, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  assert.equal((await hash("abc", "SHA-1")).saida, "a9993e364706816aba3e25717850c26c9cd0d89d");
  assert.equal((await hash("abc", "MD5")).ok, false);
});

test("toda ferramenta do catálogo devolve {ok, saida|erro}", async () => {
  for (const [id, f] of Object.entries(FERRAMENTAS)) {
    const r = await f.executar("{}", "/x/");
    assert.equal(typeof r.ok, "boolean", id);
    assert.equal(typeof (r.ok ? r.saida : r.erro), "string", id);
  }
});
