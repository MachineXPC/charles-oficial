// OFI-19: caixa de ferramentas (JSON, base64, regex, tempo, hash). Roda só no navegador: nada do que
// o Daniel cola aqui sai da máquina dele, nem para o Core.
import { h } from "../dom.js";
import { moldura } from "../ui.js";
import { FERRAMENTAS } from "./ferramentas/regras.js";

export default {
  id: "caixa-ferramentas",
  titulo: "Caixa de ferramentas",
  fontes: [],
  montar() {
    const m = moldura({ id: "ferramentas", titulo: this.titulo, popout: false });
    m.meta.textContent = "local, sem rede";
    const qual = h(
      "select",
      { class: "input", "aria-label": "Ferramenta" },
      Object.entries(FERRAMENTAS).map(([id, f]) => h("option", { value: id, text: f.titulo })),
    );
    const extra = h("input", { class: "input", maxlength: "500", autocomplete: "off", spellcheck: "false" });
    const entrada = h("textarea", { class: "input input--mono", rows: "6", spellcheck: "false", "aria-label": "Entrada" });
    const saida = h("pre", { class: "log", "aria-live": "polite", "aria-label": "Resultado" });
    const ajustar = () => {
      const f = FERRAMENTAS[qual.value];
      extra.hidden = !f.extra;
      extra.placeholder = f.extra ?? "";
      extra.setAttribute("aria-label", f.extra ?? "Parâmetro");
    };
    const rodar = async () => {
      const r = await FERRAMENTAS[qual.value].executar(entrada.value, extra.value);
      saida.textContent = r.ok ? r.saida : r.erro;
      saida.dataset.erro = String(!r.ok);
    };
    qual.addEventListener("change", ajustar);
    ajustar();
    m.corpo.append(
      h(
        "form",
        { class: "form", on: { submit: (e) => { e.preventDefault(); rodar(); } } },
        h("div", { class: "log__filtros" }, qual, extra, h("button", { class: "btn btn--primary", type: "submit", text: "Rodar" })),
        entrada,
      ),
      saida,
    );
    return m.sec;
  },
};
