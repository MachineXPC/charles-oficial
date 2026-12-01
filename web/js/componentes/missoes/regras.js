// Regras puras dos componentes da Missão (testadas em Node, sem DOM). O servidor confere tudo de
// novo: aqui é só para a tela mostrar o botão certo e não mandar formulário vazio.

export const COLUNAS = [
  { estado: "backlog", titulo: "Backlog" },
  { estado: "planejando", titulo: "Planejando" },
  { estado: "aguardando_plano", titulo: "Aguardando seu OK" },
  { estado: "executando", titulo: "Executando" },
  { estado: "pausada", titulo: "Pausada" },
  { estado: "em_revisao", titulo: "Em revisão" },
  { estado: "entregue", titulo: "Entregue" },
  { estado: "cancelada", titulo: "Cancelada" },
];
const ROTULO = Object.fromEntries(COLUNAS.map((c) => [c.estado, c.titulo]));
export const rotuloEstado = (e) => ROTULO[e] ?? e;

/** {estado: [missões]} na ordem das colunas; finais só com as 10 mais recentes (o quadro não cresce sem fim). */
export function agrupar(missoes, finaisMax = 10) {
  const g = Object.fromEntries(COLUNAS.map((c) => [c.estado, []]));
  for (const m of missoes ?? []) (g[m.estado] ??= []).push(m);
  for (const e of ["entregue", "cancelada"]) g[e] = g[e].slice(0, finaisMax);
  return g;
}

// Ações por estado, na mesma regra do domínio (domain/missoes.transicao). pin/confirmar seguem a
// matriz 6.7: aprovar plano e reverter pedem PIN; reverter e cancelar pedem confirmação.
const ACOES = {
  planejar: { rotulo: "Planejar", rota: "planejar", primaria: true },
  replanejar: { rotulo: "Pedir outro plano", rota: "planejar" },
  aprovar: { rotulo: "Aprovar o plano", rota: "aprovar-plano", pin: true, primaria: true },
  ajustar: { rotulo: "Pedir ajuste", rota: "ajustar", pedirTexto: true },
  aceitar: { rotulo: "Aceitar entrega", rota: "aceitar", primaria: true },
  pausar: { rotulo: "Pausar", rota: "pausar" },
  retomar: { rotulo: "Retomar", rota: "retomar", primaria: true },
  cancelar: { rotulo: "Cancelar", rota: "cancelar", confirmar: true },
  reverter: { rotulo: "Reverter (descartar a branch)", rota: "reverter", pin: true, confirmar: true, perigo: true },
};
const POR_ESTADO = {
  backlog: ["planejar", "cancelar"],
  planejando: ["pausar", "cancelar", "reverter"],
  aguardando_plano: ["aprovar", "replanejar", "cancelar", "reverter"],
  executando: ["pausar", "cancelar", "reverter"],
  pausada: ["retomar", "cancelar", "reverter"],
  em_revisao: ["aceitar", "ajustar", "cancelar", "reverter"],
  entregue: [],
  cancelada: [],
};

export function acoesPara(estado) {
  return (POR_ESTADO[estado] ?? []).map((id) => ({ id, ...ACOES[id] }));
}

/** Corpo do POST de uma ação (sem o PIN, que entra na janela do PIN). */
export function corpoDaAcao(acao, { segredo, texto } = {}) {
  const corpo = {};
  if (acao.pin) corpo.segredo = segredo;
  if (acao.confirmar) corpo.confirmar = true;
  if (acao.pedirTexto) corpo.instrucao = String(texto ?? "").trim();
  if (acao.rota === "pausar") corpo.motivo = null;
  return corpo;
}

const linhas = (t) =>
  String(t ?? "")
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
const lista = (t) =>
  String(t ?? "")
    .split(/[,\n]/)
    .map((x) => x.trim().replace(/\/+$/, ""))
    .filter(Boolean);
const inteiro = (t) => {
  const s = String(t ?? "").trim();
  return /^\d{1,6}$/.test(s) && Number(s) > 0 ? Number(s) : null;
};

// MIS-12: modelos de missão (preferência `modelos_missao`). Guardam o TEXTO do formulário; a missão
// criada a partir de um modelo passa pela mesma validação de sempre (e pelo portão do plano).
export const CAMPOS_MODELO = ["titulo", "objetivo", "criterios", "prioridade", "repositorio", "max_acoes", "max_minutos", "pastas", "ferramentas", "horario"];
export const MODELOS_MAX = 15;

/** Salva os valores do formulário como modelo `nome` (substitui um de mesmo nome). */
export function comModelo(modelos, nome, valores) {
  const n = String(nome ?? "").trim();
  const erros = [];
  if (!n || n.length > 40 || n.includes("\n")) erros.push("Nome do modelo: uma linha de até 40 caracteres.");
  const campos = Object.fromEntries(CAMPOS_MODELO.filter((k) => String(valores?.[k] ?? "") !== "").map((k) => [k, String(valores[k])]));
  // A prioridade sempre tem valor (é um select): o que conta é ter título ou objetivo.
  if (!campos.titulo && !campos.objetivo) erros.push("Preencha título ou objetivo antes de salvar como modelo.");
  const resto = (modelos ?? []).filter((m) => m.nome !== n);
  if (resto.length >= MODELOS_MAX) erros.push(`No máximo ${MODELOS_MAX} modelos.`);
  return { erros, modelos: erros.length ? (modelos ?? []) : [...resto, { nome: n, campos }] };
}

/** Valores para preencher o formulário: todos os campos, vazio quando o modelo não tem. */
export function valoresDoModelo(modelo) {
  return Object.fromEntries(CAMPOS_MODELO.map((k) => [k, String(modelo?.campos?.[k] ?? "")]));
}

/** MIS-13: resposta de GET /missoes/conflitos → frases para a tela. */
export function frasesDeConflito({ conflitos = [], sem_leitura = [] } = {}) {
  const frases = conflitos.map((c) => `${c.arquivo}: missões ${c.missoes.map((id) => `#${id}`).join(", ")}`);
  if (sem_leitura.length) frases.push(`Sem leitura da worktree: ${sem_leitura.map((id) => `#${id}`).join(", ")}`);
  return frases;
}

// MIS-11: recorrências. Os dois formatos do agendador do Core (domain/agenda.py), nada de cron.
const DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"];
const HORARIO_AGENDA = /^(diario|semanal)(?: (seg|ter|qua|qui|sex|sab|dom))? ([01]\d|2[0-3]):([0-5]\d)$/;

/** Texto digitado → {erro, horario} normalizado ("diario 08:00" | "semanal seg 08:00"). */
export function horarioDaRecorrencia(texto) {
  const t = String(texto ?? "").trim().toLowerCase().split(/\s+/).join(" ");
  const m = HORARIO_AGENDA.exec(t);
  const erro = "Use 'diario HH:MM' ou 'semanal <seg..dom> HH:MM'.";
  if (!m) return { erro, horario: null };
  if (m[1] === "semanal" && !m[2]) return { erro: `No semanal, diga o dia (${DIAS.join(", ")}).`, horario: null };
  if (m[1] === "diario" && m[2]) return { erro: "No diário não vai dia da semana.", horario: null };
  return { erro: null, horario: t };
}

/** Recorrências cuja missão-modelo é `mid`, as ligadas primeiro. */
export function recorrenciasDe(lista, mid) {
  return (lista ?? []).filter((r) => r.modelo_id === mid).sort((a, b) => Number(b.ativa) - Number(a.ativa) || a.id - b.id);
}

/** Uma linha para a tela: "semanal seg 08:00 · ligada · última vez criou #12". */
export function fraseRecorrencia(r) {
  return [r.horario, r.ativa ? "ligada" : "desligada", r.ultima_missao ? `última vez criou #${r.ultima_missao}` : "ainda não criou"].join(" · ");
}

// MIS-08: dependências. `arestas` = [[missão, depende_de], ...] como vem de GET /missoes.

/** {antes: missões de que `mid` depende, depois: missões que esperam `mid`}. */
export function dependenciasDe(arestas, missoes, mid) {
  const porId = new Map((missoes ?? []).map((m) => [m.id, m]));
  const pega = (ids) => ids.map((id) => porId.get(id) ?? { id, titulo: `#${id}`, estado: "?" });
  const lista = arestas ?? [];
  return { antes: pega(lista.filter(([a]) => a === mid).map(([, b]) => b)), depois: pega(lista.filter(([, b]) => b === mid).map(([a]) => a)) };
}

/** Chega de `de` até `ate` seguindo "depende de"? (o servidor confere de novo; aqui só some da lista). */
function alcanca(arestas, de, ate) {
  const vistos = new Set();
  const pilha = [de];
  while (pilha.length) {
    const x = pilha.pop();
    if (x === ate) return true;
    if (vistos.has(x)) continue;
    vistos.add(x);
    for (const [a, b] of arestas) if (a === x) pilha.push(b);
  }
  return false;
}

/** Missões que `mid` pode passar a esperar: não ela mesma, não as já ligadas, não canceladas, sem ciclo. */
export function candidatasADependencia(arestas, missoes, mid) {
  const ja = new Set((arestas ?? []).filter(([a]) => a === mid).map(([, b]) => b));
  return (missoes ?? []).filter((m) => m.id !== mid && !ja.has(m.id) && m.estado !== "cancelada" && !alcanca(arestas ?? [], m.id, mid));
}

/** GET /missoes/placar → pares [rótulo, valor] para a tela. */
export function linhasDoPlacar(p) {
  return [
    ["Entregues", String(p.entregues)],
    ["Canceladas", p.revertidas ? `${p.canceladas} (${p.revertidas} revertida(s))` : String(p.canceladas)],
    ["Ajustes pedidos (retrabalho)", String(p.ajustes)],
    ["Planos refeitos", String(p.replanejamentos)],
    ["Pausas automáticas", String(p.pausas_automaticas)],
    ["Até entregar (mediana)", p.horas_ate_entregar == null ? "n/d" : `${String(p.horas_ate_entregar).replace(".", ",")} h`],
  ];
}

/** Dias de GET /agentes/uso → uma linha por agente, somada, mais ativo primeiro. Tokens: n/d. */
export function usoPorAgente(dias) {
  const por = new Map();
  for (const d of dias ?? []) {
    const a = por.get(d.agente) ?? { acoes: 0, permissoes: 0, minutos: 0 };
    a.acoes += d.acoes;
    a.permissoes += d.permissoes;
    a.minutos += d.minutos_ativo;
    por.set(d.agente, a);
  }
  return [...por.entries()]
    .sort((x, y) => y[1].acoes - x[1].acoes || x[0].localeCompare(y[0]))
    .map(([nome, a]) => [nome, String(a.acoes), String(a.permissoes), String(Math.round(a.minutos)), "n/d"]);
}

/** "hoje 08:00", "amanhã 08:00" ou "seg 02/12 08:00" (hora local da janela). */
export function quandoAgenda(data, agora) {
  const hhmm = `${String(data.getHours()).padStart(2, "0")}:${String(data.getMinutes()).padStart(2, "0")}`;
  const dia = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const dif = Math.round((dia(data) - dia(agora)) / 86_400_000);
  if (dif === 0) return `hoje ${hhmm}`;
  if (dif === 1) return `amanhã ${hhmm}`;
  const sem = ["dom", "seg", "ter", "qua", "qui", "sex", "sab"][data.getDay()];
  return `${sem} ${String(data.getDate()).padStart(2, "0")}/${String(data.getMonth() + 1).padStart(2, "0")} ${hhmm}`;
}

// Radar (faixa da Missão): poucos números, sempre à vista. Só dados reais: sem métrica, "n/d".
const tomDe = (v, aviso, critico) => (v == null ? "n" : critico != null && v >= critico ? "r" : aviso != null && v >= aviso ? "a" : "g");
const pctOuNd = (v) => (v == null ? "n/d" : `${Math.round(v)}%`);

/** overview + uso (GET /agentes/uso) + dia de hoje (UTC, como o banco) → itens {rotulo, valor, tom}. */
export function itensDoRadar(ov, uso, hojeUtc) {
  const itens = [];
  const nos = ov?.nodes ?? [];
  const t = ov?.thresholds ?? {};
  const servidor = nos.find((n) => n.role === "principal") ?? nos.find((n) => n.role === "backend") ?? nos[0];
  if (servidor) {
    itens.push({ rotulo: "CPU", valor: pctOuNd(servidor.cpu_percent), tom: tomDe(servidor.cpu_percent, t.cpu_warning, null) });
    itens.push({ rotulo: "RAM", valor: pctOuNd(servidor.memory_percent), tom: tomDe(servidor.memory_percent, t.memory_warning, t.memory_critical) });
    itens.push({ rotulo: "disco", valor: pctOuNd(servidor.disk_percent), tom: tomDe(servidor.disk_percent, t.disk_warning, t.disk_critical) });
  }
  if (nos.length) {
    const on = nos.filter((n) => n.online === true).length;
    itens.push({ rotulo: "nós", valor: `${on}/${nos.length}`, tom: on === nos.length ? "g" : "a" });
  }
  if (uso) {
    itens.push({ rotulo: "agentes", valor: `${uso.ativos}/${uso.limite}`, tom: uso.ativos >= uso.limite ? "a" : "n" });
    const acoes = (uso.dias ?? []).filter((d) => d.dia === hojeUtc).reduce((s, d) => s + d.acoes, 0);
    itens.push({ rotulo: "hoje", valor: `${acoes} ações`, tom: "n" });
  }
  if (ov) {
    const alertas = ov.alerts ?? [];
    const tom = alertas.some((a) => a.severity === "critical") ? "r" : alertas.length ? "a" : "g";
    itens.push({ rotulo: "alertas", valor: String(alertas.length), tom });
  }
  return itens;
}

/** Formulário de nova missão → {erros, corpo} para POST /missoes. */
export function corpoDaMissao(f) {
  const erros = [];
  const titulo = String(f.titulo ?? "").trim();
  const objetivo = String(f.objetivo ?? "").trim();
  if (!titulo) erros.push("Dê um título.");
  if (!objetivo) erros.push("Descreva o objetivo.");
  const criterios = linhas(f.criterios);
  if (criterios.length > 20) erros.push("No máximo 20 critérios.");
  const horario = String(f.horario ?? "").trim();
  if (horario && !/^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$/.test(horario)) erros.push("Horário: HH:MM-HH:MM.");
  for (const [rotulo, v] of [["Máx. de ações", f.max_acoes], ["Máx. de minutos", f.max_minutos]]) {
    if (String(v ?? "").trim() && inteiro(v) === null) erros.push(`${rotulo}: número inteiro positivo.`);
  }
  const corpo = {
    titulo,
    objetivo,
    criterios,
    prioridade: ["baixa", "media", "alta"].includes(f.prioridade) ? f.prioridade : "media",
    repositorio: f.repositorio || null,
    max_acoes: inteiro(f.max_acoes),
    max_minutos: inteiro(f.max_minutos),
    coleira: { pastas: lista(f.pastas), ferramentas: lista(f.ferramentas), horario: horario || null },
  };
  return { erros, corpo };
}

/** "2/5 passos" a partir do plano do agente (lista de textos) e quantos estão feitos. */
export function progresso(plano, feitos = 0) {
  return plano?.length ? `${Math.min(feitos, plano.length)}/${plano.length} passos` : "sem plano";
}

/** Missão mostrada no detalhe: a selecionada (se existir), senão a que espera o Daniel, senão a primeira ativa. */
export function missaoEmFoco(selecionada, missoes) {
  const ms = missoes ?? [];
  if (selecionada && ms.some((m) => String(m.id) === String(selecionada))) return Number(selecionada);
  const espera = ms.find((m) => m.estado === "aguardando_plano" || m.estado === "em_revisao");
  if (espera) return espera.id;
  const ativa = ms.find((m) => !["entregue", "cancelada"].includes(m.estado));
  return ativa ? ativa.id : (ms[0]?.id ?? null);
}

/** Decisões que o modo aprovou sozinho (só leitura no autônomo, R2): "feito sozinho". */
export function feitasSozinho(decisoes, max = 30) {
  return (decisoes ?? []).filter((d) => String(d.resolvida_por ?? "").startsWith("modo")).slice(0, max);
}

// ------------------------------------------------------------------ mapa de impacto (MIS-14)
/**
 * Partes do repositório que a entrega toca: a pasta de primeiro nível de cada arquivo (ou "raiz"),
 * com quantos arquivos e linhas. É o que dá para afirmar sem adivinhar — nada de "serviço X cai",
 * porque o Charles não tem um mapa de pasta → serviço.
 */
export function partesAfetadas(arquivos) {
  const por = new Map();
  for (const a of arquivos ?? []) {
    const partes = String(a.caminho).split("/");
    const parte = partes.length > 1 ? `${partes[0]}/` : "raiz";
    const p = por.get(parte) ?? { parte, arquivos: 0, linhas: 0 };
    p.arquivos += 1;
    p.linhas += (a.adicionadas ?? 0) + (a.removidas ?? 0);
    por.set(parte, p);
  }
  return [...por.values()].sort((x, y) => y.linhas - x.linhas || x.parte.localeCompare(y.parte));
}

// ------------------------------------------------------------------ grafo de dependências (MIS-08)
export const GRAFO = { largura: 190, altura: 46, folgaX: 60, folgaY: 16, margem: 12, max: 60, tituloMax: 24 };
const TOM_NO = { executando: "g", planejando: "g", entregue: "g", aguardando_plano: "a", em_revisao: "a", pausada: "a" };

/**
 * Desenho do grafo: só as missões que aparecem em alguma dependência (as soltas viram uma contagem).
 * Coluna = maior caminho desde uma missão sem pré-requisito (pré-requisito à esquerda); dentro da
 * coluna, por id. O servidor já recusa ciclos; mesmo assim o laço tem teto (nunca trava a tela).
 * `arestas` vem de /missoes como [missão, depende_de].
 */
export function layoutGrafo(missoes, arestas) {
  const por = new Map((missoes ?? []).map((m) => [m.id, m]));
  const validas = (arestas ?? []).filter(([a, b]) => por.has(a) && por.has(b) && a !== b);
  const ids = [...new Set(validas.flat())].sort((x, y) => x - y);
  const cortado = ids.length > GRAFO.max;
  const usados = new Set(ids.slice(0, GRAFO.max));
  const lig = validas.filter(([a, b]) => usados.has(a) && usados.has(b));
  const camada = new Map([...usados].map((id) => [id, 0]));
  for (let i = 0; i < usados.size; i++) {
    let mudou = false;
    for (const [dep, pre] of lig) {
      if (camada.get(dep) < camada.get(pre) + 1) {
        camada.set(dep, camada.get(pre) + 1);
        mudou = true;
      }
    }
    if (!mudou) break;
  }
  const linhaNa = new Map();
  const nos = [...usados].map((id) => {
    const c = camada.get(id);
    const l = linhaNa.get(c) ?? 0;
    linhaNa.set(c, l + 1);
    const m = por.get(id);
    const espera = lig.filter(([dep, pre]) => dep === id && por.get(pre).estado !== "entregue").map(([, pre]) => pre);
    const t = String(m.titulo ?? "");
    return {
      id,
      titulo: t.length > GRAFO.tituloMax ? `${t.slice(0, GRAFO.tituloMax - 1)}…` : t,
      tituloInteiro: t,
      estado: m.estado,
      tom: TOM_NO[m.estado] ?? "n",
      espera,
      x: GRAFO.margem + c * (GRAFO.largura + GRAFO.folgaX),
      y: GRAFO.margem + l * (GRAFO.altura + GRAFO.folgaY),
    };
  });
  const no = new Map(nos.map((n) => [n.id, n]));
  const ligacoes = lig.map(([dep, pre]) => {
    const a = no.get(pre);
    const b = no.get(dep);
    const x1 = a.x + GRAFO.largura;
    const y1 = a.y + GRAFO.altura / 2;
    const x2 = b.x;
    const y2 = b.y + GRAFO.altura / 2;
    const meio = (x1 + x2) / 2;
    return { de: pre, para: dep, d: `M${x1} ${y1} C${meio} ${y1} ${meio} ${y2} ${x2} ${y2}`, pronta: por.get(pre).estado === "entregue" };
  });
  const colunas = Math.max(0, ...nos.map((n) => camada.get(n.id) + 1));
  const linhas = Math.max(0, ...linhaNa.values());
  return {
    nos,
    ligacoes,
    largura: GRAFO.margem * 2 + colunas * GRAFO.largura + Math.max(0, colunas - 1) * GRAFO.folgaX,
    altura: GRAFO.margem * 2 + linhas * GRAFO.altura + Math.max(0, linhas - 1) * GRAFO.folgaY,
    soltas: (missoes ?? []).filter((m) => !ids.includes(m.id) && m.estado !== "entregue" && m.estado !== "cancelada").length,
    cortado,
  };
}

// ------------------------------------------------------------------ Gantt (linha do tempo)
// Tom por estado, com a paleta única (R5): verde = andando; âmbar = parada esperando você (ou
// pausada); neutro = ainda não começou. Vermelho fica para risco/PARAR — cancelar não é risco.
const TOM_GANTT = { executando: "g", planejando: "g", aguardando_plano: "a", em_revisao: "a", pausada: "a", backlog: "n" };
export const DIAS_GANTT = [3, 7, 14, 30];

/** "45 min", "3 h", "2 d 4 h". */
export function duracaoCurta(ms) {
  const min = Math.max(0, Math.round(ms / 60000));
  if (min < 60) return `${min} min`;
  const horas = Math.floor(min / 60);
  if (horas < 24) return `${horas} h`;
  const d = Math.floor(horas / 24);
  const resto = horas % 24;
  return resto ? `${d} d ${resto} h` : `${d} d`;
}

const pct = (v) => `${(Math.round(v * 1000) / 10).toFixed(1)}%`;

/**
 * Converte a resposta de /missoes/linha-do-tempo em barras com posição em % da janela. Trecho que
 * daria menos de 0,3% some (não cabe nem um pixel numa tela comum); o prazo vira um marcador se
 * cair dentro da janela.
 */
export function barrasGantt(r) {
  const ini = Date.parse(r?.inicio);
  const fim = Date.parse(r?.agora);
  const total = fim - ini;
  if (!(total > 0)) return [];
  const pos = (t) => Math.min(1, Math.max(0, (Date.parse(t) - ini) / total));
  return (r.missoes ?? []).map((m) => {
    const trechos = (m.trechos ?? [])
      .map((t) => {
        const a = pos(t.de);
        const b = pos(t.ate);
        return {
          estado: t.estado,
          tom: TOM_GANTT[t.estado] ?? "n",
          esquerda: pct(a),
          largura: pct(b - a),
          fracao: b - a,
          titulo: `${rotuloEstado(t.estado)} · ${duracaoCurta(Date.parse(t.ate) - Date.parse(t.de))}${t.aberto ? " (agora)" : ""}`,
        };
      })
      .filter((t) => t.fracao >= 0.003);
    let prazo = null;
    if (m.prazo) {
      // prazo é uma data (sem hora): vale até o fim do dia (UTC, como o resto do banco)
      const p = (Date.parse(`${m.prazo}T23:59:59Z`) - ini) / total;
      if (p >= 0 && p <= 1) prazo = pct(p);
    }
    return { id: m.id, titulo: m.titulo, trechos, prazo };
  });
}
