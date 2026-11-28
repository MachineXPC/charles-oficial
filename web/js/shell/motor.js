// Parte de DOM do motor de layout: transforma um manifesto validado em grade, áreas e palco.
// A grade se adapta à LARGURA DO CONTÊINER (não ao "tipo de monitor"): cheia, compacta ou estreita.
import { montarComponente } from "../componentes/index.js";
import { h } from "../dom.js";
import { escolherGrade, validarManifesto } from "./layout.js";
import { escolherVisao } from "./roteador.js";

function aplicarGrade(el, grade) {
  el.style.setProperty("grid-template-columns", grade.colunas);
  el.style.setProperty("grid-template-rows", grade.linhas ?? "minmax(0, 1fr)");
  el.style.setProperty("grid-template-areas", grade.areas.map((l) => `"${l}"`).join(" "));
}

/**
 * @returns {{el: HTMLElement, visoes: {id: string, titulo: string}[], mostrar: (id: string) => void,
 *            atual: () => string}}
 */
export function montarLayout(m, store) {
  const erros = validarManifesto(m);
  if (erros.length) throw new Error(`manifesto ${m?.sistema}.${m?.edicao}.${m?.tela ?? ""} inválido: ${erros.join("; ")}`);

  const grade = h("div", { class: "v3-grade", "data-sistema": m.sistema, "data-edicao": m.edicao, "data-tela": m.tela ?? "" });
  const areas = new Map();
  for (const [nome, area] of Object.entries(m.areas)) {
    const el = h("div", { class: `v3-area v3-area--${nome}`, "data-area": nome });
    el.style.setProperty("grid-area", nome);
    if (nome !== "palco") for (const c of area.componentes) el.append(montarComponente(c.c, store, c));
    areas.set(nome, el);
    grade.append(el);
  }

  // ---------------------------------------------------------------- palco com visões
  const palco = areas.get("palco");
  const visoes = m.areas.palco.visoes;
  const abas = h("div", { class: "v3-abas", role: "tablist", "aria-label": "Visões do palco" });
  const corpo = h("div", { class: "v3-palco" });
  const montadas = new Map();
  let atual = null;
  const botoes = visoes.map((v, i) =>
    h("button", {
      type: "button",
      role: "tab",
      class: "v3-aba",
      id: `aba-${v.id}`,
      "data-visao": v.id,
      "aria-controls": `visao-${v.id}`,
      title: `${v.titulo} (Ctrl+${i + 1})`,
      text: v.titulo,
      on: { click: () => (location.hash = `#${v.id}`) },
    }),
  );
  abas.append(...botoes);
  palco.append(abas, corpo);

  const mostrar = (id) => {
    const alvo = escolherVisao(id, visoes.map((v) => v.id), atual);
    if (!alvo) return;
    atual = alvo;
    if (!montadas.has(alvo)) {
      // Montada só quando aparece a primeira vez (peso do front, R12), e mantida depois.
      const v = visoes.find((x) => x.id === alvo);
      const sec = h("div", { class: "v3-visao", id: `visao-${alvo}`, role: "tabpanel", "aria-labelledby": `aba-${alvo}`, "data-visao": alvo });
      for (const c of v.componentes) sec.append(montarComponente(c.c, store, c));
      montadas.set(alvo, sec);
      corpo.append(sec);
    }
    for (const [vid, sec] of montadas) sec.hidden = vid !== alvo;
    for (const b of botoes) b.setAttribute("aria-selected", String(b.dataset.visao === alvo));
  };

  // ---------------------------------------------------------------- grade conforme a largura
  const alternar = h("button", {
    type: "button",
    class: "btn btn--small v3-paineis",
    text: "Painéis",
    title: "Mostrar os outros painéis desta tela por cima do palco",
    "aria-expanded": "false",
    on: {
      click: () => {
        const aberto = grade.classList.toggle("is-sobreposto");
        alternar.setAttribute("aria-expanded", String(aberto));
      },
    },
  });
  abas.append(h("span", { class: "sp" }), alternar);
  let tipoAtual = null;
  const ajustar = (largura) => {
    const { tipo, grade: g } = escolherGrade(m, largura);
    if (tipo === tipoAtual) return;
    tipoAtual = tipo;
    grade.dataset.largura = tipo;
    aplicarGrade(grade, g);
    const visiveis = new Set(g.areas.flatMap((l) => l.trim().split(/\s+/)));
    for (const [nome, el] of areas) el.classList.toggle("is-fora", !visiveis.has(nome));
    alternar.hidden = visiveis.size === areas.size;
    if (alternar.hidden) grade.classList.remove("is-sobreposto");
  };
  ajustar(window.innerWidth);
  if ("ResizeObserver" in window) {
    new ResizeObserver((entradas) => ajustar(entradas[0].contentRect.width)).observe(grade);
  } else {
    window.addEventListener("resize", () => ajustar(grade.clientWidth || window.innerWidth));
  }

  return { el: grade, visoes: visoes.map(({ id, titulo }) => ({ id, titulo })), mostrar, atual: () => atual };
}
