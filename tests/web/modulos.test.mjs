// Carrega TODOS os módulos do front em Node (com um DOM de mentira só para a importação): pega erro de
// sintaxe e import de nome que não existe, que sem etapa de build só quebrariam no navegador.
// Não testa comportamento de tela (isso é do make smoke, no Chromium).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const nada = () => falso;
const falso = new Proxy(nada, {
  get: (_, p) => (p === Symbol.toPrimitive ? () => "" : p === "then" ? undefined : falso),
  apply: () => falso,
  construct: () => falso,
});
for (const nome of ["document", "location", "localStorage", "sessionStorage", "navigator", "EventSource", "ResizeObserver", "matchMedia"]) {
  if (!(nome in globalThis)) Object.defineProperty(globalThis, nome, { value: falso, configurable: true });
}
// Canais e timers de verdade manteriam o Node vivo para sempre depois do teste.
globalThis.BroadcastChannel = class {
  addEventListener() {}
  postMessage() {}
};
globalThis.setInterval = () => 0;
globalThis.window = globalThis;
globalThis.addEventListener ??= () => {};
globalThis.requestAnimationFrame ??= () => 0;

const raiz = new URL("../../web/js/", import.meta.url);
// main.js é o ponto de entrada: ao carregar, ele já monta a página (efeito colateral de propósito).
const modulos = readdirSync(fileURLToPath(raiz), { recursive: true })
  .map(String)
  .filter((f) => f.endsWith(".js") && f !== "main.js");

test("todos os módulos do front carregam e os imports existem", async () => {
  assert.ok(modulos.length > 30, `poucos módulos: ${modulos.length}`);
  const falhas = [];
  for (const f of modulos) {
    try {
      await import(new URL(f, raiz).href);
    } catch (err) {
      falhas.push(`${f}: ${err.message.split("\n")[0]}`);
    }
  }
  assert.deepEqual(falhas, []);
});

test("main.js tem sintaxe válida (sem executar)", async () => {
  const { readFileSync } = await import("node:fs");
  const vm = await import("node:vm");
  const fonte = readFileSync(new URL("main.js", raiz), "utf8");
  // Troca imports por nada e confere só a sintaxe do corpo como módulo.
  const corpo = fonte.replace(/^import[\s\S]*?;\s*$/gm, "");
  assert.doesNotThrow(() => new vm.Script(`(async () => {${corpo.replace(/^export /gm, "")}\n})`));
});
