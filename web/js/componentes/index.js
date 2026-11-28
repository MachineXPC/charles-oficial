// Fábrica de componentes para o motor de layout. Os painéis da V2 entram como estão (mesma API,
// mesmos testes); o que ainda não existe aparece como um aviso honesto com a etapa prevista.
import { h } from "../dom.js";
import agentes from "../paineis/agentes.js";
import atividade from "../paineis/atividade.js";
import chat from "../paineis/chat.js";
import cluster from "../paineis/cluster.js";
import decisoes from "../paineis/decisoes.js";
import globo from "../paineis/globo.js";
import { CATALOGO } from "./catalogo.js";

const DA_V2 = { decisoes, chat, agentes, atividade, cluster3d: cluster, globo };

export function fontesDe(nome) {
  return DA_V2[nome]?.fontes ?? [];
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

/** Monta um componente do catálogo. `variante` (P/M/G ou apresentação) vira data-variante para o CSS. */
export function montarComponente(nome, store, { variante } = {}) {
  const v2 = DA_V2[nome];
  const el = v2 ? v2.montar(store, { popout: true }) : emConstrucao(nome, variante);
  el.dataset.componente = nome;
  if (variante) el.dataset.variante = variante;
  return el;
}
