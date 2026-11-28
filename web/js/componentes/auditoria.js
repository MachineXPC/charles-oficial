// NUC-05: consulta da auditoria (quem, quando, o quê; já sem segredos) com filtros e páginas, e
// NUC-09: conferir a cadeia de hash da caixa-preta e exportá-la (.jsonl). Só com o painel
// desbloqueado: bloqueado, o servidor recusa e a tela mostra o véu.
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { consultaDaAuditoria, fraseVerificacao } from "./auditoria/regras.js";
import { botao } from "./revisao/base.js";

export default {
  id: "auditoria",
  titulo: "Auditoria e caixa-preta",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const evento = h("select", { class: "input", "aria-label": "Tipo de evento" }, h("option", { value: "", text: "todos os eventos" }));
    const texto = h("input", { class: "input", maxlength: "100", placeholder: "texto no detalhe", "aria-label": "Texto" });
    const desde = h("input", { class: "input", type: "date", "aria-label": "Desde" });
    const ate = h("input", { class: "input", type: "date", "aria-label": "Até" });
    const corpo = h("tbody");
    const tabela = h("table", { class: "tabela" }, h("thead", {}, h("tr", {}, ["#", "quando", "evento", "IP", "detalhe"].map((c) => h("th", { text: c })))), corpo);
    const verificacao = h("p", { class: "muted", "aria-live": "polite" });
    let proxima = null;

    const linha = (l) => h("tr", {}, h("td", { text: l.id }), h("td", {}, h("time", { datetime: l.em, text: new Date(l.em).toLocaleString("pt-BR") })), h("td", { text: l.evento }), h("td", { text: l.ip ?? "" }), h("td", { text: l.detalhe ?? "" }));
    const filtros = () => ({ evento: evento.value, texto: texto.value, desde: desde.value, ate: ate.value });

    const buscar = async (continuar = false) => {
      const r = await api(`/api/v1/auditoria?${consultaDaAuditoria({ ...filtros(), antes_de: continuar ? proxima : null })}`);
      if (!continuar) corpo.replaceChildren();
      corpo.append(...r.linhas.map(linha));
      proxima = r.antes_de;
      mais.hidden = proxima === null;
      m.meta.textContent = `${corpo.children.length} linha(s)`;
      if (!corpo.children.length) msg.textContent = "Nada com esses filtros.";
    };
    const filtrar = botao("Filtrar", msg, () => buscar(false), { classe: "btn btn--primary" });
    const mais = botao("Mais antigas", msg, () => buscar(true));
    mais.hidden = true;
    const conferir = botao("Conferir a cadeia", verificacao, async () => {
      verificacao.textContent = fraseVerificacao(await api("/api/v1/caixa-preta/verificar"));
    });
    const exportar = h("a", { class: "btn btn--ghost", href: "/api/v1/caixa-preta/exportar", download: "charles-caixa-preta.jsonl", text: "Exportar (.jsonl)" });

    const conteudo = h(
      "div",
      {},
      h("div", { class: "passos__acoes", role: "search" }, evento, texto, desde, ate, filtrar),
      msg,
      tabela,
      mais,
      h("h3", { class: "subhead", text: "Caixa-preta (agentes)" }),
      h("p", { class: "muted", text: "Cada registro guarda o hash do anterior: se alguém mexer no banco por fora, a conferência acusa onde." }),
      h("div", { class: "passos__acoes" }, conferir, exportar),
      verificacao,
    );

    store.on("me", async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      m.corpo.replaceChildren(conteudo);
      try {
        const { eventos } = await api("/api/v1/auditoria/eventos");
        evento.replaceChildren(h("option", { value: "", text: "todos os eventos" }), ...eventos.map((e) => h("option", { value: e, text: e })));
        await buscar(false);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
      }
    });
    return m.sec;
  },
};
