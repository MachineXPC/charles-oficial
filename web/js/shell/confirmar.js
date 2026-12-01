// Confirmação SEM PIN (encerrar um agente, ações propostas pelo chat). Quando a matriz 6.7 pede PIN,
// use confirmarComPin (decidir.js).
import { h } from "../dom.js";

let ui = null;

function montar() {
  if (ui) return ui;
  const titulo = h("h2", { class: "dialog__title", id: "confirmar-titulo" });
  const aviso = h("p", { class: "muted" });
  const nao = h("button", { class: "btn btn--ghost", type: "button", value: "nao", text: "Cancelar" });
  const sim = h("button", { class: "btn btn--primary", type: "submit", value: "sim" });
  const form = h("form", { method: "dialog", class: "form" }, titulo, aviso, h("div", { class: "dialog__actions" }, nao, sim));
  const dialog = h("dialog", { class: "dialog", id: "confirmar-dialog", "aria-labelledby": "confirmar-titulo" }, form);
  document.body.append(dialog);
  nao.addEventListener("click", () => dialog.close("nao"));
  ui = { dialog, titulo, aviso, sim };
  return ui;
}

/** @returns {Promise<boolean>} */
export function confirmar({ titulo, aviso = "", botao = "Confirmar", perigo = false }) {
  const u = montar();
  u.titulo.textContent = titulo;
  u.aviso.textContent = aviso;
  u.aviso.hidden = !aviso;
  u.sim.textContent = botao;
  u.sim.className = `btn ${perigo ? "btn--perigo" : "btn--primary"}`;
  u.dialog.returnValue = "";
  u.dialog.showModal();
  u.sim.focus();
  return new Promise((resolve) => u.dialog.addEventListener("close", () => resolve(u.dialog.returnValue === "sim"), { once: true }));
}
