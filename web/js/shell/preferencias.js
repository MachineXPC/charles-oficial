// Preferências do painel (NUC-30): ficam no servidor, por usuário, e valem em todas as janelas.
// A janela lê pela fonte "preferencias" do Store (relida quando o SSE avisa) e grava por aqui.
import { api } from "../api.js";
import { densidade } from "./edicao.js";

export async function gravar(chave, valor) {
  return api(`/api/v1/preferencias/${encodeURIComponent(chave)}`, { method: "PUT", body: { valor } });
}

/** Aplica tema, movimento, fonte e densidade na raiz da página (só atributos: a CSS faz o resto). */
export function aplicar(prefs, { sistema, edicao } = {}) {
  const raiz = document.documentElement;
  raiz.dataset.tema = prefs?.tema === "claro" ? "claro" : "escuro";
  if (prefs?.movimento === "reduzido") raiz.dataset.movimento = "reduzido";
  else delete raiz.dataset.movimento;
  if (Number.isInteger(prefs?.fonte)) raiz.style.setProperty("--fonte", `${prefs.fonte}px`);
  if (sistema) raiz.dataset.densidade = densidade(sistema, edicao, prefs?.densidade);
  document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", raiz.dataset.tema === "claro" ? "light" : "dark");
}

// Movimento reduzido vale se o sistema pede OU se o Daniel escolheu (cluster 3D e globo respeitam).
export function movimentoReduzido() {
  return document.documentElement.dataset.movimento === "reduzido" || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}
