// Edições do Charles 3.0 no app (NUC-33, etapa 7): regras puras, sem Electron (testadas com
// `node --test`). Decidem qual monitor é esquerda/centro/direita, quais janelas abrir e o que fazer
// quando um monitor liga ou desliga.
"use strict";

const EDICOES = ["auto", "1tela", "3telas"];
const TELAS = ["esquerda", "centro", "direita"];
const SISTEMAS = ["missao", "cabine", "oficina"];

/** Monitores da esquerda para a direita (pelo centro horizontal; empate: de cima para baixo). */
function emOrdem(telas) {
  const cx = (t) => t.bounds.x + t.bounds.width / 2;
  const cy = (t) => t.bounds.y + t.bounds.height / 2;
  return [...telas].sort((a, b) => cx(a) - cx(b) || cy(a) - cy(b));
}

/** `edicao` e `telas` da config, conferidos (o que não for válido cai no padrão). */
function lerEdicao(bruto) {
  const c = bruto && typeof bruto === "object" ? bruto : {};
  const edicao = EDICOES.includes(c.edicao) ? c.edicao : null; // null = config antiga (só satelites)
  let telas = null;
  const t = c.telas;
  if (t && typeof t === "object" && TELAS.every((k) => Number.isInteger(t[k]) && t[k] >= 1 && t[k] <= 8)) {
    const indices = TELAS.map((k) => t[k]);
    if (new Set(indices).size === 3) telas = { esquerda: t.esquerda, centro: t.centro, direita: t.direita };
  }
  return { edicao, telas };
}

/**
 * Qual edição e qual monitor para cada tela.
 * - `1tela`: tudo no monitor principal.
 * - `3telas`: com 3 monitores, esquerda→direita pela geometria; com mais de 3, os 3 vizinhos em volta
 *   do principal (o principal fica no centro quando dá); `telas` (índices 1…N da esquerda para a
 *   direita) sobrepõe, se os três existirem. Com menos de 3 monitores, não dá: volta a `1tela`.
 * - `auto` (e config antiga sem `edicao`): 3 ou mais monitores → `3telas`; senão `1tela`.
 * @returns {{edicao: "1tela"|"3telas", principal: object, esquerda?: object, centro?: object, direita?: object}}
 */
function atribuirTelas(telas, { edicao = "auto", telas: override = null } = {}) {
  if (!telas.length) return { edicao: "1tela", principal: null };
  const principal = telas.find((t) => t.primary) ?? telas[0];
  const quer3 = edicao === "3telas" || ((edicao === "auto" || edicao === null) && telas.length >= 3);
  if (!quer3 || telas.length < 3) return { edicao: "1tela", principal };
  const ordem = emOrdem(telas);
  if (override) {
    const [e, c, d] = TELAS.map((k) => ordem[override[k] - 1]);
    if (e && c && d) return { edicao: "3telas", principal, esquerda: e, centro: c, direita: d };
  }
  const i = ordem.indexOf(principal);
  const inicio = Math.max(0, Math.min(i - 1, ordem.length - 3));
  const [esquerda, centro, direita] = ordem.slice(inicio, inicio + 3);
  return { edicao: "3telas", principal, esquerda, centro, direita };
}

/**
 * Janelas da edição 3 telas: o centro é o hub (/), esquerda e direita são tela.html. O sistema vem
 * do modo atual; se o app não souber, a própria página corrige (a tela segue o modo).
 */
function janelasTresTelas(a, url, sistema = "cabine") {
  const s = SISTEMAS.includes(sistema) ? sistema : "cabine";
  return TELAS.map((t) => ({
    papel: t === "centro" ? "hub" : "tela",
    nome: t,
    tela: a[t],
    url: t === "centro" ? `${url}/` : `${url}/tela.html?s=${s}&t=${t}`,
  }));
}

/**
 * Ligou/desligou monitor. Nunca troca sem perguntar (pode haver rascunho aberto): com edição fixa,
 * mantém; com `auto`, pergunta quando a edição sugerida mudou.
 * @returns {"manter"|"perguntar"}
 */
function decidirTroca(atual, sugerida, edicaoConfig) {
  if (atual === sugerida) return "manter";
  if (edicaoConfig === "1tela" || edicaoConfig === "3telas") {
    // Fixa em 3 telas e sobraram menos de 3 monitores: não há como manter, pergunta também.
    return edicaoConfig === "3telas" && sugerida === "1tela" ? "perguntar" : "manter";
  }
  return "perguntar";
}

/** O que a página pode saber pelo preload (somente leitura): quantos monitores e a edição. */
function resumoParaPagina(telas, a) {
  return { quantidade: telas.length, edicao: a.edicao };
}

module.exports = { EDICOES, TELAS, emOrdem, lerEdicao, atribuirTelas, janelasTresTelas, decidirTroca, resumoParaPagina };
