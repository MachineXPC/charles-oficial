// MIS-16: placar — só dados reais. Missões (linha do tempo dos últimos 30 dias: entregues,
// canceladas/revertidas, ajustes = retrabalho, pausas automáticas, mediana até entregar) e uso por
// agente (ações, permissões, minutos ativos, da caixa-preta; tokens "n/d", porque o hook não os dá).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { linhasDoPlacar, usoPorAgente } from "./missoes/regras.js";

export default {
  id: "placar",
  titulo: "Placar",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let p;
      let uso;
      try {
        [p, uso] = await Promise.all([api("/api/v1/missoes/placar?dias=30"), api("/api/v1/agentes/uso?dias=7")]);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = "missões: 30 dias · agentes: 7 dias";
      const tabela = (cab, linhas) => h("table", { class: "tabela" }, h("thead", {}, h("tr", {}, cab.map((c) => h("th", { text: c })))), h("tbody", {}, linhas.map((l) => h("tr", {}, l.map((c) => h("td", { text: c }))))));
      const agentes = usoPorAgente(uso.dias);
      m.corpo.replaceChildren(
        h("dl", { class: "cartao", "data-placar": "missoes" }, ...linhasDoPlacar(p).map(([k, v]) => h("div", { class: "cartao__linha" }, h("dt", { text: k }), h("dd", { text: v })))),
        h("h3", { class: "subhead", text: "Agentes" }),
        agentes.length ? tabela(["agente", "ações", "permissões", "min ativo", "tokens"], agentes) : vazio("Nenhum agente trabalhou nos últimos 7 dias."),
      );
    };
    store.on("me", desenhar);
    store.on("sse:missoes", desenhar);
    return m.sec;
  },
};
