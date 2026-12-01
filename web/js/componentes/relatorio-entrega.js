// MIS-04: relatório de entrega da missão em foco — o que mudou, verificações que VOCÊ rodou,
// riscos e como desfazer. Exporta em Markdown (NUC-32).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio } from "../ui.js";
import { seguirMissoes } from "./missoes/base.js";
import { partesAfetadas } from "./missoes/regras.js";
import { botao } from "./revisao/base.js";
import { impactoDoDiff, indexarGrafo } from "./revisao/regras.js";

// MIS-14: o "quem depende" usa o grafo de código da worktree do agente da missão (CAB-12). Só sob
// pedido: percorre a worktree. Se a missão foi revertida, a worktree não existe mais e o erro diz.
function mapaDeImpacto(r, agente) {
  const partes = partesAfetadas(r.arquivos);
  const saida = h("div", { "data-impacto-missao": "" });
  const msg = h("p", { class: "muted", "aria-live": "polite" });
  const pedir = agente
    ? botao("Ver quem depende destes arquivos", msg, async () => {
        const g = await api(`/api/v1/agentes/${encodeURIComponent(agente)}/grafo-codigo`);
        const imp = impactoDoDiff(indexarGrafo(g), r.arquivos.map((a) => a.caminho)).filter((i) => i.diretos.length);
        saida.replaceChildren(
          imp.length
            ? h("ul", { class: "rlist" }, imp.map((i) => h("li", {}, h("code", { text: i.caminho }), ` — ${i.diretos.length} direto(s), ${i.raio} no total`)))
            : h("p", { class: "muted", text: "Nenhum arquivo do repositório importa o que mudou (pela leitura estática; import dinâmico não aparece)." }),
        );
      })
    : null;
  return [
    h("h3", { class: "subhead", text: "Mapa de impacto" }),
    partes.length ? h("ul", { class: "rlist" }, partes.map((p) => h("li", {}, h("code", { text: p.parte }), ` ${p.arquivos} arquivo(s), ${p.linhas} linha(s)`))) : null,
    pedir,
    msg,
    saida,
  ];
}

export default {
  id: "relatorio-entrega",
  titulo: "Relatório de entrega",
  fontes: [],
  montar(store) {
    const m = moldura({ id: "relatorio-entrega", titulo: this.titulo, popout: false });
    seguirMissoes(store, m.corpo, async (lista, foco) => {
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
        ...(r.arquivos.length ? mapaDeImpacto(r, lista.missoes.find((x) => x.id === foco)?.agente) : []),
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
