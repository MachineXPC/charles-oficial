// R12: os componentes são carregados sob demanda. Confere que o catálogo e os carregadores batem e
// que cada manifesto só puxa o que usa (sem DOM: só a lista de nomes).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { CATALOGO } from "../../web/js/componentes/catalogo.js";
import { componentesDoManifesto } from "../../web/js/shell/layout.js";

// Lê o mapa de carregadores do código-fonte (importar index.js puxaria o DOM).
const fonte = readFileSync(new URL("../../web/js/componentes/index.js", import.meta.url), "utf8");
const carregaveis = new Set([...fonte.matchAll(/^\s+"?([a-z0-9-]+)"?: \(\) => import\("([^"]+)"\)/gm)].map((m) => m[1]));
const caminhos = [...fonte.matchAll(/import\("([^"]+)"\)/g)].map((m) => m[1]);

test("todo componente pronto do catálogo tem carregador, e vice-versa", () => {
  const prontos = Object.entries(CATALOGO).filter(([, c]) => !c.etapa).map(([n]) => n);
  assert.deepEqual([...carregaveis].sort(), prontos.sort());
});

test("nenhum import estático de componente no index (só dom.js e o catálogo)", () => {
  const estaticos = [...fonte.matchAll(/^import .* from "([^"]+)";$/gm)].map((m) => m[1]);
  assert.deepEqual(estaticos.sort(), ["../dom.js", "./catalogo.js"]);
  for (const c of caminhos) assert.match(c, /^\.\.?\/[a-z/.-]+\.js$/);
});

test("cada manifesto pede um subconjunto dos componentes (o resto nem é baixado)", async () => {
  const total = carregaveis.size;
  for (const s of ["missao", "cabine", "oficina"]) {
    const um = (await import(`../../web/js/sistemas/${s}/manifesto.1tela.js`)).default;
    const usados = componentesDoManifesto(um).filter((n) => carregaveis.has(n));
    assert.ok(usados.length < total, `${s} 1 tela carrega tudo`);
  }
});
