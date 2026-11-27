// Cluster 3D: a pilha dos Raspberry Pi em perspectiva isométrica (SVG puro, leve para o Pi 3B).
// Cada placa acende com o estado do nó (verde ok, âmbar atenção, vermelho crítico, cinza sem
// dados) e o SoC brilha mais quanto mais quente estiver.
import { h, svg } from "../dom.js";
import { celsius } from "../format.js";
import { openNode } from "../panels/nodedetail.js";
import { chip, moldura, plural } from "../ui.js";

const COR = { ok: "#7be05a", warning: "#f2a93b", critical: "#e8604c", unknown: "#5d6556" };
const PCB = { t: "#1d6b35", l: "#124a24", r: "#0e3a1c" };
const PCB_OFF = { t: "#2b332a", l: "#1f251e", r: "#181c17" };
const METAL = { t: "#c9ccc3", l: "#8d9187", r: "#6d7168" };
const PRETO = { t: "#2b2e29", l: "#1b1d1a", r: "#121411" };
const USB = { t: "#a9aea4", l: "#7b7f76", r: "#5a5e56" };
const ETH = { t: "#9ea39a", l: "#71756c", r: "#545850" };
const CHIP = { t: "#d6d8d1", l: "#9a9d95", r: "#7a7d75" };
// De baixo para cima: a base (a máquina principal ou o backend), o display no meio, o storage em cima.
const ORDEM = { principal: 0, backend: 0, display: 1, storage: 2 };

function nivel(n) {
  if (!n.online) return "unknown";
  return n.health?.level ?? "unknown";
}

function desenhar(nos) {
  const S = 1.12;
  const C = Math.cos(Math.PI / 6) * S;
  const Sn = 0.5 * S;
  const ox = 92;
  const oy = 30 + 34 * nos.length + 8;
  const P = (x, y, z) => [ox + (x - y) * C, oy + (x + y) * Sn - z * S];
  const pts = (a) => a.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const alto = oy + 90;
  const raiz = svg("svg", {
    class: "iso",
    viewBox: `14 0 186 ${alto.toFixed(0)}`,
    preserveAspectRatio: "xMidYMid meet",
    role: "img",
    "aria-label": "Pilha de Raspberry Pi do cluster, colorida pelo estado de cada nó",
  });
  const defs = svg("defs");
  for (const [nome, cor] of Object.entries(COR)) {
    defs.append(
      svg(
        "radialGradient",
        { id: `calor-${nome}` },
        svg("stop", { offset: "0", "stop-color": cor, "stop-opacity": "0.9" }),
        svg("stop", { offset: "0.45", "stop-color": cor, "stop-opacity": "0.3" }),
        svg("stop", { offset: "1", "stop-color": cor, "stop-opacity": "0" }),
      ),
    );
  }
  defs.append(
    svg(
      "radialGradient",
      { id: "chao" },
      svg("stop", { offset: "0", "stop-color": "#1f2a1a" }),
      svg("stop", { offset: "1", "stop-color": "#11140f", "stop-opacity": "0" }),
    ),
  );
  raiz.append(defs);
  const poly = (a, fill, stroke = "none", sw = 1, op = 1) =>
    raiz.append(svg("polygon", { points: pts(a), fill, stroke, "stroke-width": sw, opacity: op, "stroke-linejoin": "round" }));
  const caixa = (x, y, z, w, d, hh, c, s = "rgba(0,0,0,.3)") => {
    const x1 = x + w;
    const y1 = y + d;
    const z1 = z + hh;
    poly([P(x, y1, z), P(x1, y1, z), P(x1, y1, z1), P(x, y1, z1)], c.l, s);
    poly([P(x1, y, z), P(x1, y1, z), P(x1, y1, z1), P(x1, y, z1)], c.r, s);
    poly([P(x, y, z1), P(x1, y, z1), P(x1, y1, z1), P(x, y1, z1)], c.t, s);
  };
  const espacadores = (a, b) => {
    for (const [x, y] of [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]]) caixa(x - 2.2, y - 2.2, a, 4.4, 4.4, b - a, METAL, "rgba(0,0,0,.25)");
  };
  const base = (z, cor) => {
    const [x0, y0, x1, y1] = [-4, -4, 89, 60];
    poly([P(x0, y1, z - 3), P(x1, y1, z - 3), P(x1, y1, z), P(x0, y1, z)], cor, "none", 1, 0.55);
    poly([P(x1, y0, z - 3), P(x1, y1, z - 3), P(x1, y1, z), P(x1, y0, z)], cor, "none", 1, 0.8);
    poly([P(x0, y0, z), P(x1, y0, z), P(x1, y1, z), P(x0, y1, z)], "rgba(190,255,170,.06)", cor, 1, 1);
  };
  const placa = (z, n) => {
    const lv = nivel(n);
    const cor = COR[lv];
    base(z, cor);
    caixa(0, 0, z, 85, 56, 1.6, n.online ? PCB : PCB_OFF, "rgba(0,0,0,.25)");
    if (n.online) {
      // Brilho de calor no SoC: cresce com a temperatura (40 °C pequeno, 80 °C grande).
      const t = n.temperature_celsius ?? 45;
      const raio = 14 + Math.max(0, Math.min(1, (t - 40) / 40)) * 22;
      const soc = P(35, 27, z + 1.6);
      raiz.append(svg("circle", { cx: soc[0], cy: soc[1], r: raio.toFixed(1), fill: `url(#calor-${lv})` }));
    }
    caixa(28, 20, z + 1.6, 14, 14, 1.4, CHIP);
    caixa(2, 20, z + 1.6, 11, 12, 1.8, METAL, "rgba(0,0,0,.25)");
    caixa(7, 50, z + 1.6, 51, 5, 8.5, PRETO, "rgba(0,0,0,.4)");
    caixa(70, 40, z + 1.6, 15, 13, 16, ETH, "rgba(0,0,0,.35)");
    caixa(70, 22, z + 1.6, 15, 14, 16, USB, "rgba(0,0,0,.35)");
    caixa(70, 4, z + 1.6, 15, 14, 16, USB, "rgba(0,0,0,.35)");
    const led = P(63, 4, z + 3.4);
    raiz.append(svg("circle", { cx: led[0], cy: led[1], r: 7, fill: cor, opacity: 0.25 }));
    raiz.append(svg("circle", { cx: led[0], cy: led[1], r: 2.1, fill: cor }));
  };
  const chao = P(42, 28, 0);
  raiz.append(svg("ellipse", { cx: chao[0], cy: chao[1] + 3, rx: 120, ry: 64, fill: "url(#chao)" }));
  base(0, "#4a5a42");
  const alturas = nos.map((_, i) => 18 + 34 * i);
  nos.forEach((n, i) => {
    espacadores(i ? alturas[i - 1] + 1.6 : 3, alturas[i] - 3);
    placa(alturas[i], n);
  });
  if (nos.length) espacadores(alturas[nos.length - 1] + 1.6, alturas[nos.length - 1] + 12);
  return raiz;
}

const TEXTO_BACKUP = { ok: ["em dia", "ok"], stale: ["atrasado", "warn"], failed: ["falhou", "bad"], partial: ["parcial", "warn"], unknown: ["—", "dim"] };

export default {
  id: "cluster",
  titulo: "Cluster",
  fontes: ["overview", "internet", "storage", "network"],
  montar(store, opcoes = {}) {
    const m = moldura({ id: this.id, titulo: this.titulo, popout: opcoes.popout });
    const legenda = h("ul", { class: "rack__legend", "aria-label": "Nós" });
    // No hub, clicar num nó abre o histórico dele (o diálogo só existe lá, não nos satélites).
    const comHistorico = Boolean(document.getElementById("node-dialog"));
    const fatos = h("p", { class: "facts" });
    const caixaRack = h("div", { class: "rack" }, legenda);
    m.corpo.replaceWith(caixaRack, fatos);
    const estado = {};
    let assinatura = "";

    const renderNos = (ov) => {
      const nos = [...ov.nodes].sort((a, b) => (ORDEM[a.role] ?? 9) - (ORDEM[b.role] ?? 9)).slice(0, 4);
      // Só redesenha o SVG quando algo visível mudou (o overview chega a cada 5 s).
      const chave = nos.map((n) => `${n.name}:${nivel(n)}:${Math.round(n.temperature_celsius ?? 0)}`).join("|");
      if (chave !== assinatura) {
        assinatura = chave;
        caixaRack.querySelector("svg.iso")?.remove();
        caixaRack.prepend(desenhar(nos));
      }
      legenda.replaceChildren(
        ...[...nos].reverse().map((n) =>
          h(
            "li",
            { title: n.health?.reasons?.join(" · ") || "" },
            h(
              comHistorico ? "button" : "span",
              comHistorico
                ? {
                    class: "rack__node linklike",
                    type: "button",
                    "aria-label": `${n.label}: ver histórico`,
                    on: { click: () => openNode(n.name, n.label, n.role) },
                  }
                : { class: "rack__node" },
              h("span", { class: `dot dot--${nivel(n)}` }),
              h("span", { class: "rack__name", text: n.label }),
              h("span", { class: "t", text: n.online ? celsius(n.temperature_celsius) : "sem dados" }),
            ),
          ),
        ),
      );
      const atencao = nos.filter((n) => ["warning", "critical"].includes(nivel(n))).length;
      m.extra.replaceChildren(
        atencao ? chip(nos.some((n) => nivel(n) === "critical") ? "r" : "a", plural(atencao, "atenção", "atenções")) : chip("g", "tudo certo"),
      );
    };

    const renderFatos = () => {
      const partes = [];
      const net = estado.internet;
      if (net) {
        const disp = net.uptime?.availability_pct;
        const cls = disp == null ? "dim" : disp >= 99 ? "ok" : disp >= 95 ? "warn" : "bad";
        partes.push(h("span", {}, "Internet ", h("b", { class: cls, text: disp == null ? "—" : `${String(disp).replace(".", ",")}%` })));
      }
      const st = estado.storage;
      if (st) {
        const [texto, cls] = TEXTO_BACKUP[st.backup.state] ?? TEXTO_BACKUP.unknown;
        partes.push(h("span", {}, "Backup ", h("b", { class: cls, text: texto })));
      }
      if (estado.network) {
        const n = estado.network.threats.length;
        partes.push(h("span", {}, "Bloqueios ", h("b", { class: n ? "bad" : "ok", text: String(n) })));
      }
      fatos.replaceChildren(...partes);
    };

    store.on("overview", (ov) => ov && renderNos(ov));
    for (const f of ["internet", "storage", "network"]) {
      store.on(f, (d) => {
        estado[f] = d;
        renderFatos();
      });
    }
    return m.sec;
  },
};
