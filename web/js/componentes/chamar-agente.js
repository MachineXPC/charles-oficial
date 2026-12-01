// OFI-03/04: iniciar um agente (repositório da lista do core.toml, escopo, travados, ensaio) e
// assumir/devolver o selecionado. O agente iniciado continua mandando os pedidos de risco para a fila.
import { api } from "../api.js";
import { h } from "../dom.js";
import { aoMudar, selecionado } from "../shell/selecao.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { botao } from "./revisao/base.js";
import { pedidoDeInicio } from "./oficina/regras.js";

function campo(rotulo, el) {
  return h("label", { class: "field" }, h("span", { text: rotulo }), el);
}

export default {
  id: "chamar-agente",
  titulo: "Chamar agente",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const desenhar = async () => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let o;
      try {
        o = await api("/api/v1/oficina");
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = o.limite ? `${o.ativos}/${o.limite} agentes` : "";
      if (!o.disponivel) {
        m.corpo.replaceChildren(
          vazio("Iniciar pela Oficina está desligado: falta executor_prefixo, repositorios ou worktrees no core.toml (docs/AGENTES.md)."),
        );
        return;
      }
      const nome = h("input", { class: "input", maxlength: "40", placeholder: "ex.: doc-fix", autocomplete: "off" });
      const repo = h("select", { class: "input" }, o.repositorios.map((r) => h("option", { value: r, text: r })));
      const tarefa = h("textarea", { class: "input", rows: "3", maxlength: "4000", placeholder: "O que o agente deve fazer" });
      const escopo = h("input", { class: "input", placeholder: "pastas ou arquivos, separados por vírgula (vazio = tudo)" });
      const travados = h("input", { class: "input", placeholder: "caminhos que ele NÃO pode tocar" });
      const modelo = o.modelos.length
        ? h("select", { class: "input" }, h("option", { value: "", text: "padrão" }), o.modelos.map((x) => h("option", { value: x, text: x })))
        : null;
      const ensaio = h("input", { type: "checkbox" });
      const iniciar = botao("Iniciar agente", msg, async () => {
        const { erros, pedido } = pedidoDeInicio({
          nome: nome.value,
          repositorio: repo.value,
          tarefa: tarefa.value,
          escopo: escopo.value,
          travados: travados.value,
          modelo: modelo?.value,
          ensaio: ensaio.checked,
        });
        if (erros.length) {
          msg.textContent = erros.join(" ");
          return;
        }
        const r = await api("/api/v1/oficina/agentes", { method: "POST", body: pedido });
        msg.textContent = `${r.nome} iniciado em ${r.branch}${r.ensaio ? " (ensaio: só planeja)" : ""}.`;
        nome.value = "";
        tarefa.value = "";
      }, { classe: "btn btn--primary" });
      m.corpo.replaceChildren(
        h(
          "form",
          { class: "form", on: { submit: (e) => e.preventDefault() } },
          campo("Nome", nome),
          campo("Repositório", repo),
          campo("Tarefa", tarefa),
          campo("Escopo", escopo),
          campo("Travados", travados),
          modelo ? campo("Modelo", modelo) : null,
          h("label", { class: "field field--check" }, ensaio, h("span", { text: "Ensaio: só planeja (modo plan; é um plano, não uma simulação)" })),
          iniciar,
        ),
        slotAssumir,
        msg,
      );
      desenharAssumir();
    };
    // O bloco de assumir segue a seleção sozinho: trocar de agente não apaga o formulário.
    const slotAssumir = h("div", {});
    const desenharAssumir = () => {
      const alvo = store.bloqueada ? null : selecionado("agente");
      slotAssumir.replaceChildren(
        alvo
          ? h(
              "div",
              { class: "passos__acoes" },
              h("span", { text: `Selecionado: ${alvo}` }),
              botao("Assumir", msg, async () => {
                const r = await api(`/api/v1/oficina/agentes/${encodeURIComponent(alvo)}/assumir`, { method: "POST" });
                msg.textContent = `Pausado. Para entrar na sessão: ${r.comando}`;
              }),
              botao("Devolver", msg, async () => {
                await api(`/api/v1/oficina/agentes/${encodeURIComponent(alvo)}/devolver`, { method: "POST" });
                msg.textContent = `${alvo} retomado.`;
              }),
            )
          : h("p", { class: "muted", text: "Selecione um agente para assumir ou devolver." }),
      );
    };
    aoMudar(desenharAssumir);
    store.on("me", desenhar);
    return m.sec;
  },
};
