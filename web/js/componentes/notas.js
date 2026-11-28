// NUC-12: notas e memória do Charles. Sugestões de agente esperam você (promover ou rejeitar) e
// nenhuma nota chega a um agente sem a marca "usar como contexto" (R11). Tudo sem PIN (matriz 6.7),
// mas só com o painel desbloqueado.
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { chip, moldura, vazio, veuBloqueado } from "../ui.js";
import { confirmar } from "../shell/confirmar.js";
import { botao } from "./revisao/base.js";
import { gruposDeNotas, pedidoDeNota } from "./conhecimento/regras.js";

const ESCOPO = { global: "global", projeto: "projeto", agente: "agente" };

function campo(rotulo, el) {
  return h("label", { class: "field" }, h("span", { text: rotulo }), el);
}

export default {
  id: "notas",
  titulo: "Notas e memória",
  fontes: ["notas"],
  montar(store) {
    const m = moldura({ id: "notas", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });

    const titulo = h("input", { class: "input", maxlength: "200" });
    const texto = h("textarea", { class: "input", rows: "3", maxlength: "4000" });
    const tags = h("input", { class: "input", maxlength: "200", placeholder: "infra, rede" });
    const escopo = h("select", { class: "input" }, Object.entries(ESCOPO).map(([v, t]) => h("option", { value: v, text: t })));
    const alvo = h("input", { class: "input", maxlength: "40", placeholder: "projeto ou agente" });
    const form = h(
      "details",
      { class: "missoes__nova" },
      h("summary", { text: "Nota nova" }),
      h("form", { class: "notas__form" }, campo("Título", titulo), campo("Escopo", escopo), campo("Alvo", alvo), campo("Tags", tags), campo("Texto", texto), h("button", { class: "btn btn--primary", type: "submit", text: "Criar nota" })),
    );
    form.querySelector("form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const { erros, pedido } = pedidoDeNota({ titulo: titulo.value, texto: texto.value, tags: tags.value, escopo: escopo.value, alvo: alvo.value });
      if (erros.length) {
        msg.textContent = erros.join(" ");
        return;
      }
      try {
        await api("/api/v1/notas", { method: "POST", body: pedido });
        titulo.value = texto.value = tags.value = alvo.value = "";
        form.open = false;
        msg.textContent = "Nota criada. Para um agente usar, marque “usar como contexto”.";
        await recarregar();
      } catch (err) {
        msg.textContent = err.message;
      }
    });

    const acao = (rotulo, caminho, opcoes = {}) =>
      botao(rotulo, msg, async () => {
        if (opcoes.confirmar && !(await confirmar(opcoes.confirmar))) return;
        await api(caminho, { method: opcoes.metodo ?? "POST", body: opcoes.corpo });
        await recarregar();
      }, { classe: opcoes.classe });

    const cartao = (n) =>
      h(
        "li",
        { class: `nota nota--${n.estado}` },
        h(
          "div",
          { class: "nota__cabeca" },
          h("strong", { text: n.titulo }),
          chip("n", n.alvo ? `${ESCOPO[n.escopo]}: ${n.alvo}` : ESCOPO[n.escopo]),
          n.estado === "sugerida" ? chip("a", `sugestão de ${n.autor}`) : null,
          n.contexto ? chip("g", "usada como contexto") : null,
          ...n.tags.map((t) => h("span", { class: "meta", text: `#${t}` })),
          h("time", { class: "meta", datetime: n.atualizada_em, text: ago(n.atualizada_em) }),
        ),
        n.texto ? h("p", { class: "nota__texto", text: n.texto }) : null,
        h(
          "div",
          { class: "passos__acoes" },
          n.estado === "sugerida"
            ? [acao("Promover", `/api/v1/notas/${n.id}/promover`, { classe: "btn btn--primary" }), acao("Rejeitar", `/api/v1/notas/${n.id}/rejeitar`)]
            : [
                acao(n.contexto ? "Parar de usar como contexto" : "Usar como contexto", `/api/v1/notas/${n.id}/contexto`, { metodo: "PUT", corpo: { usar: !n.contexto } }),
                acao("Apagar", `/api/v1/notas/${n.id}`, { metodo: "DELETE", confirmar: { titulo: `Apagar a nota “${n.titulo}”?`, botao: "Apagar", perigo: true } }),
              ],
        ),
      );

    const recarregar = async () => {
      if (store.bloqueada) {
        m.meta.textContent = "";
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      let r;
      try {
        r = await api("/api/v1/notas");
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      const g = gruposDeNotas(r.notas);
      m.meta.textContent = `${g.ativas.length} notas${g.sugeridas.length ? ` · ${g.sugeridas.length} sugestões` : ""}`;
      m.corpo.replaceChildren(
        h(
          "div",
          { class: "notas" },
          form,
          msg,
          g.sugeridas.length ? h("section", { "aria-label": "Sugestões de agentes" }, h("h3", { text: "Sugestões de agentes (só você promove)" }), h("ul", { class: "notas__lista" }, g.sugeridas.map(cartao))) : null,
          h("section", { "aria-label": "Notas" }, g.ativas.length ? h("ul", { class: "notas__lista" }, g.ativas.map(cartao)) : vazio("Nenhuma nota ainda.")),
        ),
      );
    };
    store.on("me", recarregar);
    store.on("sse:notas", recarregar);
    return m.sec;
  },
};
