// Regra R5 (uma paleta só) e R7 (sem nada externo) no CSS da V3.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

const raiz = new URL("../../web/css/", import.meta.url);
const ler = (nome) => readFileSync(new URL(nome, raiz), "utf8");
const todos = readdirSync(raiz, { recursive: true }).filter((f) => String(f).endsWith(".css"));

test("shell.css não define cor própria: só tokens (var(--...))", () => {
  const css = ler("shell.css").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.deepEqual(css.match(/#[0-9a-f]{3,8}\b/gi) ?? [], []);
});

test("nenhum CSS troca estilo por sistema (o sistema se reconhece por nome, ícone e organização)", () => {
  for (const f of todos) assert.ok(!/\[data-sistema/.test(ler(f)), `${f} usa [data-sistema]`);
});

test("nenhum CSS busca nada fora do Charles (fontes, imagens, @import)", () => {
  for (const f of todos) {
    const css = ler(f);
    assert.ok(!/url\(\s*["']?(https?:)?\/\//i.test(css), `${f} aponta para fora`);
    assert.ok(!/@import/i.test(css), `${f} usa @import`);
  }
});
