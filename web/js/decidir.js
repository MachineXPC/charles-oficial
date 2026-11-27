// Confirmação com PIN (etapa 2): toda decisão pela bancada — aprovar, negar, responder, trocar o
// modo — pede o PIN (ou a senha, sem PIN cadastrado). Funciona no hub e nos satélites; o servidor
// garante que só a primeira decisão vale.
import { ApiError } from "./api.js";
import { h } from "./dom.js";

let ui = null;

function montar() {
  if (ui) return ui;
  const titulo = h("h2", { class: "dialog__title", id: "pin-title" });
  const detalhe = h("pre", { class: "pin__detalhe" });
  const aviso = h("p", { class: "pin__aviso", role: "alert" });
  const resposta = h("input", { id: "pin-resposta", maxlength: "500", autocomplete: "off", placeholder: "Sua resposta…" });
  const campoResposta = h("label", { class: "field" }, h("span", { class: "field__label", text: "Resposta" }), resposta);
  const rotulo = h("span", { class: "field__label", text: "PIN" });
  const segredo = h("input", { id: "pin-segredo", type: "password", autocomplete: "off", maxlength: "256", required: true });
  const msg = h("p", { class: "form__msg", role: "alert", "aria-live": "assertive" });
  const cancelar = h("button", { class: "btn btn--ghost", type: "button", text: "Cancelar" });
  const confirmar = h("button", { class: "btn btn--primary", type: "submit", text: "Confirmar" });
  const form = h(
    "form",
    { class: "form", novalidate: true },
    titulo,
    detalhe,
    aviso,
    campoResposta,
    h("label", { class: "field" }, rotulo, segredo),
    msg,
    h("div", { class: "dialog__actions" }, cancelar, confirmar),
  );
  const dialog = h("dialog", { class: "dialog dialog--pin", id: "pin-dialog", "aria-labelledby": "pin-title" }, form);
  document.body.append(dialog);
  cancelar.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    segredo.value = "";
    resposta.value = "";
  });
  ui = { dialog, form, titulo, detalhe, aviso, campoResposta, resposta, rotulo, segredo, msg, confirmar, executar: null };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!segredo.value) return;
    if (!ui.campoResposta.hidden && !resposta.value.trim()) {
      msg.textContent = "Escreva a resposta.";
      return;
    }
    msg.textContent = "";
    confirmar.disabled = true;
    try {
      await ui.executar(segredo.value, resposta.value.trim());
      dialog.close();
    } catch (err) {
      segredo.value = "";
      msg.textContent = err.message;
      // Alguém decidiu primeiro (outro monitor ou o terminal): fecha sozinho.
      if (err instanceof ApiError && err.status === 409) setTimeout(() => dialog.open && dialog.close(), 1800);
      if (err instanceof ApiError && err.status === 401 && err.message.includes("Sessão encerrada")) {
        setTimeout(() => location.replace("/"), 1500);
      }
    } finally {
      confirmar.disabled = false;
    }
  });
  return ui;
}

/**
 * Abre a confirmação. `executar(segredo, resposta)` faz a chamada à API; um erro fica na janela.
 * @param {{titulo: string, detalhe?: string, aviso?: string, perigo?: boolean, pedirResposta?: boolean,
 *          resposta?: string, temPin: boolean, botao: string, executar: Function}} o
 */
export function confirmarComPin(o) {
  const u = montar();
  u.titulo.textContent = o.titulo;
  u.detalhe.textContent = o.detalhe ?? "";
  u.detalhe.hidden = !o.detalhe;
  u.aviso.textContent = o.aviso ?? "";
  u.aviso.hidden = !o.aviso;
  u.dialog.classList.toggle("dialog--perigo", Boolean(o.perigo));
  u.campoResposta.hidden = !o.pedirResposta;
  u.resposta.value = o.resposta ?? "";
  u.rotulo.textContent = o.temPin ? "PIN" : "Senha (sem PIN cadastrado)";
  u.segredo.setAttribute("inputmode", o.temPin ? "numeric" : "text");
  u.confirmar.textContent = o.botao;
  u.confirmar.className = `btn ${o.perigo ? "btn--perigo" : "btn--primary"}`;
  u.msg.textContent = "";
  u.executar = o.executar;
  u.dialog.showModal();
  (o.pedirResposta && !o.resposta ? u.resposta : u.segredo).focus();
}
