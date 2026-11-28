// Apoio dos componentes da Missão: buscar a lista, seguir a missão em foco (seleção compartilhada
// entre janelas) e recarregar com o aviso "missoes" do SSE. Bloqueado: véu, nada é buscado.
import { api } from "../../api.js";
import { aoMudar, selecionado } from "../../shell/selecao.js";
import { veuBloqueado } from "../../ui.js";
import { missaoEmFoco } from "./regras.js";

/** Chama `desenhar(lista, foco)` quando a lista ou a seleção mudam. */
export function seguirMissoes(store, corpo, desenhar) {
  let lista = null;
  const pintar = () => {
    if (store.bloqueada) {
      corpo.replaceChildren(veuBloqueado());
      return;
    }
    if (lista) desenhar(lista, missaoEmFoco(selecionado("missao"), lista.missoes));
  };
  const recarregar = async () => {
    if (store.bloqueada) {
      lista = null;
      pintar();
      return;
    }
    try {
      lista = await api("/api/v1/missoes");
    } catch (err) {
      corpo.textContent = err.message;
      return;
    }
    pintar();
  };
  store.on("me", recarregar);
  store.on("sse:missoes", recarregar);
  aoMudar(pintar);
  return { recarregar };
}

export function selecionarMissao(id) {
  window.dispatchEvent(new CustomEvent("charles:selecionar", { detail: { tipo: "missao", id: String(id) } }));
}
