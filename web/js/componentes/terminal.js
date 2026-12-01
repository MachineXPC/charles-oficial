// OFI-02 (parte que já existe): o terminal do Claude (tmux + ttyd atrás do Caddy) — o mesmo da V2,
// sem ids fixos. Vários terminais por agente ficam para quando houver ttyd por sessão (ver ledger).
import { h } from "../dom.js";
import { montarEmbutido } from "./oficina/embutido.js";

export default {
  id: "terminal",
  titulo: "Terminal do Claude",
  fontes: [],
  montar(store) {
    const { m, abrir } = montarEmbutido(store, "terminal", { id: this.id, titulo: this.titulo, endereco: () => "/terminal/" });
    m.extra.append(h("button", { class: "btn btn--ghost", type: "button", text: "Reconectar", on: { click: () => abrir(true) } }));
    return m.sec;
  },
};
