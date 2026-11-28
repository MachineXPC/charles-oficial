// NUC-11: busca universal (FTS5 no servidor) sobre decisões, mensagens, caixa-preta, notas, missões
// e — só para a sessão do painel — auditoria e arquivos dos repositórios (busca literal). Tudo já vem sanitizado; o destaque vira <mark> por
// nó de texto (nunca HTML do servidor).
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { chip, moldura, vazio, veuBloqueado } from "../ui.js";
import { ARQUIVOS, FONTES, rotaDaBusca } from "./conhecimento/regras.js";

const pedacos = (trechos) => trechos.map((t) => (t.destaque ? h("mark", { text: t.texto }) : t.texto));

function achadoArquivo(a) {
  return h(
    "li",
    { class: "achado" },
    h("div", { class: "achado__cabeca" }, chip("n", "arquivo"), h("strong", { class: "mono", text: `${a.caminho}:${a.linha}` }), h("span", { class: "meta", text: a.raiz })),
    a.trechos.length ? h("p", { class: "achado__trecho mono" }, pedacos(a.trechos)) : null,
  );
}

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
    r.trechos.length ? h("p", { class: "achado__trecho" }, pedacos(r.trechos)) : null,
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
      h("option", { value: ARQUIVOS, text: "arquivos" }),
    );
    const resultado = h("div", { "aria-live": "polite" });
    const form = h("form", { class: "busca__form", role: "search" }, q, fonte, h("button", { class: "btn btn--ghost", type: "submit", text: "Buscar" }));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const arquivos = fonte.value === ARQUIVOS;
      const rota = rotaDaBusca({ q: q.value, fonte: fonte.value, limite });
      if (!rota) {
        resultado.replaceChildren(vazio(arquivos ? "Digite pelo menos 2 caracteres." : "Digite o que procurar."));
        return;
      }
      resultado.replaceChildren(h("p", { class: "muted", text: "Buscando…" }));
      try {
        const r = await api(rota);
        m.meta.textContent = `${r.resultados.length} achados`;
        const montarAchado = arquivos ? achadoArquivo : achado;
        resultado.replaceChildren(r.resultados.length ? h("ol", { class: "achados" }, r.resultados.map(montarAchado)) : vazio("Nada encontrado."));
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
      if (!m.corpo.contains(form)) m.corpo.replaceChildren(form, resultado, h("p", { class: "muted", text: "“arquivos” procura o texto exato nos repositórios configurados (sem ocultos nem arquivos de segredo)." }));
    };
    store.on("me", pintar);
    pintar();
    return m.sec;
  },
};
