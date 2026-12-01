// Regras puras dos componentes de conhecimento — plano, busca, notas, regras e precedentes
// (testadas em Node, sem DOM). O servidor confere tudo de novo; aqui é só para avisar antes.

const NOME = /^[a-z0-9][a-z0-9._-]{0,39}$/;
const TAG = /^[a-z0-9][a-z0-9-]{0,23}$/;
export const PASSOS_MAX = 30;
export const PASSO_MAX = 200;
export const TAGS_MAX = 10;

/**
 * Agente do plano: o selecionado (em qualquer janela), se existir; senão quem espera você; senão o
 * primeiro. Diferente da Cabine, não exige worktree (o plano vale para qualquer agente).
 */
export function agenteDoPlano(selecionado, agentes) {
  const lista = (agentes ?? []).filter((a) => NOME.test(a.nome) && a.estado !== "encerrado");
  if (selecionado && lista.some((a) => a.nome === selecionado)) return selecionado;
  return (lista.find((a) => a.estado === "aguardando") ?? lista[0])?.nome ?? null;
}

/** Textarea → passos: uma linha por passo, sem marcador de lista, sem vazias, com teto. */
export function passosDoTexto(texto) {
  const passos = String(texto ?? "")
    .split("\n")
    // Marcador só conta seguido de espaço: "1.5 GB" e "-v" continuam inteiros.
    .map((l) => l.replace(/^\s*(?:(?:[-*•]|\d+[.)]|\[[ xX]?\])(?=\s|$)\s*)+/, "").trim())
    .filter(Boolean);
  const erros = [];
  if (!passos.length) erros.push("Escreva pelo menos um passo (um por linha).");
  if (passos.length > PASSOS_MAX) erros.push(`No máximo ${PASSOS_MAX} passos (tem ${passos.length}).`);
  if (passos.some((p) => p.length > PASSO_MAX)) erros.push(`Algum passo passa de ${PASSO_MAX} caracteres: o servidor corta.`);
  return { passos: passos.slice(0, PASSOS_MAX), erros };
}

export function textoDosPassos(passos) {
  return (passos ?? []).map((p) => p.texto).join("\n");
}

export const FONTES = {
  decisao: "decisão",
  mensagem: "mensagem",
  caixa_preta: "caixa-preta",
  auditoria: "auditoria",
  nota: "nota",
  missao: "missão",
};

/** Query da busca universal. Consulta vazia ⇒ null (nem chama o servidor). */
export function consultaDaBusca({ q, fonte, agente, limite = 30 } = {}) {
  const termo = String(q ?? "").trim();
  if (!termo) return null;
  const p = new URLSearchParams({ q: termo.slice(0, 200), limite: String(limite) });
  if (fonte && FONTES[fonte]) p.append("fonte", fonte);
  if (agente && NOME.test(agente)) p.set("agente", agente);
  return p.toString();
}

/** Fonte especial "arquivos" (busca literal nos repositórios, rota própria, só no painel). Outras
 * fontes vão para o índice. Texto curto demais para arquivos (menos de 2 letras) ⇒ null. */
export const ARQUIVOS = "arquivos";
export function rotaDaBusca({ q, fonte, limite = 30 } = {}) {
  if (fonte !== ARQUIVOS) {
    const consulta = consultaDaBusca({ q, fonte, limite });
    return consulta && `/api/v1/busca?${consulta}`;
  }
  const termo = String(q ?? "").trim().split(/\s+/).join(" ");
  if (termo.length < 2) return null;
  return `/api/v1/busca/arquivos?${new URLSearchParams({ q: termo.slice(0, 200), limite: String(limite) })}`;
}

/** CAB-17: textarea (um item por linha, "- " opcional) → itens; mesmos limites do servidor. */
export const CHECKLIST_ITENS_MAX = 25;
export const CHECKLIST_ITEM_MAX = 160;
export const NOME_CHECKLIST = /^[a-z0-9][a-z0-9-]{0,29}$/;
export function itensDoTexto(texto) {
  const itens = String(texto ?? "")
    .split("\n")
    .map((l) => l.replace(/^\s*[-*•]\s*/, "").trim())
    .filter(Boolean);
  const erros = [];
  if (itens.length > CHECKLIST_ITENS_MAX) erros.push(`No máximo ${CHECKLIST_ITENS_MAX} itens.`);
  if (itens.some((i) => i.length > CHECKLIST_ITEM_MAX)) erros.push(`Cada item com até ${CHECKLIST_ITEM_MAX} caracteres.`);
  return { itens, erros };
}

/** Lista nova ou editada dentro das checklists, sem mexer nas outras. Lista vazia = apagar. */
export function comChecklist(checklists, nome, itens) {
  const novas = { ...(checklists ?? {}) };
  if (itens.length) novas[nome] = itens;
  else delete novas[nome];
  return novas;
}

/** "3/5" e se acabou. `marcados` é um Set de índices. */
export function progressoChecklist(itens, marcados) {
  const feitos = itens.filter((_, i) => marcados.has(i)).length;
  return { texto: `${feitos}/${itens.length}`, completo: itens.length > 0 && feitos === itens.length };
}

/** "a, B  c,a" → ["a", "b", "c"]; avisa o que não é uma tag válida. */
export function tagsDoTexto(texto) {
  const tags = [];
  const invalidas = [];
  for (const parte of String(texto ?? "").toLowerCase().split(/[,\s]+/)) {
    if (!parte) continue;
    if (!TAG.test(parte)) invalidas.push(parte);
    else if (!tags.includes(parte)) tags.push(parte);
  }
  const erros = invalidas.length ? [`Tag inválida: ${invalidas.join(", ")} (minúsculas, números e hífen, até 24).`] : [];
  if (tags.length > TAGS_MAX) erros.push(`No máximo ${TAGS_MAX} tags.`);
  return { tags: tags.slice(0, TAGS_MAX), erros };
}

/** Confere o formulário de nota nova. Sempre nasce sem "usar como contexto" (R11: é um passo à parte). */
export function pedidoDeNota({ titulo, texto, tags, escopo = "global", alvo }) {
  const erros = [];
  const t = String(titulo ?? "").trim();
  if (!t) erros.push("Dê um título à nota.");
  if (t.length > 200) erros.push("Título com no máximo 200 caracteres.");
  const corpo = String(texto ?? "");
  if (corpo.length > 4000) erros.push("Texto com no máximo 4000 caracteres.");
  const tg = tagsDoTexto(tags);
  erros.push(...tg.erros);
  const pedido = { titulo: t, texto: corpo, tags: tg.tags, escopo, contexto: false };
  if (escopo !== "global") {
    const a = String(alvo ?? "").trim();
    if (!a) erros.push(escopo === "agente" ? "Diga qual agente." : "Diga qual projeto.");
    else pedido.alvo = a.slice(0, 40);
  }
  return { erros, pedido };
}

/** Notas em grupos: sugestões de agente esperando você primeiro (R11: só o Daniel promove). */
export function gruposDeNotas(notas) {
  const lista = notas ?? [];
  return {
    sugeridas: lista.filter((n) => n.estado === "sugerida"),
    ativas: lista.filter((n) => n.estado === "ativa"),
  };
}

/** Confere uma regra nova. Só existem "perguntar" e "negar" (R2): nada aprova sozinho. */
export function pedidoDeRegra({ efeito, casamento = "contem", padrao, motivo, ferramenta, agente }) {
  const erros = [];
  if (efeito !== "perguntar" && efeito !== "negar") erros.push("O efeito é perguntar ou negar.");
  if (!["contem", "comeca", "regex"].includes(casamento)) erros.push("Casamento inválido.");
  const p = String(padrao ?? "").trim();
  const m = String(motivo ?? "").trim();
  if (!p) erros.push("Escreva o padrão.");
  if (!m) erros.push("Escreva o motivo (o agente recebe esse texto quando a regra nega).");
  if (casamento === "regex" && p) {
    try {
      new RegExp(p);
    } catch {
      erros.push("A expressão regular não é válida.");
    }
  }
  const pedido = { efeito, casamento, padrao: p.slice(0, 200), motivo: m.slice(0, 300) };
  if (ferramenta && String(ferramenta).trim()) pedido.ferramenta = String(ferramenta).trim().slice(0, 64);
  if (agente && String(agente).trim()) pedido.agente = String(agente).trim().slice(0, 40);
  return { erros, pedido };
}

const STATUS = { aprovada: "aprovou", negada: "negou", expirada: "deixou expirar" };

/** "Em 12/11 você negou (doc-fix): motivo" — só exibição, um precedente nunca decide. */
export function frasePrecedente(p) {
  const d = new Date(p.em);
  const dia = Number.isNaN(d.getTime()) ? "?" : `${String(d.getUTCDate()).padStart(2, "0")}/${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
  const verbo = STATUS[p.status] ?? p.status;
  return `Em ${dia} você ${verbo} (${p.agente})${p.resposta ? `: ${p.resposta}` : ""}`;
}
