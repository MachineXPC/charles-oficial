// Macros da Oficina (OFI-14): sequência de AÇÕES DO PAINEL (ids da paleta Ctrl+K) que o Daniel
// grava e repete. Não guarda comando de shell nem texto: rodar uma macro é o mesmo que apertar os
// mesmos botões, na mesma ordem, e cada ação continua pedindo o que já pedia (confirmação, PIN).
// As regras espelham core/src/charles_core/domain/macros.py (o servidor valida de novo).
// Módulo sem DOM: testado em tests/web/oficina.test.mjs.

export const MACROS_MAX = 15;
export const PASSOS_MAX = 10;
export const NOME_MAX = 40;
const ID_RE = /^[a-z0-9:._-]{1,60}$/;
// PIN (trocar para Missão), pânico, bloquear e a paleta ficam de fora; outra macro também (recursão).
const PROIBIDAS = new Set(["panico", "bloquear", "paleta", "modo.missao"]);

export const passoPermitido = (id) => typeof id === "string" && ID_RE.test(id) && !PROIBIDAS.has(id) && !id.startsWith("macro.");

/** Gravador: anota cada ação executada enquanto liga; ignora as proibidas e para no teto. */
export function criarGravador() {
  let passos = null;
  return {
    gravando: () => passos !== null,
    iniciar() {
      passos = [];
    },
    anotar(id) {
      if (passos === null || !passoPermitido(id) || passos.length >= PASSOS_MAX) return false;
      passos.push(id);
      return true;
    },
    passos: () => [...(passos ?? [])],
    parar() {
      const p = passos ?? [];
      passos = null;
      return p;
    },
  };
}

/** Guarda (ou substitui, pelo nome) uma macro. Com erro, a lista volta igual. */
export function comMacro(lista, { nome, passos }) {
  const n = String(nome ?? "").trim();
  const erros = [];
  if (!n || n.length > NOME_MAX || /[\x00-\x1f]/.test(n)) erros.push(`Nome: uma linha de até ${NOME_MAX} caracteres.`);
  if (!Array.isArray(passos) || !passos.length || passos.length > PASSOS_MAX) erros.push(`Uma macro tem de 1 a ${PASSOS_MAX} passos.`);
  else if (!passos.every(passoPermitido)) erros.push("Há um passo que não pode entrar numa macro.");
  const resto = lista.filter((m) => m.nome !== n);
  if (resto.length >= MACROS_MAX) erros.push(`No máximo ${MACROS_MAX} macros.`);
  if (erros.length) return { lista, erros };
  return { lista: [{ nome: n, passos: [...passos] }, ...resto], erros };
}

export const semMacro = (lista, nome) => lista.filter((m) => m.nome !== nome);

/**
 * Roda os passos em ordem. Falha fechada: se algum passo não existe agora (agente que saiu, visão de
 * outro sistema), nada roda. A auditoria é gravada ANTES do primeiro passo; se ela falhar, nada roda.
 * Um passo que dá erro para a sequência (os seguintes não rodam).
 */
export async function rodarMacro(macro, { obter, auditar }) {
  const faltam = macro.passos.filter((id) => !passoPermitido(id) || !obter(id));
  if (faltam.length) return { feitos: 0, erro: `Passo indisponível aqui: ${faltam.join(", ")}.` };
  await auditar(macro);
  let feitos = 0;
  for (const id of macro.passos) {
    try {
      await obter(id).executar();
    } catch (err) {
      return { feitos, erro: `Parou no passo ${feitos + 1} (${id}): ${err?.message ?? err}` };
    }
    feitos += 1;
  }
  return { feitos, erro: null };
}

// O registro de ações é um por página (montado pelo shell); o componente de macros pega daqui o
// gravador e quem roda uma macro (o shell, que sabe gravar a auditoria e avisar).
export const gravadorDaPagina = criarGravador();
let rodarNaPagina = null;
export function ligarExecutor(fn) {
  rodarNaPagina = fn;
}
export const executorAtual = () => rodarNaPagina;
