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

// OFI-13: snippets do Daniel. Mesmos limites do servidor (que confere de novo e recusa segredo).
export const SNIPPETS_MAX = 30;
export const SNIPPET_TITULO_MAX = 60;
export const SNIPPET_TEXTO_MAX = 1000;

/** Acrescenta um snippet (no topo); devolve {lista, erros}. Título repetido substitui o antigo. */
export function comSnippet(lista, { titulo, texto }) {
  const t = String(titulo ?? "").trim();
  const x = String(texto ?? "").replace(/\s+$/, "");
  const erros = [];
  if (!t || t.length > SNIPPET_TITULO_MAX || t.includes("\n")) erros.push(`Título: uma linha de até ${SNIPPET_TITULO_MAX} caracteres.`);
  if (!x.trim() || x.length > SNIPPET_TEXTO_MAX) erros.push(`Texto: até ${SNIPPET_TEXTO_MAX} caracteres.`);
  const resto = (lista ?? []).filter((s) => s.titulo !== t);
  if (resto.length >= SNIPPETS_MAX) erros.push(`No máximo ${SNIPPETS_MAX} snippets.`);
  return { lista: erros.length ? (lista ?? []) : [{ titulo: t, texto: x }, ...resto], erros };
}

export function semSnippet(lista, titulo) {
  return (lista ?? []).filter((s) => s.titulo !== titulo);
}

/** Filtro por texto (título ou conteúdo), sem diferenciar maiúsculas. */
export function filtrarSnippets(lista, consulta) {
  const q = String(consulta ?? "").trim().toLowerCase();
  if (!q) return lista ?? [];
  return (lista ?? []).filter((s) => s.titulo.toLowerCase().includes(q) || s.texto.toLowerCase().includes(q));
}
