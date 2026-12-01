import { $, h } from "../dom.js";
import { ago } from "../format.js";

let demo = false;
let activityHandler = () => {};

export function configureTerminal(isDemo, onActivity) {
  demo = isDemo;
  activityHandler = onActivity;
  $("btn-terminal-reload").addEventListener("click", reconnect);
  $("btn-terminal-max").addEventListener("click", (e) => {
    const panel = $("terminal-panel");
    const max = panel.classList.toggle("is-max");
    e.currentTarget.setAttribute("aria-pressed", String(max));
    e.currentTarget.textContent = max ? "Recolher" : "Expandir";
  });
}

let mountSeq = 0;

function placeholder(title, text, retry = false) {
  const box = h("div", { class: "terminal__placeholder" }, h("strong", { text: title }), text);
  if (retry) {
    box.append(
      h("p", {}, h("button", { class: "btn btn--small", type: "button", text: "Tentar de novo", on: { click: reconnect } })),
    );
  }
  return box;
}

function unavailable(status) {
  if (status === 401 || status === 403) {
    return placeholder("Terminal bloqueado", "Sua sessão expirou ou a tela está bloqueada. Entre de novo.", true);
  }
  if (status === 404) {
    return placeholder(
      "Terminal não encontrado",
      "Abra o painel pelo endereço HTTPS do Caddy (ex.: https://charles.home.arpa); é ele que liga o terminal.",
      true,
    );
  }
  return placeholder(
    "Terminal sem resposta",
    "O ttyd não respondeu. No backend, veja: systemctl status charles-ttyd charles-claude",
    true,
  );
}

function reconnect() {
  unmountTerminal();
  mountTerminal();
}

export async function mountTerminal() {
  const slot = $("terminal-slot");
  if (slot.firstChild) return;
  if (demo) {
    slot.append(
      placeholder(
        "Terminal do Claude",
        "Na máquina principal, aqui aparece a sessão persistente do Claude Code (tmux + ttyd). No modo demo não há terminal real.",
      ),
    );
    return;
  }
  const seq = ++mountSeq;
  slot.append(placeholder("Conectando ao terminal…", ""));
  // Testa antes de abrir: assim uma falha vira uma mensagem clara, não um quadro branco.
  let status = 0;
  try {
    status = (await fetch("/terminal/", { credentials: "same-origin", cache: "no-store" })).status;
  } catch {
    status = 0;
  }
  if (seq !== mountSeq) return; // a tela mudou (ex.: bloqueou) enquanto testava
  slot.replaceChildren();
  if (status !== 200) {
    slot.append(unavailable(status));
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
  mountSeq += 1;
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
