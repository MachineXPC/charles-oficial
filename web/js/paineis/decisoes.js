// "Esperando você": a fila de decisões dos agentes.
// Etapa 2: você decide aqui (com PIN a cada decisão) ou no terminal do agente — o primeiro vence.
// Os botões só aparecem para a sessão do painel desbloqueada (nunca no modo vitrine, nunca token).
import { api } from "../api.js";
import { confirmarComPin } from "../decidir.js";
import { DICA_TECLAS, ehCampo, teclaDaFila } from "../decisoes-teclas.js";
import { h } from "../dom.js";
import { ago, hhmm } from "../format.js";
import { RISCOS, chip, insignia, moldura, plural, vazio, veuBloqueado } from "../ui.js";

const STATUS = {
  aprovada: { cls: "ok", texto: "aprovada" },
  negada: { cls: "bad", texto: "negada" },
  expirada: { cls: "dim", texto: "expirou" },
};

function decidir(store, d, escolha, resposta) {
  const pergunta = d.tipo === "pergunta";
  const irreversivel = d.risco === "irreversivel";
  const titulos = {
    aprovar: `Aprovar o pedido de ${d.agente}?`,
    negar: pergunta ? `Dispensar a pergunta de ${d.agente}?` : `Negar o pedido de ${d.agente}?`,
    responder: `Responder a ${d.agente}`,
  };
  confirmarComPin({
    titulo: titulos[escolha],
    detalhe: pergunta ? d.resumo : d.detalhe || d.resumo,
    aviso:
      escolha === "aprovar" && irreversivel
        ? "Atenção: este comando é IRREVERSÍVEL. Confira o que ele faz antes de aprovar."
        : escolha === "negar" && !pergunta
          ? "O agente recebe a negativa e segue sem executar."
          : "",
    perigo: escolha === "aprovar" && irreversivel,
    pedirResposta: escolha === "responder",
    resposta,
    temPin: Boolean(store.me?.has_pin),
    botao: { aprovar: "Aprovar", negar: pergunta ? "Dispensar" : "Negar", responder: "Responder" }[escolha],
    executar: async (segredo, texto) => {
      await api(`/api/v1/agentes/decisoes/${d.id}/decidir`, {
        method: "POST",
        body: { escolha, segredo, resposta: escolha === "responder" ? texto : null },
      });
      store.agendar("decisoes", 0);
      store.agendar("agentes", 0);
    },
  });
}

function acoes(store, d) {
  const b = (texto, cls, fn) => h("button", { class: `btn btn--small ${cls}`, type: "button", text: texto, on: { click: fn } });
  if (d.tipo === "pergunta") {
    return h(
      "div",
      { class: "dec__acoes" },
      ...d.opcoes.map((o) => b(o, "btn--opcao", () => decidir(store, d, "responder", o))),
      b("Outra resposta…", "", () => decidir(store, d, "responder", "")),
      b("Dispensar", "btn--ghost", () => decidir(store, d, "negar")),
    );
  }
  return h(
    "div",
    { class: "dec__acoes" },
    b("Negar", "btn--negar", () => decidir(store, d, "negar")),
    b("Aprovar", d.risco === "irreversivel" ? "btn--perigo" : "btn--primary", () => decidir(store, d, "aprovar")),
  );
}

function cartao(store, d, podeDecidir) {
  const risco = RISCOS[d.risco] ?? RISCOS.normal;
  const pergunta = d.tipo === "pergunta";
  const oque = pergunta ? "pergunta" : "pede permissão";
  return h(
    "article",
    { class: `dec dec--${d.risco}`, "aria-label": `${d.agente} ${oque}: ${d.resumo}`, "data-decisao": d.id },
    insignia(d.agente),
    h(
      "div",
      {},
      h("h3", {}, `${d.agente} `, h("em", { text: oque })),
      h("p", { class: "cd", text: pergunta ? d.resumo : d.detalhe || d.resumo }),
      pergunta && d.opcoes.length && !podeDecidir
        ? h("div", { class: "opts" }, d.opcoes.map((o) => h("span", { class: "opt", text: o })))
        : null,
      podeDecidir ? acoes(store, d) : null,
    ),
    h(
      "div",
      { class: "side" },
      pergunta ? null : chip(risco.tom, risco.texto),
      h("time", { class: "age", datetime: d.criada_em, text: ago(d.criada_em) }),
      podeDecidir ? null : h("span", { class: "how", text: "responda no terminal" }),
    ),
  );
}

function resolvida(d) {
  const st = STATUS[d.status] ?? STATUS.expirada;
  const por = d.resolvida_por && d.status !== "expirada" ? ` · ${d.resolvida_por}` : "";
  const resp = d.resposta && d.status === "aprovada" ? ` → ${d.resposta}` : "";
  return h(
    "li",
    {},
    insignia(d.agente, true),
    h("span", { text: `${d.agente} · ${d.resumo}${resp}` }),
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
    let ultimo = null;
    let foco = 0; // índice da decisão em destaque para os atalhos (CAB-21)

    const podeDecidir = () => !store.bloqueada && Boolean(store.me?.scopes?.includes("agentes:decide"));

    const destacar = () => {
      const cards = [...m.corpo.querySelectorAll(".dec")];
      foco = Math.min(foco, Math.max(cards.length - 1, 0));
      cards.forEach((c, i) => {
        c.classList.toggle("dec--foco", i === foco);
        c.tabIndex = i === foco ? 0 : -1;
      });
      return cards;
    };
    m.sec.setAttribute("aria-keyshortcuts", "J K A N R E");
    // NUC-31: leitor de tela anuncia quando chega (ou sai) decisão — só a contagem, não cada cartão.
    m.meta.setAttribute("role", "status");
    m.meta.setAttribute("aria-live", "polite");
    m.sec.addEventListener("keydown", (ev) => {
      if (ehCampo(ev.target) || !podeDecidir() || !ultimo) return;
      const pend = ultimo.pendentes;
      const r = teclaDaFila(ev, pend[foco] ?? null, foco, pend.length);
      if (!r) return;
      ev.preventDefault();
      if ("mover" in r) {
        foco = r.mover;
        destacar()[foco]?.focus();
      } else decidir(store, pend[foco], r.escolha, r.resposta);
    });

    const render = () => {
      const data = ultimo;
      if (data === null || store.bloqueada) {
        m.meta.textContent = "";
        m.extra.replaceChildren();
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!data) return;
      const pode = podeDecidir();
      m.extra.replaceChildren(
        pode
          ? chip("g", "PIN em cada decisão", { titulo: `Você decide aqui ou no terminal: o primeiro vence. Teclas: ${DICA_TECLAS}` })
          : chip("n", "somente leitura"),
      );
      const pend = data.pendentes;
      m.meta.textContent = pend.length ? `${plural(pend.length, "decisão", "decisões")} · a mais antiga ${ago(pend[0].criada_em)}` : "";
      m.header.classList.toggle("ph--a", pend.length > 0);
      m.header.classList.toggle("ph--n", pend.length === 0);
      m.corpo.replaceChildren(
        ...(pend.length ? pend.map((d) => cartao(store, d, pode)) : [vazio("Nenhum agente esperando você.")]),
        data.resolvidas.length ? h("h3", { class: "subhead", text: "Resolvidas há pouco" }) : null,
        data.resolvidas.length ? h("ul", { class: "rlist" }, data.resolvidas.map(resolvida)) : null,
      );
      if (pode) destacar();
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
