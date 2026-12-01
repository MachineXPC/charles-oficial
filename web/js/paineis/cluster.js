// Cluster 3D em perspectiva isométrica (SVG puro, leve para o Pi 3B): a TORRE da máquina principal
// (o Dell T110 II) na base e, em cima dela, as placas dos Raspberry Pi (Display e sentinela).
// Cada peça acende com o estado do nó (verde ok, âmbar atenção, vermelho crítico, cinza sem
// dados); o SoC das placas e o topo da torre brilham mais quanto mais quentes estiverem.
import { h, svg } from "../dom.js";
import { celsius } from "../format.js";
import { bindNodeDetail, openNode } from "../panels/nodedetail.js";
import { chip, moldura, plural } from "../ui.js";

const COR = { ok: "#7be05a", warning: "#f2a93b", critical: "#e8604c", unknown: "#5d6556" };
const PCB = { t: "#1d6b35", l: "#124a24", r: "#0e3a1c" };
const PCB_OFF = { t: "#2b332a", l: "#1f251e", r: "#181c17" };
const METAL = { t: "#c9ccc3", l: "#8d9187", r: "#6d7168" };
const PRETO = { t: "#2b2e29", l: "#1b1d1a", r: "#121411" };
const USB = { t: "#a9aea4", l: "#7b7f76", r: "#5a5e56" };
const ETH = { t: "#9ea39a", l: "#71756c", r: "#545850" };
const CHIP = { t: "#d6d8d1", l: "#9a9d95", r: "#7a7d75" };
const CAIXA = { t: "#454943", l: "#2a2d28", r: "#1f221d" }; // gabinete da torre
const BAIA = "#0e100d";
// De baixo para cima: a torre (a máquina principal; ou o backend, na topologia de 3 aparelhos), o
// display, a sentinela e, só na topologia de 3 aparelhos, o storage.
const ORDEM = { principal: 0, backend: 0, display: 1, sentinela: 2, storage: 3 };
const TORRE_ALTURA = 46;

function nivel(n) {
  if (!n.online) return "unknown";
  return n.health?.level ?? "unknown";
}

// Alturas (z) de cada peça, de baixo para cima: a torre apoiada em pés, as placas separadas por
// espaçadores. `base` é onde começam os espaçadores da peça de cima.
function layout(nos) {
  let topo = 3; // chão + pés
  let anterior = null;
  return nos.map((n) => {
    // Só a máquina principal é a torre; o backend da topologia de 3 aparelhos continua uma placa Pi.
    if (n.role === "principal") {
      topo = 3 + TORRE_ALTURA;
      anterior = "torre";
      return { n, tipo: "torre", z: 3, de: 3, topo };
    }
    const z = topo + (anterior === "placa" ? 32.4 : 15);
    const item = { n, tipo: "placa", z, de: topo, topo: z + 1.6, sobreTorre: anterior === "torre" };
    topo = item.topo;
    anterior = "placa";
    return item;
  });
}

function desenhar(nos) {
  const S = 1.12;
  const C = Math.cos(Math.PI / 6) * S;
  const Sn = 0.5 * S;
  const ox = 92;
  const pecas = layout(nos);
  const zMax = pecas.length ? pecas[pecas.length - 1].topo + (pecas[pecas.length - 1].tipo === "placa" ? 16.4 : 0) : 20;
  const oy = zMax + 36;
  const P = (x, y, z) => [ox + (x - y) * C, oy + (x + y) * Sn - z * S];
  const pts = (a) => a.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const alto = oy + 90;
  const raiz = svg("svg", {
    class: "iso",
    viewBox: `14 0 186 ${alto.toFixed(0)}`,
    preserveAspectRatio: "xMidYMid meet",
    role: "img",
    "aria-label": "Torre do servidor e Raspberry Pi do cluster, coloridos pelo estado de cada nó",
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
  // Furos de montagem da placa; sobre a torre, os pilares assentam dentro do topo dela.
  const FUROS_PLACA = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];
  const FUROS_TORRE = [[20, 7], [65, 7], [20, 49], [65, 49]];
  const espacadores = (a, b, sobreTorre = false) => {
    for (const [x, y] of sobreTorre ? FUROS_TORRE : FUROS_PLACA) caixa(x - 2.2, y - 2.2, a, 4.4, 4.4, b - a, METAL, "rgba(0,0,0,.25)");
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
  // A torre: gabinete escuro, frente (a face da direita) com baias de disco, botão de energia aceso pelo
  // estado e grade de ventilação; o topo brilha com a temperatura (35 °C pequeno, 75 °C grande).
  const torre = (z, n) => {
    const lv = nivel(n);
    const cor = COR[lv];
    const [x0, y0, w, d] = [14, 0, 57, 56];
    const x1 = x0 + w;
    const y1 = y0 + d;
    base(0, cor);
    for (const [fx, fy] of [[x0 + 5, y0 + 5], [x1 - 9, y0 + 5], [x0 + 5, y1 - 9], [x1 - 9, y1 - 9]]) caixa(fx, fy, 0, 4, 4, z, PRETO, "rgba(0,0,0,.3)");
    caixa(x0, y0, z, w, d, TORRE_ALTURA, CAIXA, "rgba(0,0,0,.45)");
    const topoZ = z + TORRE_ALTURA;
    const frente = (ya, yb, za, zb, fill, stroke = "none", sw = 1, op = 1) =>
      poly([P(x1, ya, za), P(x1, yb, za), P(x1, yb, zb), P(x1, ya, zb)], fill, stroke, sw, op);
    if (n.online) {
      const t = n.temperature_celsius ?? 45;
      const raio = 16 + Math.max(0, Math.min(1, (t - 35) / 40)) * 24;
      const c = P(x0 + w / 2, y0 + d / 2, topoZ);
      raiz.append(svg("circle", { cx: c[0], cy: c[1], r: raio.toFixed(1), fill: `url(#calor-${lv})` }));
    }
    // Baia do leitor (em cima) e três baias de disco (a de baixo guarda o HDD de backup).
    frente(y0 + 5, y1 - 5, topoZ - 9, topoZ - 4, BAIA, "rgba(190,255,170,.25)", 0.7);
    for (let i = 0; i < 3; i += 1) {
      const zb = topoZ - 17 - i * 7;
      frente(y0 + 5, y1 - 5, zb - 5, zb, BAIA, "rgba(190,255,170,.18)", 0.7);
      frente(y0 + 8, y0 + 18, zb - 3.4, zb - 1.6, "#2e332c");
    }
    // Grade de ventilação na base da frente.
    for (let i = 0; i < 4; i += 1) frente(y0 + 8, y1 - 8, z + 3 + i * 1.8, z + 3.8 + i * 1.8, "#0b0c0a", "none", 1, 0.9);
    // Botão de energia: o LED mostra o estado do nó.
    const led = P(x1, y1 - 9, topoZ - 6.5);
    raiz.append(svg("circle", { cx: led[0], cy: led[1], r: 6.5, fill: cor, opacity: 0.22 }));
    raiz.append(svg("circle", { cx: led[0], cy: led[1], r: 2.3, fill: cor }));
  };
  const chao = P(42, 28, 0);
  raiz.append(svg("ellipse", { cx: chao[0], cy: chao[1] + 3, rx: 120, ry: 64, fill: "url(#chao)" }));
  if (!pecas.some((c) => c.tipo === "torre")) base(0, "#4a5a42"); // a torre desenha a própria base
  pecas.forEach((c) => {
    if (c.tipo === "torre") {
      torre(c.z, c.n);
    } else {
      espacadores(c.de, c.z - 3, c.sobreTorre);
      placa(c.z, c.n);
    }
  });
  const ultima = pecas[pecas.length - 1];
  if (ultima?.tipo === "placa") espacadores(ultima.topo, ultima.topo + 10.4);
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
    // Na V3 o hub da V2 não roda: liga o diálogo aqui (idempotente; na V2 o main.js já ligou).
    if (comHistorico) bindNodeDetail();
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
