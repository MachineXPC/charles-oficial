// OFI-13: snippets e favoritos do Daniel (comandos, trechos). Ficam nas preferências (todas as janelas).
// O painel só COPIA para a área de transferência: nada roda sozinho, nada vai a agente. O servidor
// recusa snippet com cara de segredo (o banco e a tela não são cofre).
import { h } from "../dom.js";
import { gravar } from "../shell/preferencias.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { comSnippet, filtrarSnippets, semSnippet } from "./oficina/regras.js";
import { botao } from "./revisao/base.js";

export default {
  id: "snippets",
  titulo: "Snippets e favoritos",
  fontes: ["preferencias"],
  montar(store) {
    const m = moldura({ id: "snippets", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const filtro = h("input", { class: "input", type: "search", placeholder: "filtrar…", "aria-label": "Filtrar snippets" });
    const lista = h("ul", { class: "rlist" });
    const titulo = h("input", { class: "input", maxlength: "60", placeholder: "título", "aria-label": "Título do snippet" });
    const texto = h("textarea", { class: "input mono", rows: "3", maxlength: "1000", placeholder: "comando ou trecho", "aria-label": "Texto do snippet" });
    const todos = () => store.dados.preferencias?.snippets ?? [];

    const linha = (s) => {
      const copiar = botao("Copiar", msg, async () => {
        await navigator.clipboard.writeText(s.texto);
        msg.textContent = `“${s.titulo}” copiado.`;
      });
      const apagar = botao("Apagar", msg, async () => {
        if (!window.confirm(`Apagar o snippet “${s.titulo}”?`)) return;
        await gravar("snippets", semSnippet(todos(), s.titulo));
      });
      return h("li", {}, h("div", { class: "row" }, h("strong", { text: s.titulo }), copiar, apagar), h("pre", { class: "mono", text: s.texto }));
    };

    const pintarLista = () => {
      const achados = filtrarSnippets(todos(), filtro.value);
      m.meta.textContent = `${todos().length}`;
      lista.replaceChildren(...(achados.length ? achados.map(linha) : [vazio(todos().length ? "Nada com esse filtro." : "Nenhum snippet ainda.")]));
    };
    filtro.addEventListener("input", pintarLista);

    const salvar = botao("Guardar", msg, async () => {
      const { lista: nova, erros } = comSnippet(todos(), { titulo: titulo.value, texto: texto.value });
      if (erros.length) throw new Error(erros.join(" "));
      await gravar("snippets", nova);
      titulo.value = "";
      texto.value = "";
      msg.textContent = "Guardado.";
    }, { classe: "btn" });

    const form = h("div", { class: "stack" }, titulo, texto, salvar);
    const desenhar = () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!m.corpo.contains(lista)) m.corpo.replaceChildren(filtro, lista, form, msg);
      pintarLista();
    };
    store.on("me", desenhar);
    store.on("preferencias", desenhar);
    desenhar();
    return m.sec;
  },
};
