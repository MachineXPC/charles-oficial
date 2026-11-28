// Missão: linha do tempo (Gantt) — quanto tempo cada missão passou em cada estado, só a partir das
// transições gravadas no servidor (nada é estimado nem previsto: previsão de prazo é MIS-19, ○).
// As barras são posicionadas por variáveis CSS (CSSOM), não por atributo style: a CSP continua
// sem 'unsafe-inline' (R7).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { selecionarMissao } from "./missoes/base.js";
import { barrasGantt, DIAS_GANTT } from "./missoes/regras.js";

export default {
  id: "gantt",
  titulo: "Linha do tempo das missões",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const dias = h(
      "select",
      { class: "input", "aria-label": "Período" },
      DIAS_GANTT.map((d) => h("option", { value: String(d), text: `${d} dias`, selected: d === 14 })),
    );
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let r;
      try {
        r = await api(`/api/v1/missoes/linha-do-tempo?dias=${encodeURIComponent(dias.value)}`);
      } catch (err) {
        m.corpo.replaceChildren(dias, vazio(err.message));
        return;
      }
      const linhas = barrasGantt(r);
      m.meta.textContent = `${linhas.length} missõe${linhas.length === 1 ? "" : "s"} · ${dias.value} dias`;
      const legenda = h(
        "p",
        { class: "gantt__legenda muted" },
        h("span", { class: "gantt__amostra gantt__trecho--g" }), " andando  ",
        h("span", { class: "gantt__amostra gantt__trecho--a" }), " esperando você ou pausada  ",
        h("span", { class: "gantt__amostra gantt__trecho--n" }), " backlog  ",
        h("span", { class: "gantt__amostra gantt__prazo" }), " prazo",
      );
      m.corpo.replaceChildren(
        h("div", { class: "gantt__topo" }, dias, legenda),
        linhas.length
          ? h(
              "ol",
              { class: "gantt", "aria-label": "Missões no período" },
              linhas.map((l) =>
                h(
                  "li",
                  { class: "gantt__linha", "data-missao": String(l.id) },
                  h("button", { class: "linklike gantt__nome", type: "button", text: `#${l.id} ${l.titulo}`, title: l.titulo, on: { click: () => selecionarMissao(l.id) } }),
                  h(
                    "div",
                    { class: "gantt__faixa", role: "img", "aria-label": l.trechos.map((t) => t.titulo).join("; ") || "sem mudança visível" },
                    l.trechos.map((t) => h("span", { class: `gantt__trecho gantt__trecho--${t.tom}`, title: t.titulo, vars: { "--esq": t.esquerda, "--larg": t.largura } })),
                    l.prazo ? h("span", { class: "gantt__prazo", title: "prazo", vars: { "--esq": l.prazo } }) : null,
                  ),
                ),
              ),
            )
          : vazio("Nenhuma missão andou nesse período."),
      );
    };
    dias.addEventListener("change", desenhar);
    store.on("me", desenhar);
    store.on("sse:missoes", desenhar);
    return m.sec;
  },
};
