// OFI-01: o editor (code-server) como palco da Oficina — o mesmo da V2, sem ids fixos. Escolha a
// worktree de um agente (ou a pasta padrão); "Abrir no editor" num agente também traz a pasta dele.
import { h } from "../dom.js";
import { enderecoEditor, pastasDosAgentes } from "./oficina/embutidos.js";
import { montarEmbutido } from "./oficina/embutido.js";

export default {
  id: "editor",
  titulo: "Editor",
  fontes: ["agentes"],
  montar(store) {
    let pasta = "";
    const sel = h("select", { class: "input", "aria-label": "Pasta do editor" });
    const { m, abrir } = montarEmbutido(store, "editor", { id: this.id, titulo: this.titulo, endereco: () => enderecoEditor(pasta) });
    const janela = h("button", { class: "btn btn--ghost", type: "button", text: "Nova janela", on: { click: () => window.open(enderecoEditor(pasta), "charles-editor", "noopener") } });
    sel.addEventListener("change", () => {
      pasta = sel.value;
      abrir(true);
    });
    m.extra.append(sel, janela);
    store.on("agentes", (d) => {
      const pastas = pastasDosAgentes(d?.agentes);
      sel.replaceChildren(
        h("option", { value: "", text: "pasta padrão do editor" }),
        ...pastas.map((p) => h("option", { value: p, text: p, selected: p === pasta ? "" : null })),
      );
    });
    window.addEventListener("charles:abrir-editor", (e) => {
      pasta = String(e.detail ?? "");
      abrir(true);
    });
    return m.sec;
  },
};
