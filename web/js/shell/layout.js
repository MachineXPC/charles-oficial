// Motor de layout (V3). Cada sistema × edição × tela é um MANIFESTO declarativo (um objeto): a grade,
// o que entra em cada área, as visões do palco e a densidade. O motor só interpreta manifestos: para
// mudar uma tela, muda o manifesto, não o motor (evita escrever 6 aplicativos).
// validarManifesto e escolherGrade são puros (testados em Node); montarLayout mexe no DOM.
import { CATALOGO } from "../componentes/catalogo.js";
import { EDICOES, NOMES, TELAS } from "./edicao.js";

const NOME_AREA = /^[a-z][a-z0-9-]{0,24}$/;
export const LARGURA_CHEIA = 1700; // ≥ 1700 px: grade completa do manifesto
export const LARGURA_ESTREITA = 1200; // < 1200 px: palco + painel lateral sobreposto (única "gaveta")

function nomesDaGrade(areas) {
  return new Set(areas.flatMap((linha) => linha.trim().split(/\s+/)).filter((n) => n !== "."));
}

function validarGrade(grade, onde, erros) {
  if (!grade || !Array.isArray(grade.areas) || !grade.areas.length) {
    erros.push(`${onde}: grade.areas precisa ser uma lista de linhas`);
    return new Set();
  }
  const larguras = new Set(grade.areas.map((l) => l.trim().split(/\s+/).length));
  if (larguras.size !== 1) erros.push(`${onde}: todas as linhas da grade precisam ter o mesmo número de colunas`);
  if (typeof grade.colunas !== "string" || grade.colunas.split(/\s+(?![^(]*\))/).length !== [...larguras][0]) {
    erros.push(`${onde}: grade.colunas não bate com o número de colunas das áreas`);
  }
  const nomes = nomesDaGrade(grade.areas);
  for (const n of nomes) if (!NOME_AREA.test(n)) erros.push(`${onde}: nome de área inválido '${n}'`);
  return nomes;
}

/** Lista de erros (vazia = manifesto válido). Nunca lança: o teste mostra todos os problemas juntos. */
export function validarManifesto(m) {
  const erros = [];
  if (!m || typeof m !== "object") return ["manifesto vazio"];
  if (!Object.hasOwn(NOMES, m.sistema)) erros.push(`sistema desconhecido: ${m.sistema}`);
  if (!EDICOES.includes(m.edicao)) erros.push(`edição desconhecida: ${m.edicao}`);
  if (m.edicao === "3telas" && !TELAS.includes(m.tela)) erros.push(`3 telas precisa de tela (esquerda|centro|direita): ${m.tela}`);
  if (m.edicao === "1tela" && m.tela != null) erros.push("1 tela não tem 'tela'");
  if (typeof m.titulo !== "string" || !m.titulo) erros.push("falta o título da tela");
  if (!m.areas || typeof m.areas !== "object") return [...erros, "faltam as áreas"];

  const naGrade = validarGrade(m.grade, "grade", erros);
  const declaradas = new Set(Object.keys(m.areas));
  for (const n of naGrade) if (!declaradas.has(n)) erros.push(`área '${n}' está na grade mas não foi declarada`);
  for (const n of declaradas) if (!naGrade.has(n)) erros.push(`área '${n}' foi declarada mas não está na grade`);
  if (m.compacta) {
    const naCompacta = validarGrade(m.compacta, "compacta", erros);
    for (const n of naCompacta) if (!declaradas.has(n)) erros.push(`compacta: área '${n}' não declarada`);
    if (!naCompacta.has("palco")) erros.push("compacta: o palco precisa continuar na grade");
  }

  if (!declaradas.has("palco") || !Array.isArray(m.areas.palco?.visoes)) erros.push("toda tela tem uma área 'palco' com visões");
  const usados = [];
  const visoes = new Set();
  for (const [nome, area] of Object.entries(m.areas)) {
    if (nome === "palco") {
      const lista = area.visoes ?? [];
      if (!lista.length || lista.length > 9) erros.push("o palco tem de 1 a 9 visões (Ctrl+1…9)");
      for (const v of lista) {
        if (!/^[a-z][a-z0-9-]{0,20}$/.test(v.id ?? "") || visoes.has(v.id)) erros.push(`visão com id inválido ou repetido: ${v.id}`);
        visoes.add(v.id);
        if (!v.titulo) erros.push(`visão ${v.id} sem título`);
        usados.push(...(v.componentes ?? []).map((c) => c.c));
        if (!v.componentes?.length) erros.push(`visão ${v.id} sem componentes`);
      }
    } else {
      if (!area.componentes?.length) erros.push(`área '${nome}' sem componentes`);
      usados.push(...(area.componentes ?? []).map((c) => c.c));
    }
  }
  const vistos = new Set();
  for (const c of usados) {
    if (!Object.hasOwn(CATALOGO, c)) erros.push(`componente desconhecido: ${c}`);
    else if (CATALOGO[c].unico && vistos.has(c)) erros.push(`componente '${c}' só pode aparecer uma vez por janela`);
    vistos.add(c);
  }
  return erros;
}

/** Qual grade usar para a largura do contêiner: cheia, compacta ou estreita (só o palco). */
export function escolherGrade(m, largura) {
  if (largura >= LARGURA_CHEIA) return { tipo: "cheia", grade: m.grade };
  if (largura >= LARGURA_ESTREITA) return { tipo: "compacta", grade: m.compacta ?? m.grade };
  return { tipo: "estreita", grade: { colunas: "minmax(0, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco"] } };
}

/** Componentes que a janela precisa buscar (soma das fontes de tudo que o manifesto usa). */
export function componentesDoManifesto(m) {
  const lista = [];
  for (const [nome, area] of Object.entries(m.areas)) {
    if (nome === "palco") for (const v of area.visoes) lista.push(...v.componentes.map((c) => c.c));
    else lista.push(...area.componentes.map((c) => c.c));
  }
  return [...new Set(lista)];
}
