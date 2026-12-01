// Agentes: quem está trabalhando, no quê, em qual worktree/branch, e o plano de cada um.
import { h } from "../dom.js";
import { ago } from "../format.js";
import { ESTADOS, chip, insignia, moldura, plural, vazio, veuBloqueado } from "../ui.js";

const MODOS = { autonomo: "autônomo", copiloto: "co-piloto", manual: "manual" };

function detalhes(a) {
  const feitos = a.plano.filter((p) => p.estado === "feito").length;
  const partes = [];
  if (a.plano.length) {
    partes.push(h("ul", { class: "plan", "aria-label": "Plano" }, a.plano.map((p) => h("li", { class: p.estado, text: p.texto }))));
    partes.push(
      h(
        "div",
        { class: "progress", title: `${feitos} de ${a.plano.length} passos feitos` },
        h("u", { vars: { "--p": `${Math.round((feitos / a.plano.length) * 100)}%` } }),
      ),
    );
  } else {
    partes.push(h("p", { class: "dim", text: "Sem plano ainda (aparece quando o agente usa a lista de tarefas)." }));
  }
  if (a.worktree && document.getElementById("v-editor")) {
    partes.push(
      h(
        "div",
        { class: "exp__acoes" },
        h("button", {
          class: "btn btn--small",
          type: "button",
          text: "Abrir no editor",
          on: { click: () => window.dispatchEvent(new CustomEvent("charles:abrir-editor", { detail: a.worktree })) },
        }),
      ),
    );
  }
  partes.push(
    h(
      "p",
      { class: "wt" },
      a.worktree ? h("span", { text: `worktree ${a.worktree}` }) : null,
      a.branch ? h("span", { text: `⎇ ${a.branch}` }) : null,
      a.modo_permissao ? h("span", { text: `permissões: ${a.modo_permissao}` }) : null,
      h("span", { text: `sessão desde ${ago(a.iniciado_em).replace("há ", "")}` }),
      h("span", { text: `último sinal ${ago(a.atualizado_em)}` }),
    ),
  );
  return h("div", { class: "exp" }, partes);
}

export default {
  id: "agentes",
  titulo: "Agentes",
  fontes: ["agentes"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: opcoes.popout });
    const abertos = new Set();
    let escolhidoAuto = false;
    let ultimo = null;

    const alternar = (nome) => {
      if (abertos.has(nome)) abertos.delete(nome);
      else abertos.add(nome);
      render();
    };

    const linha = (a) => {
      const est = ESTADOS[a.estado] ?? ESTADOS.ocioso;
      const aberto = abertos.has(a.nome);
      const id = `ag-${a.nome}`;
      const botao = h(
        "button",
        {
          class: "arow",
          type: "button",
          "aria-expanded": String(aberto),
          "aria-controls": id,
          "data-agente": a.nome,
          on: {
            click: () => {
              alternar(a.nome);
              // V3: o agente clicado vira o "selecionado" (escopo do PARAR, destino do chat) em todas as janelas.
              window.dispatchEvent(new CustomEvent("charles:selecionar", { detail: { tipo: "agente", id: a.nome } }));
            },
          },
        },
        insignia(a.nome),
        h("span", { class: "nm", text: a.nome }),
        h("span", { class: "ac", text: a.ultima_acao || "—" }),
        chip(est.tom, a.pendentes > 1 ? `${est.texto} (${a.pendentes})` : est.texto, { vivo: est.vivo }),
      );
      const exp = aberto ? detalhes(a) : null;
      if (exp) exp.id = id;
      return [botao, exp];
    };

    const render = () => {
      const data = ultimo;
      if (data === null || store.bloqueada) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (!data) return;
      const lista = data.agentes;
      if (!escolhidoAuto && lista.length) {
        // Abre sozinho o primeiro que está trabalhando com plano (como no mockup).
        const alvo = lista.find((a) => a.estado === "trabalhando" && a.plano.length);
        if (alvo) abertos.add(alvo.nome);
        escolhidoAuto = true;
      }
      const trabalhando = lista.filter((a) => a.estado === "trabalhando" || a.estado === "aguardando").length;
      m.meta.textContent = `${lista.length} · ${plural(trabalhando, "ativo", "ativos")} · modo ${MODOS[data.modo] ?? data.modo}`;
      m.corpo.replaceChildren(
        lista.length
          ? h("div", { class: "agents" }, lista.flatMap(linha))
          : vazio("Nenhum agente relatou nada ainda. Veja docs/AGENTES.md para ligar o hook."),
      );
    };
    store.on("agentes", (d) => {
      ultimo = d;
      render();
    });
    store.on("tick", render);
    store.on("me", render);
    return m.sec;
  },
};
