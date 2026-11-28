// MIS-07: resumo da manhã — o que andou desde a última vez que você olhou (guardado nas preferências,
// vale em todas as janelas). "Marcar como visto" zera o ponto de partida.
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { gravar } from "../shell/preferencias.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { selecionarMissao } from "./missoes/base.js";
import { rotuloEstado } from "./missoes/regras.js";
import { botao } from "./revisao/base.js";

const item = (x, texto) =>
  h("li", {}, h("button", { class: "btn btn--ghost", type: "button", text: `#${x.id} ${x.titulo}`, on: { click: () => selecionarMissao(x.id) } }), " ", h("span", { class: "muted", text: texto }));

export default {
  id: "resumo-manha",
  titulo: "Resumo da manhã",
  fontes: ["preferencias"],
  montar(store) {
    const m = moldura({ id: "resumo-manha", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      const desde = store.dados.preferencias?.missoes_visto_em;
      let r;
      try {
        r = await api(`/api/v1/missoes/resumo${desde ? `?desde=${encodeURIComponent(desde)}` : ""}`);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = desde ? `desde ${ago(r.desde)}` : "últimas 24 h";
      const visto = botao("Marcar como visto", msg, async () => {
        await gravar("missoes_visto_em", new Date().toISOString());
      });
      m.corpo.replaceChildren(
        h("p", { text: `${r.pedidos_na_fila} pedido(s) na fila · ${r.entregues} entregue(s)` }),
        h("h3", { class: "subhead", text: "Esperando você" }),
        r.esperando_voce.length ? h("ul", { class: "rlist" }, r.esperando_voce.map((x) => item(x, rotuloEstado(x.estado)))) : vazio("Nada."),
        h("h3", { class: "subhead", text: "Pausas automáticas" }),
        r.pausas.length ? h("ul", { class: "rlist" }, r.pausas.map((x) => item(x, x.motivo))) : vazio("Nenhuma."),
        h("h3", { class: "subhead", text: "Andaram" }),
        r.andaram.length ? h("ul", { class: "rlist" }, r.andaram.map((x) => item(x, rotuloEstado(x.estado)))) : vazio("Nenhuma."),
        visto,
        msg,
      );
    };
    store.on("me", desenhar);
    store.on("preferencias", desenhar);
    store.on("sse:missoes", desenhar);
    return m.sec;
  },
};
