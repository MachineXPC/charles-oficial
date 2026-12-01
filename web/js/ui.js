// Peças visuais compartilhadas pelos painéis da bancada. Todo dado vira texto (h() do dom.js),
// nunca HTML: um nome de arquivo ou comando malicioso não vira código na tela.
import { h, svg } from "./dom.js";

// Cor de identidade de cada agente (estável pelo nome). Sem verde/âmbar/vermelho (são de estado)
// e sem ciano.
const CORES = ["#6aa8ff", "#c39bff", "#ff93b8", "#e0c58a", "#e8a87c", "#9aa3b5", "#b9a6ff", "#f0b6d0"];

export function corDoAgente(nome) {
  let hsh = 0;
  for (const ch of nome) hsh = (hsh * 31 + ch.codePointAt(0)) >>> 0;
  return CORES[hsh % CORES.length];
}

export function insignia(nome, pequena = false) {
  return h("span", {
    class: pequena ? "bd bd--s" : "bd",
    vars: { "--agent": corDoAgente(nome) },
    text: (nome[0] || "?").toUpperCase(),
    "aria-hidden": "true",
  });
}

export function chip(tom, texto, { vivo = false, titulo } = {}) {
  return h("span", { class: `pill pill--${tom}${vivo ? " pill--live" : ""}`, title: titulo }, h("i"), texto);
}

export const ESTADOS = {
  trabalhando: { tom: "g", texto: "trabalhando", vivo: true },
  aguardando: { tom: "a", texto: "esperando você" },
  ocioso: { tom: "n", texto: "ocioso" },
  sem_sinal: { tom: "a", texto: "sem sinal" },
  encerrado: { tom: "n", texto: "encerrado" },
};

export const RISCOS = {
  leitura: { tom: "n", texto: "só leitura" },
  normal: { tom: "n", texto: "normal" },
  alto: { tom: "a", texto: "risco alto" },
  irreversivel: { tom: "r", texto: "irreversível" },
};

export function plural(n, um, varios) {
  return `${n} ${n === 1 ? um : varios}`;
}

// Moldura de um painel: título, meta, botão de "abrir em janela própria" (só no hub) e corpo.
export function moldura({ id, titulo, tom = "", popout = true }) {
  const meta = h("span", { class: "meta" });
  const extra = h("span", { class: "ph__extra" });
  const pop = popout
    ? h("button", {
        class: "pop",
        type: "button",
        title: "Abrir em uma janela própria (outro monitor)",
        "aria-label": `Abrir ${titulo} em uma janela própria`,
        text: "⧉",
        on: { click: () => abrirSatelite(id) },
      })
    : null;
  const corpo = h("div", { class: "pbody" });
  const titleId = `t-${id}`;
  const sec = h(
    "section",
    { class: "panel", "aria-labelledby": titleId, "data-painel": id },
    h("header", { class: `ph${tom ? ` ph--${tom}` : ""}` }, h("h2", { id: titleId, text: titulo }), meta, h("span", { class: "sp" }), extra, pop),
    corpo,
  );
  return { sec, meta, extra, corpo, header: sec.firstChild };
}

// Cada painel é uma rota própria (/painel.html?p=<id>): o Electron (etapa 3) vai abrir estas mesmas
// URLs, uma por monitor.
export function abrirSatelite(id) {
  window.open(`/painel.html?p=${encodeURIComponent(id)}`, `charles-${id}`, "popup,width=980,height=720");
}

export function vazio(texto) {
  return h("p", { class: "empty", text: texto });
}

export function veuBloqueado() {
  // No hub, o teclado do PIN está na própria página; num satélite, vai para o hub e volta depois.
  const noHub = document.body.dataset.pagina === "hub";
  const link = noHub
    ? h("a", {
        href: "#desbloquear",
        text: "desbloqueie com o PIN",
        on: {
          click: (e) => {
            e.preventDefault();
            document.getElementById("unlock-secret")?.focus();
          },
        },
      })
    : h("a", { href: `/?voltar=${encodeURIComponent(location.pathname + location.search)}`, text: "desbloqueie com o PIN" });
  return h("p", { class: "veil" }, "Bloqueado · ", link, " para ver.");
}

export const LOGO = () =>
  svg(
    "svg",
    { viewBox: "0 0 34 34", "aria-hidden": "true" },
    svg("path", { d: "M17 3 30 10.5v13L17 31 4 23.5v-13Z", fill: "#1b2a16", stroke: "#7be05a", "stroke-width": "1.6" }),
    svg("path", { d: "M4 10.5 17 18l13-7.5M17 18v13", stroke: "#7be05a", "stroke-width": "1.6", fill: "none" }),
  );
