// Registro central de ações (NUC-04). Tudo que dá para fazer pelo teclado ou pela paleta Ctrl+K
// passa por aqui: um lugar só para saber o título, o atalho, em quais sistemas vale e se pede PIN.
// Módulo puro (sem DOM): a busca difusa é testada em tests/web/shell.test.mjs.

/**
 * @typedef {{id: string, titulo: string, grupo?: string, atalho?: string, sistemas?: string[],
 *            exigePin?: boolean, palavras?: string, executar: Function}} Acao
 */

export function criarRegistro() {
  const mapa = new Map();
  const ouvintes = new Set();
  return {
    registrar(acao) {
      if (!/^[a-z0-9:._-]{1,60}$/.test(acao.id)) throw new Error(`id de ação inválido: ${acao.id}`);
      mapa.set(acao.id, acao);
      return () => mapa.delete(acao.id);
    },
    obter: (id) => mapa.get(id),
    todas: () => [...mapa.values()],
    // Execução pelo Daniel (paleta, atalho). Os ouvintes (o gravador de macros, OFI-14) só ficam
    // sabendo do id; uma macro rodando chama acao.executar() direto e não se grava de novo.
    executar(id) {
      const acao = mapa.get(id);
      if (!acao) return undefined;
      for (const f of ouvintes) f(id);
      return acao.executar();
    },
    aoExecutar(fn) {
      ouvintes.add(fn);
      return () => ouvintes.delete(fn);
    },
  };
}

// "Missão" e "missao" casam: a busca ignora acento e caixa.
export function normalizar(texto) {
  return String(texto ?? "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();
}

/**
 * Pontua `consulta` contra `texto` (subsequência, como nos editores). 0 = não casa.
 * Bônus para início de palavra e letras seguidas; texto que começa com a consulta ganha mais.
 */
export function pontuar(consulta, texto) {
  const q = normalizar(consulta).replace(/\s+/g, "");
  const t = normalizar(texto);
  if (!q) return 1;
  let pontos = 0;
  let pos = -1;
  let seguidas = 0;
  for (const ch of q) {
    const achou = t.indexOf(ch, pos + 1);
    if (achou < 0) return 0;
    const inicioPalavra = achou === 0 || /[\s@/._:-]/.test(t[achou - 1]);
    seguidas = achou === pos + 1 ? seguidas + 1 : 0;
    pontos += 1 + (inicioPalavra ? 3 : 0) + seguidas * 2;
    pos = achou;
  }
  if (t.startsWith(normalizar(consulta).trim())) pontos += 10;
  return pontos;
}

/**
 * Filtra e ordena as ações para a paleta. Sem consulta: recentes primeiro, depois o resto.
 * Ações de outro sistema não aparecem (cada sistema tem as suas, mais as globais).
 */
export function buscar(consulta, acoes, { sistema = null, recentes = [], limite = 12 } = {}) {
  const valem = acoes.filter((a) => !a.sistemas || !sistema || a.sistemas.includes(sistema));
  const rank = new Map(recentes.map((id, i) => [id, recentes.length - i]));
  const comPontos = valem
    .map((a) => {
      const base = Math.max(pontuar(consulta, a.titulo), pontuar(consulta, `${a.grupo ?? ""} ${a.palavras ?? ""}`) * 0.6);
      return { a, p: base ? base + (rank.get(a.id) ?? 0) * (consulta ? 0.5 : 100) : 0 };
    })
    .filter((x) => x.p > 0);
  comPontos.sort((x, y) => y.p - x.p || x.a.titulo.localeCompare(y.a.titulo, "pt-BR"));
  return comPontos.slice(0, limite).map((x) => x.a);
}

// Recentes: o último usado vai para a frente, sem repetir, no máximo 20 (o servidor também limita).
export function lembrar(recentes, id, maximo = 20) {
  return [id, ...recentes.filter((x) => x !== id)].slice(0, maximo);
}
