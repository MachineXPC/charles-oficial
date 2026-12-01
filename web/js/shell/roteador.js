// Visões dentro do palco (Ctrl+1…9) e o endereço (#visao). Puro: testado em Node.

/** Visão a mostrar: a do endereço, se existir; senão a atual; senão a primeira. */
export function escolherVisao(hash, ids, atual = null) {
  const pedida = String(hash ?? "").replace(/^#/, "");
  if (ids.includes(pedida)) return pedida;
  if (atual && ids.includes(atual)) return atual;
  return ids[0] ?? null;
}

/** Ctrl+N → N-ésima visão (1 a 9); fora da lista, null. */
export function visaoPorNumero(n, ids) {
  return Number.isInteger(n) && n >= 1 && n <= ids.length ? ids[n - 1] : null;
}
