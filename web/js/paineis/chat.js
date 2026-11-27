// Chat com os agentes (etapa 2). A mensagem chega ao agente quando ele termina a vez (hook Stop):
// em vez de parar, ele continua a partir do que você escreveu. Cada mensagem é entregue uma vez só.
import { api } from "../api.js";
import { h } from "../dom.js";
import { hhmm } from "../format.js";
import { insignia, moldura, vazio, veuBloqueado } from "../ui.js";

// Atalhos: viram um pedido completo (o agente recebe o texto, não o comando).
const COMANDOS = {
  "/plano": "Antes de continuar, monte um plano curto (lista de passos) para a tarefa atual e me mostre.",
  "/revisar": "Revise as mudanças que você fez até agora (git diff) e aponte riscos ou o que falta testar.",
  "/testar": "Rode os testes dos arquivos que você mexeu e me diga o resultado.",
  "/explicar": "Explique em poucas linhas o que você está fazendo agora e por quê.",
};

export default {
  id: "chat",
  titulo: "Chat com os agentes",
  fontes: ["mensagens", "agentes"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: opcoes.popout });
    const lista = h("ol", { class: "chat__lista", "aria-live": "polite" });
    const para = h("select", { id: "chat-agente", "aria-label": "Para qual agente" });
    const texto = h("textarea", {
      id: "chat-texto",
      rows: "2",
      maxlength: "2000",
      placeholder: "Escreva para o agente… (chega quando ele terminar a vez)",
      "aria-label": "Mensagem",
    });
    const msg = h("p", { class: "form__msg", role: "alert" });
    const enviar = h("button", { class: "btn btn--primary", type: "submit", text: "Enviar" });
    const atalhos = h(
      "div",
      { class: "chat__atalhos" },
      ...Object.entries(COMANDOS).map(([cmd, frase]) =>
        h("button", {
          class: "chip",
          type: "button",
          text: cmd,
          title: frase,
          on: {
            click: () => {
              texto.value = frase;
              texto.focus();
            },
          },
        }),
      ),
    );
    const form = h("form", { class: "chat__form", novalidate: true }, h("div", { class: "chat__linha" }, para, atalhos), texto, h("div", { class: "chat__linha" }, msg, enviar));
    m.corpo.replaceWith(h("div", { class: "pbody chat" }, lista), form);

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!para.value || !texto.value.trim()) {
        msg.textContent = !para.value ? "Nenhum agente para receber." : "Escreva a mensagem.";
        return;
      }
      msg.textContent = "";
      enviar.disabled = true;
      try {
        await api("/api/v1/agentes/mensagens", { method: "POST", body: { agente: para.value, texto: texto.value.trim() } });
        texto.value = "";
        store.agendar("mensagens", 0);
      } catch (err) {
        msg.textContent = err.message;
      } finally {
        enviar.disabled = false;
      }
    });
    // Ctrl+Enter envia.
    texto.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) form.requestSubmit();
    });

    const podeFalar = () => !store.bloqueada && Boolean(store.me?.scopes?.includes("agentes:decide"));
    const aplicarPermissao = () => {
      const pode = podeFalar();
      form.hidden = !pode;
    };

    store.on("agentes", (d) => {
      if (!d) return;
      const atual = para.value;
      const nomes = d.agentes.filter((a) => a.estado !== "encerrado").map((a) => a.nome);
      para.replaceChildren(...nomes.map((n) => h("option", { value: n, text: `@${n}`, selected: n === atual ? "" : null })));
    });
    store.on("mensagens", (d) => {
      aplicarPermissao();
      if (d === null || store.bloqueada) {
        m.meta.textContent = "";
        lista.replaceChildren(h("li", {}, veuBloqueado()));
        return;
      }
      const itens = [...d.mensagens].reverse();
      const esperando = itens.filter((x) => !x.entregue_em).length;
      m.meta.textContent = esperando ? `${esperando} esperando o agente terminar a vez` : "";
      lista.replaceChildren(
        ...(itens.length
          ? itens.map((x) =>
              h(
                "li",
                { class: x.entregue_em ? "chat__msg" : "chat__msg chat__msg--esperando" },
                insignia(x.agente, true),
                h("div", {}, h("b", { text: `você → @${x.agente}` }), h("p", { text: x.texto })),
                h("time", { datetime: x.criada_em, text: `${hhmm(new Date(x.criada_em))} · ${x.entregue_em ? "entregue" : "na fila"}` }),
              ),
            )
          : [h("li", {}, vazio("Nenhuma mensagem ainda. Escolha um agente e escreva."))]),
      );
      lista.lastElementChild?.scrollIntoView?.({ block: "nearest" });
    });
    store.on("me", aplicarPermissao);
    return m.sec;
  },
};
