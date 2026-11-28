// MIS-08 desenhado: grafo das dependências entre missões (pré-requisito à esquerda). Só mostra; criar
// ou tirar dependência continua no detalhe da missão (o servidor recusa ciclo). SVG montado nó a nó
// com textContent — nenhum texto vira HTML. Cores só por classe e tokens (R5).
import { h, svg } from "../dom.js";
import { moldura, vazio } from "../ui.js";
import { seguirMissoes, selecionarMissao } from "./missoes/base.js";
import { GRAFO, layoutGrafo, rotuloEstado } from "./missoes/regras.js";

export default {
  id: "grafo",
  titulo: "Dependências entre missões",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const no = (n, foco) => {
      const rotulo = `Missão #${n.id} ${n.tituloInteiro}, ${rotuloEstado(n.estado)}${n.espera.length ? `, espera ${n.espera.map((x) => `#${x}`).join(", ")}` : ""}`;
      const g = svg(
        "g",
        { class: `grafo__no grafo__no--${n.tom}${n.id === foco ? " is-foco" : ""}`, transform: `translate(${n.x} ${n.y})`, tabindex: 0, role: "button", "aria-label": rotulo, "data-missao": n.id },
        svg("title", {}, rotulo),
        svg("rect", { width: GRAFO.largura, height: GRAFO.altura, rx: 8 }),
        svg("text", { x: 10, y: 18, class: "grafo__titulo" }, `#${n.id} ${n.titulo}`),
        svg("text", { x: 10, y: 35, class: "grafo__estado" }, n.espera.length ? `${rotuloEstado(n.estado)} · espera ${n.espera.map((x) => `#${x}`).join(" ")}` : rotuloEstado(n.estado)),
      );
      const abrir = () => selecionarMissao(n.id);
      g.addEventListener("click", abrir);
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          abrir();
        }
      });
      return g;
    };
    seguirMissoes(store, m.corpo, (lista, foco) => {
      const l = layoutGrafo(lista.missoes, lista.dependencias);
      m.meta.textContent = `${l.nos.length} com dependência${l.soltas ? ` · ${l.soltas} soltas` : ""}`;
      if (!l.nos.length) {
        m.corpo.replaceChildren(vazio("Nenhuma missão depende de outra. Ligue no detalhe da missão, em \"Depende de\"."));
        return;
      }
      m.corpo.replaceChildren(
        h(
          "div",
          { class: "grafo" },
          svg(
            "svg",
            { class: "grafo__svg", width: l.largura, height: l.altura, viewBox: `0 0 ${l.largura} ${l.altura}`, role: "group", "aria-label": "Grafo de dependências" },
            l.ligacoes.map((x) => svg("path", { d: x.d, class: `grafo__ligacao${x.pronta ? " is-pronta" : ""}` })),
            l.nos.map((n) => no(n, foco)),
          ),
        ),
        h("p", { class: "muted", text: "Seta: da missão que precisa ser entregue antes para a que espera. Tracejada = ainda não entregue." }),
        l.cortado ? h("p", { class: "muted", text: `Mostrando só ${GRAFO.max} missões.` }) : null,
      );
    });
    return m.sec;
  },
};
