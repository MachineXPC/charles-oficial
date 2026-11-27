// "Esperando você": a fila de decisões dos agentes. ETAPA 1 = SOMENTE LEITURA.
// Não há botão Aprovar/Negar aqui de propósito: quem responde ainda é você, no terminal do agente.
// (Aprovar pelo painel chega na etapa 2, atrás do PIN/2FA e nunca no modo vitrine.)
import { h } from "../../../js/dom.js";
import { ago, hhmm } from "../../../js/format.js";
import { RISCOS, chip, insignia, moldura, plural, vazio, veuBloqueado } from "../ui.js";

const STATUS = {
  aprovada: { cls: "ok", texto: "aprovada" },
  negada: { cls: "bad", texto: "negada" },
  expirada: { cls: "dim", texto: "expirou" },
};

function cartao(d) {
  const risco = RISCOS[d.risco] ?? RISCOS.normal;
  const pergunta = d.tipo === "pergunta";
  const oque = pergunta ? "pergunta" : "pede permissão";
  return h(
    "article",
    { class: `dec dec--${d.risco}`, "aria-label": `${d.agente} ${oque}: ${d.resumo}` },
    insignia(d.agente),
    h(
      "div",
      {},
      h("h3", {}, `${d.agente} `, h("em", { text: oque })),
      h("p", { class: "cd", text: pergunta ? d.resumo : d.detalhe || d.resumo }),
      pergunta && d.opcoes.length ? h("div", { class: "opts" }, d.opcoes.map((o) => h("span", { class: "opt", text: o }))) : null,
    ),
    h(
      "div",
      { class: "side" },
      pergunta ? null : chip(risco.tom, risco.texto),
      h("time", { class: "age", datetime: d.criada_em, text: ago(d.criada_em) }),
      h("span", { class: "how", text: "responda no terminal" }),
    ),
  );
}

function resolvida(d) {
  const st = STATUS[d.status] ?? STATUS.expirada;
  const por = d.resolvida_por && d.status !== "expirada" ? ` no ${d.resolvida_por}` : "";
  return h(
    "li",
    {},
    insignia(d.agente, true),
    h("span", { text: `${d.agente} · ${d.resumo}` }),
    h("span", { class: st.cls, text: `${st.texto}${por} ${d.resolvida_em ? hhmm(new Date(d.resolvida_em)) : ""}` }),
  );
}

export default {
  id: "decisoes",
  titulo: "Esperando você",
  fontes: ["decisoes"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, tom: "a", popout: opcoes.popout });
    m.sec.classList.add("panel--attn");
    m.extra.append(chip("n", "somente leitura", { titulo: "Aprovar/Negar pelo painel chega na etapa 2 (com PIN)" }));
    let ultimo = null;

    const render = () => {
      const data = ultimo;
      if (data === null || store.bloqueada) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!data) return;
      const pend = data.pendentes;
      m.meta.textContent = pend.length ? `${plural(pend.length, "decisão", "decisões")} · a mais antiga ${ago(pend[0].criada_em)}` : "";
      m.header.classList.toggle("ph--a", pend.length > 0);
      m.header.classList.toggle("ph--n", pend.length === 0);
      m.corpo.replaceChildren(
        ...(pend.length ? pend.map(cartao) : [vazio("Nenhum agente esperando você.")]),
        data.resolvidas.length ? h("h3", { class: "subhead", text: "Resolvidas há pouco" }) : null,
        data.resolvidas.length ? h("ul", { class: "rlist" }, data.resolvidas.map(resolvida)) : null,
      );
    };
    store.on("decisoes", (d) => {
      ultimo = d;
      render();
    });
    store.on("tick", render);
    store.on("me", render);
    return m.sec;
  },
};
