// OFI-12: o banco do Core, só leitura, das tabelas permitidas (tokens, sessões, usuários e TOTP
// nunca aparecem — o servidor nem lista).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";

export default {
  id: "db-leitura",
  titulo: "Banco (somente leitura)",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "banco", titulo: this.titulo, popout: false });
    const area = h("div", {});
    const abrir = async (tabela, pagina = 0) => {
      try {
        const r = await api(`/api/v1/oficina/banco/${encodeURIComponent(tabela)}?pagina=${pagina}`);
        const paginas = Math.max(1, Math.ceil(r.total / 200));
        area.replaceChildren(
          h("p", { class: "muted", text: `${tabela} · ${r.total} linhas · página ${pagina + 1}/${paginas}` }),
          h(
            "div",
            { class: "passos__acoes" },
            pagina > 0 ? h("button", { class: "btn btn--ghost", type: "button", text: "← anterior", on: { click: () => abrir(tabela, pagina - 1) } }) : null,
            pagina + 1 < paginas ? h("button", { class: "btn btn--ghost", type: "button", text: "próxima →", on: { click: () => abrir(tabela, pagina + 1) } }) : null,
          ),
          h(
            "div",
            { class: "tabela__rolagem" },
            h("table", { class: "tabela" }, h("thead", {}, h("tr", {}, r.colunas.map((c) => h("th", { text: c })))), h("tbody", {}, r.linhas.map((l) => h("tr", {}, l.map((v) => h("td", { text: v ?? "—" })))))),
          ),
        );
      } catch (err) {
        area.replaceChildren(vazio(err.message));
      }
    };
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      try {
        const { tabelas } = await api("/api/v1/oficina/banco");
        const sel = h("select", { class: "input", "aria-label": "Tabela" }, h("option", { value: "", text: "escolha uma tabela" }), tabelas.map((t) => h("option", { value: t, text: t })));
        sel.addEventListener("change", () => sel.value && abrir(sel.value));
        m.corpo.replaceChildren(sel, area);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
      }
    };
    store.on("me", desenhar);
    return m.sec;
  },
};
