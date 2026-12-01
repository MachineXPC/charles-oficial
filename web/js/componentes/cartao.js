// CAB-04: cartão de pedido — intenção, comando, arquivos, risco e porquê, "se negar…" e precedentes
// da decisão mais antiga do agente da Cabine. Só mostra: aprovar e negar continuam na fila (com PIN).
import { h } from "../dom.js";
import { RISCOS, chip, moldura, vazio, veuBloqueado } from "../ui.js";
import { buscar, enc } from "./revisao/base.js";
import { agenteDaCabine, decisaoDoCartao } from "./revisao/regras.js";
import { selecionado, aoMudar } from "../shell/selecao.js";

function linha(rotulo, ...conteudo) {
  return h("div", { class: "cartao__linha" }, h("dt", { text: rotulo }), h("dd", {}, ...conteudo));
}

export default {
  id: "cartao-pedido",
  titulo: "Cartão de pedido",
  fontes: ["agentes", "decisoes"],
  montar(store) {
    const m = moldura({ id: "cartao", titulo: this.titulo, popout: false });
    let mostrando = null;
    const desenhar = async () => {
      if (store.bloqueada) {
        mostrando = null;
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      const agente = agenteDaCabine(selecionado("agente"), store.dados.agentes?.agentes);
      const d = decisaoDoCartao(store.dados.decisoes?.pendentes, agente);
      if (!d) {
        mostrando = null;
        m.meta.textContent = "";
        m.corpo.replaceChildren(vazio("Nada esperando você."));
        return;
      }
      if (d.id === mostrando) return;
      mostrando = d.id;
      const c = await buscar(`/api/v1/agentes/decisoes/${enc(d.id)}/cartao`, m.corpo);
      if (!c) return;
      const r = RISCOS[c.risco] ?? RISCOS.normal;
      m.meta.textContent = `${c.agente} · #${c.decisao}`;
      m.corpo.replaceChildren(
        h(
          "dl",
          { class: "cartao" },
          linha("Intenção", c.intencao ?? "o agente não informou um plano"),
          linha("Pedido", c.resumo),
          c.comando ? linha("Comando", h("code", { text: c.comando })) : null,
          c.arquivos.length
            ? linha(c.arquivos_estimados ? "Arquivos (estimativa)" : "Arquivo", h("ul", {}, c.arquivos.map((a) => h("li", {}, h("code", { text: a })))))
            : null,
          linha("Risco", chip(r.tom, r.texto), " ", c.por_que_risco),
          linha("Se negar", c.se_negar),
          linha(
            "Da última vez",
            c.precedentes.length
              ? h("ul", {}, c.precedentes.slice(0, 3).map((p) => h("li", { text: `${p.status} por você (${p.agente})${p.resposta ? `: ${p.resposta}` : ""}` })))
              : "sem precedentes",
          ),
        ),
        h("p", { class: "muted", text: "Aprovar ou negar: na fila “Esperando você” (pede PIN)." }),
      );
    };
    store.on("decisoes", desenhar);
    store.on("agentes", desenhar);
    store.on("me", desenhar);
    aoMudar(() => {
      mostrando = null;
      desenhar();
    });
    return m.sec;
  },
};
