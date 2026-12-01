// Radar da Missão (faixa no topo da 1 tela; coluna na esquerda da 3 telas): CPU/RAM/disco do
// servidor, nós no ar, agentes ativos/limite, ações de hoje e alertas. Só números reais: o que
// não tem métrica aparece "n/d". O uso é relido no tick de 30 s, só com a janela visível (R12).
import { api } from "../api.js";
import { h } from "../dom.js";
import { chip, moldura } from "../ui.js";
import { itensDoRadar } from "./missoes/regras.js";

export default {
  id: "radar-faixa",
  titulo: "Radar",
  fontes: ["overview"],
  montar(store, { variante } = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const lista = h("ul", { class: variante === "coluna" ? "radar radar--coluna" : "radar", "aria-label": "Radar" });
    m.corpo.append(lista);
    let ov = null;
    let uso = null;
    const desenhar = () => {
      const itens = itensDoRadar(ov, uso, new Date().toISOString().slice(0, 10));
      lista.replaceChildren(...itens.map((i) => h("li", { "data-radar": i.rotulo }, h("span", { class: "muted", text: i.rotulo }), " ", chip(i.tom, i.valor))));
    };
    const lerUso = async (porTick) => {
      if (store.bloqueada || (porTick && (document.hidden || !m.sec.isConnected))) return;
      try {
        uso = await api("/api/v1/agentes/uso?dias=1");
      } catch {
        uso = null; // sem permissão (bloqueada) ou fora do ar: o radar mostra só a infra
      }
      desenhar();
    };
    store.on("overview", (d) => {
      ov = d;
      desenhar();
    });
    store.on("me", () => lerUso(false));
    store.on("tick", () => lerUso(true));
    return m.sec;
  },
};
