// Regras puras dos componentes da Oficina (testadas em Node, sem DOM).

const NOME = /^[a-z0-9][a-z0-9._-]{0,39}$/;
export const CAMINHOS_MAX = 20;
export const LOG_MAX = 400;

/** "docs/, core/a.py\n  docs/" → ["docs", "core/a.py"]: separa por vírgula ou linha, sem repetir. */
export function listaDeCaminhos(texto) {
  const vistos = [];
  for (const parte of String(texto ?? "").split(/[,\n]/)) {
    const c = parte.trim().replace(/\/+$/, "");
    if (c && !vistos.includes(c)) vistos.push(c);
  }
  return vistos.slice(0, CAMINHOS_MAX);
}

/** Confere o formulário de iniciar antes de mandar (o servidor confere de novo). */
export function pedidoDeInicio({ nome, repositorio, tarefa, escopo, travados, modelo, ensaio }) {
  const erros = [];
  const n = String(nome ?? "").trim();
  if (!NOME.test(n)) erros.push("Nome: minúsculas, números, ponto, hífen ou sublinhado (até 40).");
  if (!repositorio) erros.push("Escolha o repositório.");
  if (!String(tarefa ?? "").trim()) erros.push("Descreva a tarefa.");
  const pedido = {
    nome: n,
    repositorio,
    tarefa: String(tarefa ?? "").trim(),
    escopo: listaDeCaminhos(escopo),
    travados: listaDeCaminhos(travados),
    ensaio: Boolean(ensaio),
  };
  if (modelo) pedido.modelo = modelo;
  return { erros, pedido };
}

/** Rótulo curto do status do git (XY do porcelain). */
export function rotuloStatus(indice, worktree) {
  if (indice === "?" && worktree === "?") return "novo (não rastreado)";
  const partes = [];
  if (indice !== " ") partes.push(`preparado: ${LETRA[indice] ?? indice}`);
  if (worktree !== " ") partes.push(`mudou: ${LETRA[worktree] ?? worktree}`);
  return partes.join(" · ") || "sem mudança";
}
const LETRA = { M: "alterado", A: "novo", D: "apagado", R: "renomeado", C: "copiado", U: "em conflito" };

/** Query do log ao vivo. */
export function consultaDoLog({ agente, tipos, texto, depois } = {}) {
  const q = new URLSearchParams();
  if (agente) q.set("agente", agente);
  for (const t of tipos ?? []) q.append("tipo", t);
  if (texto && texto.trim()) q.set("texto", texto.trim());
  if (depois) q.set("depois_de", String(depois));
  q.set("limite", "200");
  return q.toString();
}

/** Junta as linhas novas (mais recentes primeiro) por cima das que já estão, sem repetir id. */
export function juntarLog(atuais, novas, max = LOG_MAX) {
  const ids = new Set(atuais.map((l) => l.id));
  return [...novas.filter((l) => !ids.has(l.id)), ...atuais].slice(0, max);
}

export function mb(n) {
  return n >= 1024 ? `${(n / 1024).toFixed(1)} GB` : `${Math.round(n)} MB`;
}
