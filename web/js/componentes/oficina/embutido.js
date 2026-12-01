// Moldura comum do editor e do terminal embutidos (OFI-01/02). Segurança:
// - testa o endereço antes de abrir (falha = aviso claro);
// - bloqueou a tela: o iframe SAI da página (fecha o WebSocket; nada fica acessível por trás do véu);
// - só abre quando o componente fica visível (o code-server pesa; R12) ou quando você pede.
import { h } from "../../dom.js";
import { moldura, veuBloqueado } from "../../ui.js";
import { EMBUTIDOS, avisoDoStatus } from "./embutidos.js";

function aviso({ titulo, texto }, tentar) {
  return h(
    "div",
    { class: "terminal__placeholder" },
    h("strong", { text: titulo }),
    texto,
    tentar ? h("p", {}, h("button", { class: "btn btn--small", type: "button", text: "Tentar de novo", on: { click: tentar } })) : null,
  );
}

/** `endereco()` dá a URL a abrir (o editor muda com a pasta). Devolve {m, abrir(forcar), fechar}. */
export function montarEmbutido(store, tipo, { id, titulo, endereco }) {
  const cfg = EMBUTIDOS[tipo];
  const m = moldura({ id, titulo, popout: false });
  const slot = h("div", { class: "embutido", "data-embutido": tipo });
  m.corpo.append(slot);
  let seq = 0;
  let aberto = null; // endereço do iframe que está na página

  const fechar = () => {
    seq += 1;
    aberto = null;
    slot.replaceChildren();
  };

  const abrir = async (forcar = false) => {
    if (store.bloqueada) {
      fechar();
      slot.replaceChildren(veuBloqueado());
      return;
    }
    const url = endereco();
    if (aberto === url && !forcar) return;
    const minha = ++seq;
    slot.replaceChildren(aviso({ titulo: "Conectando…", texto: "" }));
    const demo = Boolean(store.me?.demo);
    let status = 0;
    if (!demo) {
      try {
        status = (await fetch(cfg.teste, { credentials: "same-origin", cache: "no-store" })).status;
      } catch {
        status = 0;
      }
    }
    if (minha !== seq) return; // bloqueou ou trocou de pasta enquanto testava
    const problema = avisoDoStatus(tipo, status, { demo });
    if (problema) {
      aberto = null;
      slot.replaceChildren(aviso(problema, demo ? null : () => abrir(true)));
      return;
    }
    const frame = h("iframe", { src: url, title: cfg.titulo, referrerpolicy: "no-referrer" });
    // Mesma origem: digitar dentro do iframe conta como atividade (adia o bloqueio automático).
    frame.addEventListener("load", () => {
      try {
        const avisar = () => document.dispatchEvent(new CustomEvent("charles:atividade"));
        for (const ev of ["keydown", "pointerdown", "wheel"]) frame.contentDocument.addEventListener(ev, avisar, { passive: true });
      } catch {
        // sem acesso ao documento: o bloqueio por inatividade considera só a página principal
      }
    });
    aberto = url;
    slot.replaceChildren(frame);
  };

  const visivel = () => m.sec.isConnected && m.sec.offsetParent !== null;
  store.on("me", () => {
    if (store.bloqueada) {
      fechar();
      slot.replaceChildren(veuBloqueado());
    } else if (aberto === null && visivel()) {
      abrir();
    }
  });
  if (typeof IntersectionObserver === "function") {
    new IntersectionObserver((itens) => itens.some((i) => i.isIntersecting) && abrir()).observe(m.sec);
  }
  return { m, abrir, fechar };
}
