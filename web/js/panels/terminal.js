import { $, h } from "../dom.js";
import { ago } from "../format.js";

let demo = false;
let activityHandler = () => {};

export function configureTerminal(isDemo, onActivity) {
  demo = isDemo;
  activityHandler = onActivity;
  $("btn-terminal-reload").addEventListener("click", () => {
    unmountTerminal();
    mountTerminal();
  });
  $("btn-terminal-max").addEventListener("click", (e) => {
    const panel = $("terminal-panel");
    const max = panel.classList.toggle("is-max");
    e.currentTarget.setAttribute("aria-pressed", String(max));
    e.currentTarget.textContent = max ? "Recolher" : "Expandir";
  });
}

export function mountTerminal() {
  const slot = $("terminal-slot");
  if (slot.firstChild) return;
  if (demo) {
    slot.append(
      h(
        "div",
        { class: "terminal__placeholder" },
        h("strong", { text: "Terminal do Claude" }),
        "No Pi Backend, aqui aparece a sessão persistente do Claude Code (tmux + ttyd). ",
        "No modo demo não há terminal real.",
      ),
    );
    return;
  }
  const frame = h("iframe", {
    src: "/terminal/",
    title: "Terminal do Claude (sessão persistente)",
    referrerpolicy: "no-referrer",
  });
  // Mesma origem: dá para perceber digitação dentro do terminal e adiar o bloqueio automático.
  frame.addEventListener("load", () => {
    try {
      const doc = frame.contentDocument;
      for (const ev of ["keydown", "pointerdown", "wheel"]) doc.addEventListener(ev, activityHandler, { passive: true });
    } catch {
      // se não for possível, o bloqueio por inatividade considera só a página principal
    }
  });
  slot.append(frame);
}

export function unmountTerminal() {
  // Remover o iframe fecha o WebSocket: com a tela bloqueada, o terminal fica realmente inacessível.
  $("terminal-slot").replaceChildren();
  $("terminal-panel").classList.remove("is-max");
}

export function renderAssistantMeta(assistant) {
  const text =
    assistant.running === true
      ? `sessão ativa ${assistant.since ? ago(assistant.since) : ""}`
      : assistant.running === false
        ? "sessão do Claude parada"
        : "";
  $("terminal-state").textContent = text;
}
