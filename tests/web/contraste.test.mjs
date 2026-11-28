// Contraste dos tokens (web/css/tokens.css): todo par de TEXTO sobre superfície precisa de 4,5:1
// (WCAG AA), nos dois temas. Lê o próprio CSS, então mudar uma cor sem conferir quebra o teste.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../../web/css/tokens.css", import.meta.url), "utf8");

function bloco(seletor) {
  const i = css.indexOf(`${seletor} {`);
  assert.ok(i >= 0, `bloco ${seletor} não encontrado`);
  const corpo = css.slice(i, css.indexOf("}", i));
  return Object.fromEntries([...corpo.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-f]{6})\b/g)].map((m) => [m[1], m[2]]));
}

const escuro = bloco(":root");
const claro = { ...escuro, ...bloco(':root[data-tema="claro"]') };

function luminancia(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const lin = (c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

export function contraste(a, b) {
  const [l1, l2] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

const TEXTOS = ["text", "text2", "muted", "green", "amber", "red"];
const FUNDOS = ["bg", "panel", "panel2", "sunk"];

for (const [nome, tema] of [
  ["escuro", escuro],
  ["claro", claro],
]) {
  test(`tema ${nome}: texto sobre superfície tem contraste >= 4,5:1`, () => {
    for (const t of TEXTOS) {
      for (const f of FUNDOS) {
        const c = contraste(tema[t], tema[f]);
        assert.ok(c >= 4.5, `${t} (${tema[t]}) sobre ${f} (${tema[f]}): ${c.toFixed(2)}`);
      }
    }
  });
  test(`tema ${nome}: texto de botão sobre verde e vermelho`, () => {
    assert.ok(contraste(tema["green-ink"], tema.green) >= 4.5, "green-ink sobre green");
    assert.ok(contraste(tema["red-ink"], tema.red) >= 4.5, "red-ink sobre red");
  });
}

test("uma paleta só: sem ciano e o verde principal é o da identidade", () => {
  assert.equal(escuro.green, "#7be05a");
  for (const proibido of ["#1fa6d6", "#7fdcff", "#00ffff"]) assert.ok(!css.includes(proibido), proibido);
});
