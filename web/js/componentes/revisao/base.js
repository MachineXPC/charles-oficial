// Apoio dos componentes da Cabine: seguir o agente da Cabine (seleção compartilhada entre janelas +
// lista de agentes) e recarregar quando o servidor avisar. Os componentes buscam na API sozinhos
// porque o endereço depende do agente selecionado.
import { api } from "../../api.js";
import { h } from "../../dom.js";
import { aoMudar, selecionado } from "../../shell/selecao.js";
import { veuBloqueado, vazio } from "../../ui.js";
import { agenteDaCabine } from "./regras.js";

/**
 * Chama `desenhar(nome)` quando o agente da Cabine muda, e `recarregar(nome)` quando chega um aviso
 * de um dos `topicos` do SSE. Bloqueado, mostra o véu e não busca nada.
 */
export function seguirAgente(store, corpo, { topicos = ["revisao"], desenhar }) {
  let atual = null;
  const decidir = () => {
    if (store.bloqueada) {
      atual = null;
      corpo.replaceChildren(veuBloqueado());
      return;
    }
    const nome = agenteDaCabine(selecionado("agente"), store.dados.agentes?.agentes);
    if (nome === atual) return;
    atual = nome;
    if (nome === null) corpo.replaceChildren(vazio("Nenhum agente com worktree. Selecione um agente."));
    else desenhar(nome);
  };
  store.on("agentes", decidir);
  store.on("me", decidir);
  aoMudar(decidir);
  for (const t of topicos) store.on(`sse:${t}`, () => atual !== null && !store.bloqueada && desenhar(atual));
  return { agora: () => atual };
}

/** GET com o erro virando texto na tela (nunca HTML). */
export async function buscar(caminho, corpo) {
  try {
    return await api(caminho);
  } catch (err) {
    corpo.replaceChildren(vazio(err.message));
    return null;
  }
}

/** Botão que fica desabilitado enquanto a ação roda e mostra o erro (se houver) em `msg`. */
export function botao(texto, msg, acao, { classe = "btn btn--ghost", titulo } = {}) {
  const b = h("button", { class: classe, type: "button", text: texto, title: titulo });
  b.addEventListener("click", async () => {
    b.disabled = true;
    msg.textContent = "";
    try {
      await acao();
    } catch (err) {
      msg.textContent = err.message;
    } finally {
      b.disabled = false;
    }
  });
  return b;
}

export const enc = encodeURIComponent;
