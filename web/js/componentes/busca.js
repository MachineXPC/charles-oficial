// NUC-11: busca universal (FTS5 no servidor) sobre decisões, mensagens, caixa-preta, notas, missões
// e — só para a sessão do painel — auditoria. Tudo já vem sanitizado; o destaque vira <mark> por
// nó de texto (nunca HTML do servidor).
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { chip, moldura, vazio, veuBloqueado } from "../ui.js";
import { FONTES, consultaDaBusca } from "./conhecimento/regras.js";

function achado(r) {
  return h(
    "li",
    { class: "achado" },
    h(
      "div",
      { class: "achado__cabeca" },
      chip("n", FONTES[r.fonte] ?? r.fonte),
      h("strong", { text: r.titulo }),
      r.agente ? h("span", { class: "meta", text: r.agente }) : null,
      h("time", { class: "meta", datetime: r.em, text: ago(r.em) }),
    ),
    r.trechos.length ? h("p", { class: "achado__trecho" }, r.trechos.map((t) => (t.destaque ? h("mark", { text: t.texto }) : t.texto))) : null,
  );
}

export default {
  id: "busca",
  titulo: "Busca universal",
  fontes: [],
  montar(store, { variante } = {}) {
    const m = moldura({ id: "busca", titulo: this.titulo, popout: false });
    const limite = variante === "P" ? 10 : 30;
    const q = h("input", { class: "input", type: "search", placeholder: "buscar…", maxlength: "200", "aria-label": "Buscar" });
    const fonte = h(
      "select",
      { class: "input", "aria-label": "Fonte" },
      h("option", { value: "", text: "tudo" }),
      Object.entries(FONTES).map(([v, t]) => h("option", { value: v, text: t })),
    );
    const resultado = h("div", { "aria-live": "polite" });
    const form = h("form", { class: "busca__form", role: "search" }, q, fonte, h("button", { class: "btn btn--ghost", type: "submit", text: "Buscar" }));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const consulta = consultaDaBusca({ q: q.value, fonte: fonte.value, limite });
      if (!consulta) {
        resultado.replaceChildren(vazio("Digite o que procurar."));
        return;
      }
      resultado.replaceChildren(h("p", { class: "muted", text: "Buscando…" }));
      try {
        const r = await api(`/api/v1/busca?${consulta}`);
        m.meta.textContent = `${r.resultados.length} achados`;
        resultado.replaceChildren(r.resultados.length ? h("ol", { class: "achados" }, r.resultados.map(achado)) : vazio("Nada encontrado."));
      } catch (err) {
        resultado.replaceChildren(vazio(err.message));
      }
    });
    const pintar = () => {
      if (store.bloqueada) {
        m.meta.textContent = "";
        resultado.replaceChildren();
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!m.corpo.contains(form)) m.corpo.replaceChildren(form, resultado, h("p", { class: "muted", text: "Arquivos do repositório ainda não entram na busca." }));
    };
    store.on("me", pintar);
    pintar();
    return m.sec;
  },
};
