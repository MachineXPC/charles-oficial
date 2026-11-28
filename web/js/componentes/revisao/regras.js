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

// ------------------------------------------------------------------ árvore marcada
// O hook descreve as ferramentas de arquivo como "<Ferramenta> <caminho relativo à worktree>"
// (`descrever` em scripts/agentes/charles_hook.py). Só esse formato conta; o resto do log é ignorado.
const TOQUE = /^(Read|Edit|Write|MultiEdit|NotebookEdit) (\S.*)$/;
const LEITURA = new Set(["Read"]);
export const ARVORE_MAX = 300;

function normalizar(caminho) {
  const c = String(caminho).trim().replace(/…$/, "");
  return c.startsWith("./") ? c.slice(2) : c;
}

/** Fora da worktree: caminho absoluto ou que sobe com "..". Mostrado à parte, nunca misturado. */
export function foraDaWorktree(caminho) {
  return caminho.startsWith("/") || /^[A-Za-z]:[\\/]/.test(caminho) || caminho.split("/").includes("..");
}

/**
 * Junta log (lido/editado pelo agente), diff (o que mudou de fato, inclusive por Bash) e travas.
 * Devolve uma lista ordenada de arquivos com as marcas; `cortado` se passou de ARVORE_MAX.
 */
export function marcarArquivos({ linhas = [], diff = null, travas = [] } = {}) {
  const mapa = new Map();
  const pegar = (caminho) => {
    const c = normalizar(caminho);
    if (!c) return null;
    if (!mapa.has(c)) mapa.set(c, { caminho: c, lido: 0, editado: 0, alterado: false, novo: false, apagado: false, travado: false, travadoTocado: false, fora: foraDaWorktree(c) });
    return mapa.get(c);
  };
  for (const l of linhas) {
    const m = TOQUE.exec(String(l?.texto ?? ""));
    if (!m) continue;
    const a = pegar(m[2]);
    if (a) a[LEITURA.has(m[1]) ? "lido" : "editado"] += 1;
  }
  for (const arq of diff?.arquivos ?? []) {
    const a = pegar(arq.caminho);
    if (!a) continue;
    a.alterado = true;
    a.novo = Boolean(arq.novo);
    a.apagado = Boolean(arq.apagado);
  }
  const tocados = new Set((diff?.travados_tocados ?? []).map(normalizar));
  for (const t of travas) {
    const a = pegar(t.caminho);
    if (a) a.travado = true;
  }
  for (const a of mapa.values()) a.travadoTocado = tocados.has(a.caminho);
  const todos = [...mapa.values()].sort((x, y) => (x.fora === y.fora ? x.caminho.localeCompare(y.caminho) : x.fora ? 1 : -1));
  return { arquivos: todos.slice(0, ARVORE_MAX), cortado: todos.length > ARVORE_MAX };
}

/** Marcas curtas de um arquivo, na ordem em que aparecem na tela. `tom` só usa os tokens (g/a/r/n). */
export function marcasDe(a) {
  const m = [];
  if (a.travadoTocado) m.push({ texto: "travado e mudou", tom: "r" });
  else if (a.travado) m.push({ texto: "travado", tom: "a" });
  if (a.apagado) m.push({ texto: "apagado", tom: "r" });
  else if (a.novo) m.push({ texto: "novo", tom: "g" });
  else if (a.alterado) m.push({ texto: "mudou", tom: "g" });
  if (a.editado) m.push({ texto: `editou ${a.editado}×`, tom: "n" });
  if (a.lido) m.push({ texto: `leu ${a.lido}×`, tom: "n" });
  if (a.alterado && !a.editado) m.push({ texto: "mudou sem Edit/Write", tom: "a" });
  return m;
}

/**
 * Árvore de pastas a partir da lista de arquivos (pastas antes de arquivos, em ordem alfabética).
 * Os de fora da worktree ficam num nó próprio, com o caminho inteiro como nome.
 */
export function montarArvore(arquivos) {
  const raiz = { nome: "", pastas: new Map(), arquivos: [] };
  const fora = [];
  for (const a of arquivos) {
    if (a.fora) {
      fora.push({ nome: a.caminho, arquivo: a });
      continue;
    }
    const partes = a.caminho.split("/").filter(Boolean);
    let no = raiz;
    for (const p of partes.slice(0, -1)) {
      if (!no.pastas.has(p)) no.pastas.set(p, { nome: p, pastas: new Map(), arquivos: [] });
      no = no.pastas.get(p);
    }
    no.arquivos.push({ nome: partes.at(-1) ?? a.caminho, arquivo: a });
  }
  const fechar = (no) => ({
    nome: no.nome,
    pastas: [...no.pastas.values()].sort((x, y) => x.nome.localeCompare(y.nome)).map(fechar),
    arquivos: no.arquivos.sort((x, y) => x.nome.localeCompare(y.nome)),
  });
  return { ...fechar(raiz), fora };
}

/** A decisão pendente que o cartão mostra: a mais antiga do agente da Cabine (ou a mais antiga de todas). */
export function decisaoDoCartao(pendentes, agente) {
  const lista = [...(pendentes ?? [])].sort((a, b) => String(a.criada_em).localeCompare(String(b.criada_em)));
  return lista.find((d) => d.agente === agente) ?? lista[0] ?? null;
}
