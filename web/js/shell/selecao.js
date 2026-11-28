// Seleção compartilhada entre janelas (NUC-29): o agente selecionado num monitor vale nos outros.
// Usa BroadcastChannel (mesmo navegador/app, mesma origem); não passa pelo servidor porque é só
// estado de tela. Decisões continuam no servidor ("o primeiro clique vence").
const CANAL = "charles-selecao";
const TIPOS = new Set(["agente", "missao", "arquivo"]);

let atual = null;
const ouvintes = new Set();
const canal = "BroadcastChannel" in globalThis ? new BroadcastChannel(CANAL) : null;

function valida(sel) {
  return sel === null || (sel && TIPOS.has(sel.tipo) && typeof sel.id === "string" && /^[\w.@/:-]{1,200}$/.test(sel.id));
}

function avisar() {
  for (const fn of ouvintes) fn(atual);
}

canal?.addEventListener("message", (e) => {
  if (!valida(e.data)) return; // nada de outra origem chega aqui, mas a forma é conferida mesmo assim
  atual = e.data;
  avisar();
});

export function selecionar(sel) {
  if (!valida(sel)) return;
  atual = sel;
  canal?.postMessage(sel);
  avisar();
}

export function selecionado(tipo = "agente") {
  return atual?.tipo === tipo ? atual.id : null;
}

export function aoMudar(fn) {
  ouvintes.add(fn);
  return () => ouvintes.delete(fn);
}

// Os painéis da V2 avisam por evento (charles:selecionar); o shell repassa para as outras janelas.
window.addEventListener("charles:selecionar", (e) => selecionar(e.detail));
