// Regras puras dos componentes da Cabine (testadas em Node, sem DOM).

const NOME = /^[a-z0-9][a-z0-9._-]{0,39}$/;

/** Classe CSS de uma linha do diff, pelo primeiro caractere. */
export function classeLinha(linha) {
  const c = linha.charAt(0);
  if (c === "+") return "diff__add";
  if (c === "-") return "diff__del";
  if (c === "\\") return "diff__meta";
  return "diff__ctx";
}

/**
 * Qual agente a Cabine mostra: o selecionado (em qualquer janela), se existir e tiver worktree;
 * senão o primeiro com worktree, dando preferência a quem está esperando você.
 */
export function agenteDaCabine(selecionado, agentes) {
  const lista = (agentes ?? []).filter((a) => a.worktree && NOME.test(a.nome));
  if (selecionado && lista.some((a) => a.nome === selecionado)) return selecionado;
  const esperando = lista.find((a) => a.estado === "aguardando");
  return (esperando ?? lista[0])?.nome ?? null;
}

/** "3 arquivos · 5 trechos · +12 −4" */
export function resumoDiff(diff) {
  let trechos = 0;
  let mais = 0;
  let menos = 0;
  for (const a of diff?.arquivos ?? []) {
    for (const t of a.trechos) {
      trechos += 1;
      mais += t.adicionadas;
      menos += t.removidas;
    }
  }
  const arquivos = diff?.arquivos?.length ?? 0;
  const s = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
  return `${s(arquivos, "arquivo", "arquivos")} · ${s(trechos, "trecho", "trechos")} · +${mais} −${menos}`;
}

/** Texto curto do resultado de uma verificação. */
export function situacaoVerificacao(r) {
  if (!r) return { tom: "n", texto: "não rodou" };
  if (r.tempo_esgotado) return { tom: "a", texto: `tempo esgotado (${Math.round(r.segundos)} s)` };
  if (r.ok) return { tom: "g", texto: `passou em ${r.segundos.toFixed(1)} s` };
  return { tom: "r", texto: `falhou (código ${r.codigo})` };
}

/** Os passos do plano do agente, com o que está em andamento e quantos foram feitos. */
export function progressoPlano(plano) {
  const passos = plano ?? [];
  const feitos = passos.filter((p) => p.estado === "feito").length;
  const atual = passos.findIndex((p) => p.estado === "fazendo");
  return { feitos, total: passos.length, atual };
}

/** A decisão pendente que o cartão mostra: a mais antiga do agente da Cabine (ou a mais antiga de todas). */
export function decisaoDoCartao(pendentes, agente) {
  const lista = [...(pendentes ?? [])].sort((a, b) => String(a.criada_em).localeCompare(String(b.criada_em)));
  return lista.find((d) => d.agente === agente) ?? lista[0] ?? null;
}
