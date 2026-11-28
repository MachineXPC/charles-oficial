// Fábrica de componentes para o motor de layout. Os painéis da V2 entram como estão (mesma API,
// mesmos testes); o que ainda não existe aparece como um aviso honesto com a etapa prevista.
import { h } from "../dom.js";
import agentes from "../paineis/agentes.js";
import atividade from "../paineis/atividade.js";
import chat from "../paineis/chat.js";
import cluster from "../paineis/cluster.js";
import decisoes from "../paineis/decisoes.js";
import globo from "../paineis/globo.js";
import caixaFerramentas from "./caixa-ferramentas.js";
import cartao from "./cartao.js";
import { CATALOGO } from "./catalogo.js";
import chamarAgente from "./chamar-agente.js";
import checkpoints from "./checkpoints.js";
import consoleApi from "./console-api.js";
import dbLeitura from "./db-leitura.js";
import detalheMissao from "./detalhe-missao.js";
import diff from "./diff.js";
import feitoSozinho from "./feito-sozinho.js";
import git from "./git.js";
import inspetor from "./inspetor.js";
import kanbanMissoes from "./kanban-missoes.js";
import log from "./log.js";
import passos from "./passos.js";
import relatorioEntrega from "./relatorio-entrega.js";
import resumoManha from "./resumo-manha.js";
import verificacoes from "./verificacoes.js";

const DA_V2 = { decisoes, chat, agentes, atividade, cluster3d: cluster, globo };
// V3 (Cabine, etapa 3; Oficina, etapa 4): mesma interface dos painéis da V2 (montar + fontes).
const DA_V3 = {
  diff,
  passos,
  testes: verificacoes,
  checkpoints,
  "cartao-pedido": cartao,
  git,
  log,
  inspetor,
  "db-leitura": dbLeitura,
  "chamar-agente": chamarAgente,
  "caixa-ferramentas": caixaFerramentas,
  "console-api": consoleApi,
  "kanban-missoes": kanbanMissoes,
  "detalhe-missao": detalheMissao,
  "relatorio-entrega": relatorioEntrega,
  "feito-sozinho": feitoSozinho,
  "resumo-manha": resumoManha,
};
const PRONTOS = { ...DA_V2, ...DA_V3 };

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

/** Monta um componente do catálogo. `variante` (P/M/G ou apresentação) vira data-variante para o CSS. */
export function montarComponente(nome, store, { variante } = {}) {
  const pronto = PRONTOS[nome];
  const el = pronto ? pronto.montar(store, { popout: true, variante }) : emConstrucao(nome, variante);
  el.dataset.componente = nome;
  if (variante) el.dataset.variante = variante;
  return el;
}
