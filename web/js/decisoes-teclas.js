// CAB-21: atalhos da fila "Esperando você" (puro, testado em Node). Só valem com o foco DENTRO da
// fila e fora de campo de texto; cada decisão continua abrindo a janela do PIN (R3).
//   J/K  próximo/anterior     A  aprovar (permissão)     N  negar / dispensar
//   R    responder com a opção em destaque (pergunta)    E  responder com texto livre (pergunta)
// "Editar" um pedido de permissão não existe: o Claude Code não deixa mudar o comando pedido.

export const DICA_TECLAS = "J/K navegar · A aprovar · N negar · R responder · E outra resposta";

/**
 * @param {{key: string, ctrlKey?: boolean, altKey?: boolean, metaKey?: boolean}} ev
 * @param {{tipo: string, opcoes: string[]}|null} d  a decisão em destaque
 * @param {number} i  índice dela; @param {number} total
 * @returns {null | {mover: number} | {escolha: "aprovar"|"negar"|"responder", resposta?: string}}
 */
export function teclaDaFila(ev, d, i, total) {
  if (ev.ctrlKey || ev.altKey || ev.metaKey || !ev.key || ev.key.length !== 1) return null;
  const k = ev.key.toLowerCase();
  if (k === "j") return total ? { mover: Math.min(i + 1, total - 1) } : null;
  if (k === "k") return total ? { mover: Math.max(i - 1, 0) } : null;
  if (!d) return null;
  const pergunta = d.tipo === "pergunta";
  if (k === "a") return pergunta ? null : { escolha: "aprovar" };
  if (k === "n") return { escolha: "negar" };
  if (k === "r") return pergunta ? { escolha: "responder", resposta: d.opcoes?.[0] ?? "" } : null;
  if (k === "e") return pergunta ? { escolha: "responder", resposta: "" } : null;
  return null;
}

/** Tecla vinda de um campo de texto (ou de uma janela aberta) não é atalho. */
export function ehCampo(alvo) {
  const tag = alvo?.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(alvo?.isContentEditable) || Boolean(alvo?.closest?.("dialog"));
}
