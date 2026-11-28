// OFI-07: log ao vivo (a caixa-preta) com filtros. A cada aviso de atividade, pede só o que chegou
// depois do último id e junta por cima (até 400 linhas na tela).
import { api } from "../api.js";
import { h } from "../dom.js";
import { hhmm } from "../format.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { consultaDoLog, juntarLog } from "./oficina/regras.js";

const TIPOS = ["acao", "permissao", "pergunta", "aviso", "negada", "acao_falhou"];

export default {
  id: "log",
  titulo: "Log ao vivo",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const agente = h("input", { class: "input", placeholder: "agente", maxlength: "40", "aria-label": "Filtrar por agente" });
    const texto = h("input", { class: "input", placeholder: "texto", maxlength: "100", "aria-label": "Filtrar por texto" });
    const tipos = h("select", { class: "input", "aria-label": "Tipo" }, h("option", { value: "", text: "todos os tipos" }), TIPOS.map((t) => h("option", { value: t, text: t })));
    const lista = h("ol", { class: "feed", "aria-live": "off" });
    let linhas = [];
    let ultimo = 0;
    const filtro = () => ({ agente: agente.value.trim(), tipos: tipos.value ? [tipos.value] : [], texto: texto.value });
    const pintar = () => {
      lista.replaceChildren(
        ...(linhas.length
          ? linhas.map((l) =>
              h("li", {}, h("time", { datetime: l.em, text: hhmm(new Date(l.em)) }), h("span", { class: "who", text: l.agente }), h("span", { class: "meta", text: l.tipo }), h("span", { class: "what", text: l.texto, title: l.texto })),
            )
          : [vazio("Nada com esses filtros.")]),
      );
    };
    const recarregar = async (incremental) => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      try {
        const r = await api(`/api/v1/log?${consultaDoLog({ ...filtro(), depois: incremental ? ultimo : 0 })}`);
        linhas = incremental ? juntarLog(linhas, r.linhas) : r.linhas;
        ultimo = r.ultimo ?? ultimo;
      } catch (err) {
        m.meta.textContent = err.message;
        return;
      }
      m.meta.textContent = `${linhas.length} linhas`;
      if (!m.corpo.contains(lista)) {
        m.corpo.replaceChildren(h("form", { class: "log__filtros", on: { submit: (e) => { e.preventDefault(); recarregar(false); } } }, agente, tipos, texto, h("button", { class: "btn btn--ghost", type: "submit", text: "Filtrar" })), lista);
      }
      pintar();
    };
    store.on("me", () => recarregar(false));
    store.on("sse:atividade", () => recarregar(true));
    return m.sec;
  },
};
