// Agenda da Missão: o que o agendador vai rodar e quando — recorrências ligadas (MIS-11: cada vez só
// cria a missão no backlog) e os resumos do Telegram. Só lê; clicar numa recorrência abre a missão.
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { selecionarMissao } from "./missoes/base.js";
import { quandoAgenda } from "./missoes/regras.js";

export default {
  id: "agenda",
  titulo: "Agenda",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let itens;
      try {
        ({ itens } = await api("/api/v1/missoes/agenda"));
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = `${itens.length} agendado(s)`;
      if (!itens.length) {
        m.corpo.replaceChildren(vazio("Nada agendado. Para repetir uma missão, abra-a e use \"Repetir\"."));
        return;
      }
      const agora = new Date();
      m.corpo.replaceChildren(
        h(
          "ol",
          { class: "feed" },
          itens.map((i) =>
            h(
              "li",
              { "data-agenda": i.missao ? `missao-${i.missao}` : i.nome },
              h("time", { datetime: i.proxima, text: quandoAgenda(new Date(i.proxima), agora) }),
              i.missao
                ? h("button", { class: "linklike", type: "button", text: i.nome, on: { click: () => selecionarMissao(i.missao) } })
                : h("span", { text: i.nome }),
              h("span", { class: "muted", text: ` · ${i.horario}` }),
            ),
          ),
        ),
      );
    };
    store.on("me", desenhar);
    store.on("sse:missoes", desenhar);
    return m.sec;
  },
};
