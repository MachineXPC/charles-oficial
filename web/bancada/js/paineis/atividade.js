// Atividade: o que cada agente fez, mais recente primeiro (fica só na memória do Core).
import { h } from "../../../js/dom.js";
import { hhmm } from "../../../js/format.js";
import { insignia, moldura, vazio, veuBloqueado } from "../ui.js";

const CLASSE = { acao_falhou: "falhou", negada: "negada", permissao: "permissao", pergunta: "pergunta" };

export default {
  id: "atividade",
  titulo: "Atividade",
  fontes: ["atividade"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: opcoes.popout });
    store.on("atividade", (data) => {
      if (data === null || store.bloqueada) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      m.meta.textContent = data.itens.length ? "ao vivo · some ao reiniciar o Core" : "";
      m.corpo.replaceChildren(
        data.itens.length
          ? h(
              "ol",
              { class: "feed", "aria-live": "off" },
              data.itens.map((a) =>
                h(
                  "li",
                  {},
                  h("time", { datetime: a.em, text: hhmm(new Date(a.em)) }),
                  insignia(a.agente, true),
                  h("span", { class: "who", text: a.agente }),
                  h("span", { class: `what${CLASSE[a.tipo] ? ` what--${CLASSE[a.tipo]}` : ""}`, text: a.texto, title: a.texto }),
                ),
              ),
            )
          : vazio("Sem atividade desde que o Core iniciou."),
      );
    });
    return m.sec;
  },
};
