// OFI-06: plano editável. Duas camadas lado a lado: o plano do agente (TodoWrite, a fonte do
// progresso real) e o "plano do Daniel", que ao salvar vira uma mensagem ao agente. Editar o seu
// plano nunca reescreve o TodoWrite do agente (o agente decide se segue; o progresso vem dele).
import { api } from "../api.js";
import { h } from "../dom.js";
import { ago } from "../format.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { aoMudar, selecionado } from "../shell/selecao.js";
import { botao, enc } from "./revisao/base.js";
import { agenteDoPlano, passosDoTexto, textoDosPassos } from "./conhecimento/regras.js";

const MARCA = { feito: "✓", fazendo: "▸", pendente: "○" };

function lista(passos) {
  return h(
    "ol",
    { class: "passos" },
    passos.map((x) => h("li", { class: `passo passo--${x.estado}` }, h("span", { "aria-hidden": "true", text: MARCA[x.estado] ?? "○" }), " ", x.texto)),
  );
}

export default {
  id: "plano",
  titulo: "Plano de passos",
  fontes: ["agentes"],
  montar(store) {
    const m = moldura({ id: "plano", titulo: this.titulo, popout: false });
    const msg = h("p", { class: "muted", "aria-live": "polite" });
    const campo = h("textarea", { class: "input plano__campo", rows: "6", maxlength: "8000", "aria-label": "Seu plano, um passo por linha" });
    let atual = null;
    let editando = false;
    campo.addEventListener("input", () => (editando = true));

    const desenhar = async (forcar = false) => {
      if (store.bloqueada) {
        atual = null;
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      const nome = agenteDoPlano(selecionado("agente"), store.dados.agentes?.agentes);
      if (nome === null) {
        atual = null;
        m.meta.textContent = "";
        m.corpo.replaceChildren(vazio("Nenhum agente ativo."));
        return;
      }
      // Um aviso do SSE não pode apagar o que você está digitando.
      if (nome === atual && editando && !forcar) return;
      let p;
      try {
        p = await api(`/api/v1/agentes/${enc(nome)}/plano`);
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      if (nome !== atual || forcar) {
        campo.value = textoDosPassos(p.daniel?.passos);
        editando = false;
      }
      atual = nome;
      m.meta.textContent = nome;
      const salvar = botao("Salvar e enviar ao agente", msg, async () => {
        const { passos, erros } = passosDoTexto(campo.value);
        if (erros.length && !passos.length) throw new Error(erros.join(" "));
        await api(`/api/v1/agentes/${enc(nome)}/plano`, { method: "PUT", body: { passos } });
        msg.textContent = erros.length ? erros.join(" ") : "Enviado: chega ao agente quando ele terminar a vez.";
        await desenhar(true);
      }, { classe: "btn btn--primary" });
      const tirar = p.daniel
        ? botao("Tirar o seu plano", msg, async () => {
            await api(`/api/v1/agentes/${enc(nome)}/plano`, { method: "DELETE" });
            await desenhar(true);
          })
        : null;
      m.corpo.replaceChildren(
        h(
          "div",
          { class: "plano" },
          h("section", { class: "plano__camada", "aria-label": "Plano do agente" }, h("h3", { text: "Do agente (TodoWrite)" }), p.agente.length ? lista(p.agente) : vazio("O agente ainda não mandou um plano.")),
          h(
            "section",
            { class: "plano__camada", "aria-label": "Seu plano" },
            h("h3", { text: "Seu plano" }),
            p.daniel ? h("p", { class: "muted", text: `por ${p.daniel.por}, ${ago(p.daniel.em)}` }) : null,
            campo,
            h("div", { class: "passos__acoes" }, salvar, tirar),
            h("p", { class: "muted", text: "Vira uma mensagem ao agente. O progresso real continua vindo do plano dele." }),
          ),
        ),
        msg,
      );
    };
    store.on("agentes", () => desenhar());
    store.on("me", () => desenhar());
    aoMudar(() => desenhar());
    return m.sec;
  },
};
