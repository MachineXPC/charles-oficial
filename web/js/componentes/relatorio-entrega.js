// MIS-04: relatório de entrega da missão em foco — o que mudou, verificações que VOCÊ rodou,
// riscos e como desfazer. Exporta em Markdown (NUC-32).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio } from "../ui.js";
import { seguirMissoes } from "./missoes/base.js";

export default {
  id: "relatorio-entrega",
  titulo: "Relatório de entrega",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "relatorio-entrega", titulo: this.titulo, popout: false });
    seguirMissoes(store, m.corpo, async (_lista, foco) => {
      if (foco === null) {
        m.corpo.replaceChildren(vazio("Nenhuma missão."));
        return;
      }
      let r;
      try {
        ({ relatorio: r } = await api(`/api/v1/missoes/${foco}/relatorio`));
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = `missão #${foco}`;
      if (!r) {
        m.corpo.replaceChildren(vazio("O relatório aparece quando a missão chega em revisão."));
        return;
      }
      m.corpo.replaceChildren(
        h("p", { text: `${r.total.arquivos} arquivo(s) · +${r.total.adicionadas} −${r.total.removidas}` }),
        r.arquivos.length ? h("ul", { class: "rlist" }, r.arquivos.map((a) => h("li", {}, h("code", { text: a.caminho }), ` +${a.adicionadas} −${a.removidas}`))) : null,
        h("h3", { class: "subhead", text: "Verificações" }),
        r.testes.length ? h("ul", { class: "rlist" }, r.testes.map((t) => h("li", { text: `${t.nome}: ${t.ok ? "ok" : "FALHOU"}` }))) : vazio("Nenhuma rodada (são acionadas por você na Cabine)."),
        h("h3", { class: "subhead", text: "Riscos" }),
        r.riscos.length ? h("ul", { class: "rlist" }, r.riscos.map((t) => h("li", { text: t }))) : vazio("Nenhum apontado."),
        h("h3", { class: "subhead", text: "Como desfazer" }),
        h("p", { text: r.desfazer }),
        h("a", { class: "btn btn--ghost", href: `/api/v1/missoes/${foco}/relatorio.md`, download: `missao-${foco}.md`, text: "Baixar .md" }),
      );
    });
    return m.sec;
  },
};
