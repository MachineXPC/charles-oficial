// Editor (etapa 4): o code-server (VS Code no navegador, com terminais) da máquina dos agentes,
// servido pelo Caddy em /editor/ com a mesma checagem do terminal do Claude. Cada agente trabalha
// no próprio worktree: "Abrir no editor" num agente abre a pasta dele aqui.
import { $, h } from "../dom.js";

let demo = false;
let pasta = "";
let seq = 0;

function aviso(titulo, texto) {
  return h("div", { class: "terminal__placeholder" }, h("strong", { text: titulo }), texto);
}

export function configurarEditor(isDemo) {
  demo = isDemo;
  $("editor-abrir").addEventListener("click", () => abrirEditor($("editor-pasta").value, true));
  $("editor-janela").addEventListener("click", () => {
    window.open(enderecoEditor(pasta), "charles-editor", "noopener");
  });
}

function enderecoEditor(p) {
  return p ? `/editor/?folder=${encodeURIComponent(p)}` : "/editor/";
}

export function listarPastas(agentes) {
  const sel = $("editor-pasta");
  const atual = sel.value || pasta;
  const pastas = [...new Set(agentes.map((a) => a.worktree).filter(Boolean))];
  sel.replaceChildren(
    h("option", { value: "", text: "pasta padrão do editor" }),
    ...pastas.map((p) => h("option", { value: p, text: p, selected: p === atual ? "" : null })),
  );
}

export async function abrirEditor(novaPasta = pasta, recarregar = false) {
  const slot = $("editor-slot");
  if (novaPasta !== pasta) recarregar = true;
  pasta = novaPasta;
  if (slot.firstChild && !recarregar) return;
  const minha = ++seq;
  slot.replaceChildren(aviso("Conectando ao editor…", ""));
  if (demo) {
    slot.replaceChildren(
      aviso(
        "Editor (code-server)",
        "Na instalação real, aqui abre o VS Code da máquina dos agentes, já na pasta do agente escolhido. No modo demo não há editor.",
      ),
    );
    return;
  }
  // Testa antes de abrir: uma falha vira um aviso claro, não um quadro branco.
  let status = 0;
  try {
    status = (await fetch("/editor/healthz", { credentials: "same-origin", cache: "no-store" })).status;
  } catch {
    status = 0;
  }
  if (minha !== seq) return;
  if (status !== 200) {
    slot.replaceChildren(
      status === 401 || status === 403
        ? aviso("Editor bloqueado", "Sua sessão expirou ou a tela está bloqueada.")
        : aviso(
            "Editor ainda não ligado",
            "Instale o code-server na máquina dos agentes e defina CHARLES_EDITOR_UPSTREAM no cluster.env (guia: docs/EDITOR.md).",
          ),
    );
    return;
  }
  slot.replaceChildren(
    h("iframe", { src: enderecoEditor(pasta), title: "Editor (code-server)", referrerpolicy: "no-referrer" }),
  );
}

// Bloqueio de tela: o editor sai da página (fecha as conexões dele).
export function fecharEditor() {
  seq += 1;
  $("editor-slot").replaceChildren();
}
