// OFI-10: a máquina do Core — memória, carga, processos (sem linha de comando), portas e discos.
// Atualiza no "tick" do store (30 s) só com a janela visível e o painel na tela (R12).
import { api } from "../api.js";
import { h } from "../dom.js";
import { moldura, vazio, veuBloqueado } from "../ui.js";
import { mb } from "./oficina/regras.js";

export default {
  id: "inspetor",
  titulo: "Inspetor",
  fontes: [],
  montar(store) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: false });
    const desenhar = async (porTick = false) => {
      if (store.bloqueada) {
        m.corpo.replaceChildren(veuBloqueado());
        return;
      }
      if (porTick && (document.hidden || !m.sec.isConnected)) return;
      let i;
      try {
        i = await api("/api/v1/oficina/inspetor");
      } catch (err) {
        m.corpo.replaceChildren(vazio(err.message));
        return;
      }
      m.meta.textContent = `carga ${i.carga.map((x) => x.toFixed(2)).join(" ")}`;
      m.corpo.replaceChildren(
        h("p", { text: `Memória: ${mb(i.memoria.total_mb - i.memoria.disponivel_mb)} usados de ${mb(i.memoria.total_mb)}` }),
        h("ul", { class: "rlist" }, i.discos.map((d) => h("li", { text: `${d.ponto}: ${mb(d.usado_mb)} de ${mb(d.total_mb)}` }))),
        h("h3", { class: "subhead", text: "Processos (por memória)" }),
        h("table", { class: "tabela" }, h("thead", {}, h("tr", {}, ["pid", "nome", "usuário", "memória"].map((c) => h("th", { text: c })))), h("tbody", {}, i.processos.map((p) => h("tr", {}, h("td", { text: p.pid }), h("td", { text: p.nome }), h("td", { text: p.usuario }), h("td", { text: mb(p.rss_mb) }))))),
        h("h3", { class: "subhead", text: "Portas escutando" }),
        h("ul", { class: "rlist" }, i.portas.map((p) => h("li", { text: `${p.protocolo} ${p.endereco}:${p.porta}` }))),
      );
    };
    store.on("me", () => desenhar(false));
    store.on("tick", () => desenhar(true));
    return m.sec;
  },
};
