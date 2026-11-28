// CAB-12: grafo de código da worktree do agente (quem importa quem). Mostrado como listas, não
// como desenho: com centenas de arquivos um desenho vira uma bola ilegível; o que ajuda a revisar é
// "quem depende do que o agente mudou". Só monta quando você pede (cada vez percorre a worktree).
import { h } from "../dom.js";
import { moldura, vazio } from "../ui.js";
import { botao, buscar, enc, seguirAgente } from "./revisao/base.js";
import { filtrarNos, impactoDoDiff, indexarGrafo, maisImportados } from "./revisao/regras.js";

const lista = (itens) => (itens.length ? h("ul", { class: "grafo-codigo__lista" }, itens.map((c) => h("li", {}, h("code", { text: c })))) : h("p", { class: "muted", text: "nenhum" }));

export default {
  id: "grafo-codigo",
  titulo: "Grafo de código",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });

    const mostrar = (nome, g, diff) => {
      const idx = indexarGrafo(g);
      const impacto = impactoDoDiff(idx, (diff?.arquivos ?? []).map((a) => a.caminho));
      const filtro = h("input", { class: "input", type: "search", placeholder: "caminho contém…", maxlength: "120", "aria-label": "Filtrar arquivos do grafo" });
      const achados = h("div", {});
      filtro.addEventListener("input", () => {
        const nos = filtrarNos(idx, filtro.value);
        achados.replaceChildren(
          ...nos.map((c) =>
            h("details", { class: "grafo-codigo__no" }, h("summary", {}, h("code", { text: c })), h("p", { class: "muted", text: "importa:" }), lista(idx.importa.get(c) ?? []), h("p", { class: "muted", text: "é importado por:" }), lista(idx.importadoPor.get(c) ?? [])),
          ),
        );
      });
      const avisos = [
        g.cortado ? `Mostrando os ${g.nos.length} arquivos mais ligados.` : null,
        g.parou_no_teto ? "A leitura parou no teto de arquivos ou de tempo: o grafo está incompleto." : null,
        g.com_erro ? `${g.com_erro} arquivo(s) Python com erro de sintaxe foram pulados.` : null,
      ].filter(Boolean);
      m.meta.textContent = `${nome} · ${g.nos.length} arquivos ligados de ${g.arquivos_lidos} lidos`;
      m.corpo.replaceChildren(
        botao("Montar de novo", msg, () => desenhar(nome)),
        msg,
        ...avisos.map((t) => h("p", { class: "muted", text: t })),
        h("h3", { class: "subhead", text: "Quem depende do que mudou" }),
        impacto.length
          ? h(
              "ul",
              { class: "grafo-codigo__lista", "data-impacto": "" },
              impacto.map((i) => h("li", {}, h("code", { text: i.caminho }), ` — ${i.diretos.length} direto(s), ${i.raio} no total`, i.diretos.length ? lista(i.diretos.slice(0, 20)) : null)),
            )
          : vazio("O agente não mudou nenhum arquivo ainda."),
        h("h3", { class: "subhead", text: "Mais importados" }),
        lista(maisImportados(g).map((n) => `${n.caminho} (${n.entra})`)),
        h("h3", { class: "subhead", text: "Procurar" }),
        filtro,
        achados,
        h("p", { class: "muted", text: "Leitura estática: Python por ast, JavaScript só por import relativo. Import dinâmico ou montado em tempo de execução não aparece." }),
      );
    };

    const desenhar = async (nome) => {
      m.corpo.replaceChildren(h("p", { class: "muted", text: "Lendo a worktree…" }));
      const [g, diff] = await Promise.all([buscar(`/api/v1/agentes/${enc(nome)}/grafo-codigo`, m.corpo), buscar(`/api/v1/agentes/${enc(nome)}/diff`, m.corpo)]);
      if (g && diff) mostrar(nome, g, diff);
    };

    // Não monta sozinho: percorrer a worktree a cada troca de agente ou aviso custaria caro (R12).
    const convite = (nome) => {
      m.meta.textContent = nome;
      m.corpo.replaceChildren(botao("Montar o grafo", msg, () => desenhar(nome), { classe: "btn", titulo: "Lê os arquivos .py e .js da worktree (só caminhos e imports)" }), msg);
    };
    seguirAgente(store, m.corpo, { topicos: [], desenhar: convite });
    return m.sec;
  },
};
