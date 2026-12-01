// CAB-17: checklists de revisão (segurança, desempenho, acessibilidade…) — modelos editáveis nas
// preferências (valem em todas as janelas). As marcas são só desta janela e deste agente: é um
// lembrete para quem revisa, não um registro (recarregar a página zera). Nada daqui vai a agente.
import { h } from "../dom.js";
import { gravar } from "../shell/preferencias.js";
import { aoMudar, selecionado } from "../shell/selecao.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { NOME_CHECKLIST, comChecklist, itensDoTexto, progressoChecklist } from "./conhecimento/regras.js";
import { botao } from "./revisao/base.js";

const MARCAS = new Map(); // "<agente>:<lista>" → Set de índices

export default {
  id: "checklist",
  titulo: "Checklist de revisão",
  fontes: ["preferencias"],
  montar(store) {
    const m = moldura({ id: "checklist", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    let lista = null;
    let editando = false;

    const listas = () => store.dados.preferencias?.checklists ?? {};
    const chave = () => `${selecionado("agente") ?? "-"}:${lista}`;
    const marcas = () => {
      if (!MARCAS.has(chave())) MARCAS.set(chave(), new Set());
      return MARCAS.get(chave());
    };

    const editor = (itens) => {
      const nome = h("input", { class: "input", value: editando === "nova" ? "" : lista, maxlength: "30", "aria-label": "Nome da checklist", placeholder: "nome-da-lista" });
      if (editando !== "nova") nome.disabled = true;
      const texto = h("textarea", { class: "input mono", rows: "8", "aria-label": "Itens, um por linha" });
      texto.value = editando === "nova" ? "" : itens.join("\n");
      const salvar = botao("Salvar", msg, async () => {
        const alvo = nome.value.trim();
        if (!NOME_CHECKLIST.test(alvo)) throw new Error("Nome: minúsculas, números e '-'.");
        const { itens: novos, erros } = itensDoTexto(texto.value);
        if (erros.length) throw new Error(erros.join(" "));
        await gravar("checklists", comChecklist(listas(), alvo, novos));
        MARCAS.clear();
        lista = novos.length ? alvo : null;
        editando = false;
        desenhar();
      }, { classe: "btn" });
      const cancelar = botao("Cancelar", msg, async () => {
        editando = false;
        desenhar();
      });
      return h("div", { class: "stack" }, nome, texto, h("p", { class: "muted", text: "Um item por linha. Salvar sem itens apaga a lista." }), h("div", { class: "row" }, salvar, cancelar));
    };

    const desenhar = () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      const todas = listas();
      const nomes = Object.keys(todas);
      if (lista === null || !(lista in todas)) lista = nomes[0] ?? null;
      const escolha = h(
        "select",
        { class: "input", "aria-label": "Checklist" },
        nomes.map((n) => h("option", { value: n, text: n, selected: n === lista })),
      );
      escolha.addEventListener("change", () => {
        lista = escolha.value;
        editando = false;
        desenhar();
      });
      const nova = botao("Nova", msg, async () => {
        editando = "nova";
        desenhar();
      });
      const cabeca = h("div", { class: "row" }, nomes.length ? escolha : null, nova);
      if (editando) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(cabeca, editor(todas[lista] ?? []), msg);
        return;
      }
      if (lista === null) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(cabeca, vazio("Nenhuma checklist. Crie uma."), msg);
        return;
      }
      const itens = todas[lista];
      const feitos = marcas();
      const meta = () => {
        const p = progressoChecklist(itens, feitos);
        m.meta.textContent = p.completo ? `${p.texto} ✓` : p.texto;
      };
      const linhas = itens.map((texto, i) => {
        const caixa = h("input", { type: "checkbox", checked: feitos.has(i), "aria-label": texto });
        caixa.addEventListener("change", () => {
          if (caixa.checked) feitos.add(i);
          else feitos.delete(i);
          meta();
        });
        return h("li", {}, h("label", { class: "row" }, caixa, h("span", { text: texto })));
      });
      meta();
      const editar = botao("Editar", msg, async () => {
        editando = "editar";
        desenhar();
      });
      const zerar = botao("Desmarcar tudo", msg, async () => {
        feitos.clear();
        desenhar();
      });
      m.corpo.replaceChildren(cabeca, h("ul", { class: "rlist" }, linhas), h("div", { class: "row" }, editar, zerar), msg);
    };

    store.on("me", desenhar);
    store.on("preferencias", () => !editando && desenhar());
    aoMudar(() => !editando && desenhar());
    desenhar();
    return m.sec;
  },
};
