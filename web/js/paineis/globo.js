// Globo de conexões: para onde os nós estão falando e quem o fail2ban bloqueou.
// Canvas 2D (~15 quadros/s, sem WebGL: leve para o Pi 3B do display).
import { h } from "../dom.js";
import { ago } from "../format.js";
import { Globe } from "../globe.js";
import { moldura, veuBloqueado } from "../ui.js";

function lugar(loc, scope) {
  if (!loc) return scope === "lan" ? "Rede local" : "Internet (sem base GeoIP)";
  return [loc.org, loc.city || loc.country].filter(Boolean).join(" · ") || loc.country_code || "—";
}

function descrever(item) {
  if (item.kind === "home") return [h("b", { text: item.name }), "Sua casa (origem das conexões)"];
  if (item.kind === "threat") {
    return [h("b", { text: `Bloqueado: ${item.ip}` }), lugar(item.location, item.scope), h("br"), `${item.jail} em ${item.node}, ${ago(item.banned_at)}`];
  }
  return [
    h("b", { text: lugar(item.location, item.scope) }),
    item.ip,
    h("br"),
    `${item.connections} conexão(ões) de ${item.nodes.join(", ")}`,
  ];
}

export default {
  id: "globo",
  titulo: "Rede",
  fontes: ["network"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: opcoes.popout });
    const canvas = h("canvas", { role: "img", "aria-label": "Globo com as conexões dos nós" });
    const dica = h("div", { class: "tip", hidden: true });
    const caixa = h("div", { class: "globe" }, canvas, dica);
    m.corpo.replaceWith(caixa);
    const veu = veuBloqueado();
    let globo = null;

    const ligar = () => {
      if (!globo) {
        globo = new Globe(canvas, dica, descrever);
        globo.load("/assets/world-110m.json").catch(() => {});
      }
      if (!document.hidden && !store.bloqueada) globo.start();
      else globo.stop();
    };

    store.on("network", (data) => {
      if (data === null || store.bloqueada) {
        globo?.stop();
        globo?.setData({ home: null, destinations: [], threats: [] }); // some da página, não só da vista
        caixa.hidden = true;
        if (!veu.isConnected) caixa.after(veu);
        m.meta.textContent = "";
        return;
      }
      veu.remove();
      caixa.hidden = false;
      ligar();
      const publicos = data.destinations.filter((d) => d.scope === "public");
      globo.setData({ home: data.home, destinations: publicos, threats: data.threats });
      const falhas = data.failed_nodes.length ? ` · sem resposta: ${data.failed_nodes.join(", ")}` : "";
      m.meta.textContent = `${publicos.length} destinos · ${data.threats.length} bloqueados${falhas}`;
    });
    document.addEventListener("visibilitychange", () => globo && ligar());
    return m.sec;
  },
};
