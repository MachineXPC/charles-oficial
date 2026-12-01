// Sistemas e edições (NUC-33). Os NOMES Missão/Cabine/Oficina são só da interface: a API, o banco e
// a config continuam com autonomo|copiloto|manual (regra R6). Módulo puro: testado em Node.

export const SISTEMA_DO_MODO = { autonomo: "missao", copiloto: "cabine", manual: "oficina" };
export const MODO_DO_SISTEMA = { missao: "autonomo", cabine: "copiloto", oficina: "manual" };
export const NOMES = { missao: "Missão", cabine: "Cabine", oficina: "Oficina" };
export const EXPLICA = {
  missao: "Você dá objetivos e supervisiona por exceção. Os agentes só fazem sozinhos o que é somente leitura; todo risco vem para a fila.",
  cabine: "Pair programming: o agente propõe, você valida cada passo. Tudo que pede permissão vem para a fila.",
  oficina: "Você dirige; os agentes são ferramentas que você chama. Nada é aprovado nem negado sozinho.",
};
export const DENSIDADE = { missao: "baixa", cabine: "media", oficina: "alta" };
export const TELAS = ["esquerda", "centro", "direita"];
export const NOME_TELA = { esquerda: "esquerda", centro: "centro", direita: "direita" };
export const EDICOES = ["1tela", "3telas"];

/**
 * Qual edição usar. `telas` = número de monitores, ou null quando não dá para saber (navegador
 * comum): aí `auto` fica em 1 tela e o Daniel escolhe 3 telas na preferência.
 */
export function resolverEdicao(preferencia, telas = null) {
  if (preferencia === "1tela" || preferencia === "3telas") return preferencia;
  return typeof telas === "number" && telas >= 3 ? "3telas" : "1tela";
}

// tela.html?s=<sistema>&t=<tela>: só valores conhecidos; qualquer outra coisa é recusada.
export function lerTela(search) {
  const q = new URLSearchParams(search);
  const s = q.get("s");
  const t = q.get("t");
  if (!Object.hasOwn(NOMES, s ?? "") || !TELAS.includes(t ?? "")) return null;
  return { sistema: s, tela: t };
}

export function enderecoTela(sistema, tela) {
  if (!Object.hasOwn(NOMES, sistema) || !TELAS.includes(tela)) throw new Error("tela desconhecida");
  return `/tela.html?s=${sistema}&t=${tela}`;
}

export function rotuloEdicao(edicao) {
  return edicao === "3telas" ? "3 telas" : "1 tela";
}

// Densidade efetiva: a preferência manda; "auto" segue o sistema (e 3 telas sobe um nível).
export function densidade(sistema, edicao, preferencia = "auto") {
  if (preferencia && preferencia !== "auto") return preferencia;
  const base = DENSIDADE[sistema] ?? "media";
  if (edicao !== "3telas") return base;
  return { baixa: "media", media: "alta", alta: "alta" }[base];
}
