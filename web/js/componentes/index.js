// Fábrica de componentes para o motor de layout. Os painéis da V2 entram como estão (mesma API,
// mesmos testes); o que ainda não existe aparece como um aviso honesto com a etapa prevista.
//
// R12 (peso do front): nada é importado de antemão. `carregar(nomes)` busca, por import() dinâmico,
// só os componentes do manifesto ativo; depois `montarComponente` (síncrono, usado pelo motor) acha
// o módulo já carregado. Um sistema não paga o JavaScript dos outros.
import { h } from "../dom.js";
import { CATALOGO } from "./catalogo.js";

export const CARREGADORES = {
  // da V2
  decisoes: () => import("../paineis/decisoes.js"),
  chat: () => import("../paineis/chat.js"),
  agentes: () => import("../paineis/agentes.js"),
  atividade: () => import("../paineis/atividade.js"),
  cluster3d: () => import("../paineis/cluster.js"),
  globo: () => import("../paineis/globo.js"),
  // V3: Cabine (etapa 3), Oficina (4), Missão (5) — mesma interface (montar + fontes)
  diff: () => import("./diff.js"),
  passos: () => import("./passos.js"),
  testes: () => import("./verificacoes.js"),
  checkpoints: () => import("./checkpoints.js"),
  "cartao-pedido": () => import("./cartao.js"),
  git: () => import("./git.js"),
  log: () => import("./log.js"),
  inspetor: () => import("./inspetor.js"),
  "db-leitura": () => import("./db-leitura.js"),
  "chamar-agente": () => import("./chamar-agente.js"),
  "caixa-ferramentas": () => import("./caixa-ferramentas.js"),
  "console-api": () => import("./console-api.js"),
  "kanban-missoes": () => import("./kanban-missoes.js"),
  "detalhe-missao": () => import("./detalhe-missao.js"),
  "relatorio-entrega": () => import("./relatorio-entrega.js"),
  "feito-sozinho": () => import("./feito-sozinho.js"),
  "resumo-manha": () => import("./resumo-manha.js"),
  plano: () => import("./plano.js"),
  busca: () => import("./busca.js"),
  notas: () => import("./notas.js"),
  precedentes: () => import("./precedentes.js"),
  checklist: () => import("./checklist.js"),
  snippets: () => import("./snippets.js"),
  macros: () => import("./macros.js"),
  editor: () => import("./editor.js"),
  terminal: () => import("./terminal.js"),
  tarefas: () => import("./tarefas.js"),
  sondas: () => import("./sondas.js"),
  alertas: () => import("./alertas.js"),
  auditoria: () => import("./auditoria.js"),
  "radar-faixa": () => import("./radar-faixa.js"),
  agenda: () => import("./agenda.js"),
  placar: () => import("./placar.js"),
  "arvore-marcada": () => import("./arvore-marcada.js"),
  gantt: () => import("./gantt.js"),
  grafo: () => import("./grafo.js"),
  "grafo-codigo": () => import("./grafo-codigo.js"),
};

const PRONTOS = {};

/** Carrega (uma vez) os componentes pedidos. Os que ainda não existem viram "em construção". */
export async function carregar(nomes) {
  const faltam = [...new Set(nomes)].filter((n) => CARREGADORES[n] && !PRONTOS[n]);
  const mods = await Promise.all(faltam.map((n) => CARREGADORES[n]()));
  faltam.forEach((n, i) => (PRONTOS[n] = mods[i].default));
}

export function fontesDe(nome) {
  return PRONTOS[nome]?.fontes ?? [];
}

function emConstrucao(nome, variante) {
  const c = CATALOGO[nome];
  return h(
    "section",
    { class: "panel v3-futuro", "data-componente": nome, "aria-label": c.titulo },
    h("header", { class: "ph" }, h("h2", { text: c.titulo }), variante ? h("span", { class: "meta", text: variante }) : null),
    h("div", { class: "pbody" }, h("p", { class: "empty", text: `Em construção: chega na etapa ${c.etapa} do Charles 3.0.` })),
  );
}

/** Monta um componente do catálogo. `variante` (P/M/G ou apresentação) vira data-variante para o CSS.
 * Precisa de `carregar` antes (o motor monta de forma síncrona). */
export function montarComponente(nome, store, { variante } = {}) {
  const pronto = PRONTOS[nome];
  if (!pronto && CARREGADORES[nome]) throw new Error(`componente '${nome}' não foi carregado antes de montar`);
  const el = pronto ? pronto.montar(store, { popout: true, variante }) : emConstrucao(nome, variante);
  el.dataset.componente = nome;
  if (variante) el.dataset.variante = variante;
  return el;
}
