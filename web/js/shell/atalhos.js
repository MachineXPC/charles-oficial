// Atalhos de teclado configuráveis (NUC-30). Os padrões ficam aqui; o Daniel muda pela preferência
// "atalhos" ({ação: tecla}) no servidor. Módulo puro: testado em tests/web/shell.test.mjs.

export const PADROES = {
  paleta: "Ctrl+K",
  "parar.pausar": "Ctrl+Shift+.",
  panico: "Ctrl+Shift+P",
  "chat.focar": "Ctrl+/",
  ...Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`visao.${i + 1}`, `Ctrl+${i + 1}`])),
};

// Mesmo formato que o servidor aceita (application/preferencias.py, _TECLA_RE).
const TECLA_RE = /^(Ctrl\+|Alt\+|Shift\+|Meta\+){0,3}[A-Za-z0-9.,;/[\]\\`'=+-]{1,10}$/;

// Pelo `code` (posição física) para que Shift+. continue sendo "." e não ">" em qualquer layout.
const POR_CODIGO = { Period: ".", Comma: ",", Slash: "/", Semicolon: ";", Backslash: "\\", Minus: "-", Equal: "=" };

export function teclaDoEvento(e) {
  let tecla;
  if (/^Key[A-Z]$/.test(e.code ?? "")) tecla = e.code.slice(3);
  else if (/^Digit[0-9]$/.test(e.code ?? "")) tecla = e.code.slice(5);
  else if (POR_CODIGO[e.code]) tecla = POR_CODIGO[e.code];
  else tecla = e.key?.length === 1 ? e.key.toUpperCase() : e.key;
  const partes = [];
  if (e.ctrlKey || e.metaKey) partes.push("Ctrl"); // Cmd no Mac vale como Ctrl
  if (e.altKey) partes.push("Alt");
  if (e.shiftKey) partes.push("Shift");
  partes.push(tecla);
  return partes.join("+");
}

/** Junta padrões e personalizados; devolve {porTecla, porAcao}. Personalizado inválido é ignorado. */
export function combinar(personalizados = {}) {
  const porAcao = { ...PADROES };
  for (const [acao, tecla] of Object.entries(personalizados ?? {})) {
    if (typeof tecla === "string" && TECLA_RE.test(tecla)) porAcao[acao] = tecla;
  }
  const porTecla = {};
  for (const [acao, tecla] of Object.entries(porAcao)) porTecla[normalizarTecla(tecla)] = acao;
  return { porTecla, porAcao };
}

export function normalizarTecla(tecla) {
  const partes = tecla.split("+").filter(Boolean);
  const fim = tecla.endsWith("++") ? "+" : partes.pop();
  const mods = new Set(partes.map((p) => (p === "Meta" ? "Ctrl" : p)));
  return [...["Ctrl", "Alt", "Shift"].filter((m) => mods.has(m)), fim.length === 1 ? fim.toUpperCase() : fim].join("+");
}

/**
 * Esc duas vezes seguidas (fora de campo de texto) = PARAR. Devolve uma função (tecla, agora) → bool
 * que diz se este Esc completou o par. Qualquer outra tecla no meio desfaz o par.
 */
export function detectorEscDuplo(janelaMs = 700) {
  let ultimo = -Infinity;
  return (tecla, agora) => {
    if (tecla !== "Escape") {
      ultimo = -Infinity;
      return false;
    }
    const par = agora - ultimo <= janelaMs;
    ultimo = par ? -Infinity : agora;
    return par;
  };
}

// Num campo de texto, Esc e letras são do campo; só atalhos com Ctrl passam.
export function ehCampoDeTexto(el) {
  if (!el) return false;
  const tag = el.tagName;
  return tag === "TEXTAREA" || tag === "SELECT" || (tag === "INPUT" && !["checkbox", "radio", "button", "submit"].includes(el.type)) || Boolean(el.isContentEditable);
}
