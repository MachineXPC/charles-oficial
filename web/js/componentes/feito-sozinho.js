// "Feito sozinho": o que o modo Missão (autônomo) aprovou sem perguntar — só leitura, por regra
// determinística (R2). Serve para o Daniel conferir por exceção que nada além disso passou.
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { feitasSozinho } from "./missoes/regras.js";

export default {
  id: "feito-sozinho",
  titulo: "Feito sozinho (só leitura)",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "feito-sozinho", titulo: this.titulo, popout: false });
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let r;
      try {
        r = await api("/api/v1/agentes/decisoes?resolvidas=100");
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      const lista = feitasSozinho(r.resolvidas);
      m.meta.textContent = String(lista.length);
      m.corpo.replaceChildren(
        lista.length
          ? h("ol", { class: "feed" }, lista.map((d) => h("li", {}, h("span", { class: "who", text: d.agente }), h("span", { class: "what", text: d.resumo, title: d.resumo }), h("span", { class: "meta", text: ago(d.resolvida_em) }))))
          : vazio("Nada aprovado sozinho. No Missão, só leitura é aprovada sem você."),
      );
    };
    store.on("me", desenhar);
    store.on("sse:decisoes", desenhar);
    return m.sec;
  },
};
