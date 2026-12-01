// Regras puras da tela de auditoria (NUC-05) e da caixa-preta (NUC-09). O servidor valida tudo de
// novo (tamanhos, datas, painel desbloqueado); aqui só se monta a consulta e o texto.

/** Filtros do formulário → query string de GET /auditoria (campos vazios não vão). */
export function consultaDaAuditoria({ evento, texto, desde, ate, antes_de: antesDe, limite = 100 } = {}) {
  const q = new URLSearchParams();
  if (evento) q.set("evento", String(evento));
  const t = String(texto ?? "").trim();
  if (t) q.set("texto", t.slice(0, 100));
  // Datas do <input type=date> (dia local) → início do dia / fim do dia, em ISO com fuso.
  if (desde) q.set("desde", new Date(`${desde}T00:00:00`).toISOString());
  if (ate) q.set("ate", new Date(`${ate}T23:59:59`).toISOString());
  if (antesDe) q.set("antes_de", String(antesDe));
  q.set("limite", String(limite));
  return q.toString();
}

/** Resultado de GET /caixa-preta/verificar → uma frase. */
export function fraseVerificacao(v) {
  if (!v) return "";
  if (v.ok) return `Cadeia íntegra: ${v.conferidos} registro(s) conferido(s).`;
  return `Cadeia QUEBRADA no registro #${v.quebra_em}: ${v.motivo ?? "hash não confere"}. Algo mexeu no banco por fora do Charles.`;
}
