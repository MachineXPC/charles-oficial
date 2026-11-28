// Regras puras dos componentes da Missão (etapa 5c).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  barrasGantt,
  duracaoCurta,
  GRAFO,
  layoutGrafo,
  partesAfetadas,
  linhasDoPlacar,
  usoPorAgente,
  quandoAgenda,
  itensDoRadar,
  candidatasADependencia,
  dependenciasDe,
  fraseRecorrencia,
  horarioDaRecorrencia,
  recorrenciasDe,
  CAMPOS_MODELO,
  MODELOS_MAX,
  comModelo,
  frasesDeConflito,
  valoresDoModelo,
  COLUNAS,
  acoesPara,
  agrupar,
  corpoDaAcao,
  corpoDaMissao,
  feitasSozinho,
  missaoEmFoco,
  progresso,
  rotuloEstado,
} from "../../web/js/componentes/missoes/regras.js";

test("MIS-14: partes afetadas pela pasta de primeiro nível, mais linhas primeiro", () => {
  const p = partesAfetadas([
    { caminho: "core/a.py", adicionadas: 3, removidas: 1 },
    { caminho: "core/b/c.py", adicionadas: 1, removidas: 0 },
    { caminho: "README.md", adicionadas: 10, removidas: 0 },
    { caminho: "web/x.js" },
  ]);
  assert.deepEqual(p, [
    { parte: "raiz", arquivos: 1, linhas: 10 },
    { parte: "core/", arquivos: 2, linhas: 5 },
    { parte: "web/", arquivos: 1, linhas: 0 },
  ]);
  assert.deepEqual(partesAfetadas(undefined), []);
});

test("grafo: pré-requisito à esquerda, quem espera, soltas e ligações prontas", () => {
  const missoes = [
    { id: 1, titulo: "Base", estado: "entregue" },
    { id: 2, titulo: "Meio com um título bem comprido demais", estado: "executando" },
    { id: 3, titulo: "Fim", estado: "backlog" },
    { id: 4, titulo: "Outra", estado: "aguardando_plano" },
    { id: 5, titulo: "Solta", estado: "backlog" },
    { id: 6, titulo: "Solta final", estado: "entregue" },
  ];
  // 2 depende de 1; 3 depende de 2 e de 1; 4 depende de 1; 99 não existe (ignorada); laço próprio ignorado
  const arestas = [[2, 1], [3, 2], [3, 1], [4, 1], [7, 99], [5, 5]];
  const l = layoutGrafo(missoes, arestas);
  const por = Object.fromEntries(l.nos.map((n) => [n.id, n]));
  assert.deepEqual(Object.keys(por).map(Number), [1, 2, 3, 4]);
  const col = (id) => (por[id].x - GRAFO.margem) / (GRAFO.largura + GRAFO.folgaX);
  assert.deepEqual([col(1), col(2), col(3), col(4)], [0, 1, 2, 1]); // 3 fica depois do 2 (maior caminho)
  assert.equal(por[2].y < por[4].y, true); // na mesma coluna, por id
  assert.deepEqual(por[3].espera, [2]); // 1 já foi entregue: não conta como espera
  assert.equal(por[2].titulo.length, GRAFO.tituloMax);
  assert.ok(por[2].titulo.endsWith("…"));
  assert.equal(por[1].tom, "g");
  assert.equal(por[4].tom, "a");
  assert.equal(l.soltas, 1); // a 5 (a 6 já terminou)
  assert.equal(l.ligacoes.length, 4);
  assert.equal(l.ligacoes.find((x) => x.de === 1 && x.para === 2).pronta, true);
  assert.equal(l.ligacoes.find((x) => x.de === 2 && x.para === 3).pronta, false);
  assert.equal(l.largura, GRAFO.margem * 2 + 3 * GRAFO.largura + 2 * GRAFO.folgaX);
  assert.ok(!JSON.stringify(l.nos.map((n) => n.tom)).includes('"r"')); // R5

  const vazio = layoutGrafo(missoes, []);
  assert.deepEqual([vazio.nos.length, vazio.soltas, vazio.largura], [0, 4, GRAFO.margem * 2]);
  // ciclo (o servidor recusa, mas a tela não pode travar)
  const ciclo = layoutGrafo(missoes.slice(0, 2), [[1, 2], [2, 1]]);
  assert.equal(ciclo.nos.length, 2);
});

test("Gantt: duração curta", () => {
  assert.equal(duracaoCurta(0), "0 min");
  assert.equal(duracaoCurta(45 * 60000), "45 min");
  assert.equal(duracaoCurta(3 * 3600000), "3 h");
  assert.equal(duracaoCurta(52 * 3600000), "2 d 4 h");
  assert.equal(duracaoCurta(48 * 3600000), "2 d");
  assert.equal(duracaoCurta(-5), "0 min");
});

test("Gantt: barras em % da janela, tom pela paleta única, prazo só dentro da janela", () => {
  const r = {
    inicio: "2026-11-20T00:00:00Z",
    agora: "2026-11-30T00:00:00Z",
    missoes: [
      {
        id: 7,
        titulo: "Docs",
        prazo: "2026-11-24",
        trechos: [
          { estado: "backlog", de: "2026-11-20T00:00:00Z", ate: "2026-11-21T00:00:00Z", aberto: false },
          { estado: "aguardando_plano", de: "2026-11-21T00:00:00Z", ate: "2026-11-21T00:01:00Z", aberto: false }, // < 0,3%: some
          { estado: "executando", de: "2026-11-21T00:01:00Z", ate: "2026-11-30T00:00:00Z", aberto: true },
        ],
      },
      { id: 8, titulo: "Fora", prazo: "2027-01-01", trechos: [{ estado: "cancelada", de: "2026-11-19T00:00:00Z", ate: "2026-11-25T00:00:00Z" }] },
    ],
  };
  const [a, b] = barrasGantt(r);
  assert.deepEqual(a.trechos.map((t) => [t.estado, t.tom, t.esquerda, t.largura]), [
    ["backlog", "n", "0.0%", "10.0%"],
    ["executando", "g", "10.0%", "90.0%"],
  ]);
  assert.match(a.trechos[1].titulo, /^Executando · 8 d 23 h \(agora\)$/);
  assert.equal(a.prazo, "50.0%"); // 24/11 vale até 23:59:59 = 5 dias depois do início
  assert.equal(b.prazo, null); // fora da janela
  assert.deepEqual([b.trechos[0].esquerda, b.trechos[0].largura, b.trechos[0].tom], ["0.0%", "50.0%", "n"]); // corta no início
  assert.ok(!JSON.stringify(barrasGantt(r)).includes('"r"')); // vermelho só para risco/PARAR (R5)
  assert.deepEqual(barrasGantt({ inicio: "x", agora: "y" }), []);
  assert.deepEqual(barrasGantt(null), []);
});

test("conflitos entre missões viram frases", () => {
  assert.deepEqual(frasesDeConflito({}), []);
  assert.deepEqual(frasesDeConflito({ conflitos: [{ arquivo: "README.md", missoes: [1, 2] }], sem_leitura: [3] }), [
    "README.md: missões #1, #2",
    "Sem leitura da worktree: #3",
  ]);
});

test("modelos de missão: salva só campos preenchidos, substitui pelo nome, limite, preencher", () => {
  const r = comModelo([], " Revisar docs ", { titulo: "Docs", objetivo: "", prioridade: "media", lixo: "x" });
  assert.deepEqual(r, { erros: [], modelos: [{ nome: "Revisar docs", campos: { titulo: "Docs", prioridade: "media" } }] });
  const trocado = comModelo(r.modelos, "Revisar docs", { objetivo: "Ler tudo" }).modelos;
  assert.deepEqual(trocado, [{ nome: "Revisar docs", campos: { objetivo: "Ler tudo" } }]);
  assert.equal(comModelo([], "", { titulo: "x" }).erros.length, 1);
  assert.equal(comModelo([], "só prioridade", { prioridade: "alta" }).erros.length, 1);
  const cheios = Array.from({ length: MODELOS_MAX }, (_, i) => ({ nome: `m${i}`, campos: { titulo: "t" } }));
  assert.equal(comModelo(cheios, "novo", { titulo: "t" }).erros.length, 1);
  assert.equal(comModelo(cheios, "novo", { titulo: "t" }).modelos, cheios);
  const v = valoresDoModelo({ nome: "x", campos: { titulo: "T" } });
  assert.deepEqual(Object.keys(v), CAMPOS_MODELO);
  assert.equal(v.titulo, "T");
  assert.equal(v.objetivo, "");
});

const ESTADOS = ["backlog", "planejando", "aguardando_plano", "executando", "em_revisao", "entregue", "pausada", "cancelada"];

test("as colunas cobrem os 8 estados da spec 6.4", () => {
  assert.deepEqual(new Set(COLUNAS.map((c) => c.estado)), new Set(ESTADOS));
  assert.equal(rotuloEstado("aguardando_plano"), "Aguardando seu OK");
});

test("agrupar por estado e cortar as finais", () => {
  const ms = [{ id: 1, estado: "backlog" }, { id: 2, estado: "executando" }, ...Array.from({ length: 15 }, (_, i) => ({ id: 10 + i, estado: "entregue" }))];
  const g = agrupar(ms);
  assert.deepEqual(g.backlog.map((m) => m.id), [1]);
  assert.equal(g.entregue.length, 10);
  assert.deepEqual(g.pausada, []);
});

test("ações seguem as transições e a matriz de PIN (6.7)", () => {
  const ids = (e) => acoesPara(e).map((a) => a.id);
  assert.deepEqual(ids("backlog"), ["planejar", "cancelar"]);
  assert.deepEqual(ids("aguardando_plano"), ["aprovar", "replanejar", "cancelar", "reverter"]);
  assert.deepEqual(ids("em_revisao"), ["aceitar", "ajustar", "cancelar", "reverter"]);
  assert.deepEqual(ids("entregue"), []);
  // Nada leva para "executando" sem passar pelo aprovar (com PIN) — exceto ajustar/retomar, que já passaram.
  for (const e of ESTADOS) {
    for (const a of acoesPara(e)) {
      if (a.id === "aprovar" || a.id === "reverter") assert.equal(a.pin, true, `${e}/${a.id} sem PIN`);
      if (a.id === "reverter" || a.id === "cancelar") assert.equal(a.confirmar, true, `${e}/${a.id} sem confirmação`);
      if (!["aprovar", "reverter"].includes(a.id)) assert.ok(!a.pin, `${e}/${a.id} pede PIN sem precisar`);
    }
  }
});

test("corpo de cada ação", () => {
  const [aprovar] = acoesPara("aguardando_plano");
  assert.deepEqual(corpoDaAcao(aprovar, { segredo: "1234" }), { segredo: "1234" });
  const reverter = acoesPara("executando").find((a) => a.id === "reverter");
  assert.deepEqual(corpoDaAcao(reverter, { segredo: "1" }), { segredo: "1", confirmar: true });
  const ajustar = acoesPara("em_revisao").find((a) => a.id === "ajustar");
  assert.deepEqual(corpoDaAcao(ajustar, { texto: "  mais testes " }), { instrucao: "mais testes" });
  assert.deepEqual(corpoDaAcao(acoesPara("backlog")[0]), {});
});

test("formulário de missão nova", () => {
  const { erros, corpo } = corpoDaMissao({
    titulo: " Docs ",
    objetivo: "README",
    criterios: "links ok\n\n testes verdes ",
    prioridade: "alta",
    repositorio: "/r",
    max_acoes: "50",
    max_minutos: "",
    pastas: "docs/, web",
    ferramentas: "Read, Edit",
    horario: "08:00-18:00",
  });
  assert.deepEqual(erros, []);
  assert.deepEqual(corpo, {
    titulo: "Docs",
    objetivo: "README",
    criterios: ["links ok", "testes verdes"],
    prioridade: "alta",
    repositorio: "/r",
    max_acoes: 50,
    max_minutos: null,
    coleira: { pastas: ["docs", "web"], ferramentas: ["Read", "Edit"], horario: "08:00-18:00" },
  });
  const ruim = corpoDaMissao({ titulo: "", objetivo: " ", horario: "8h", max_acoes: "-1", prioridade: "urgente" });
  assert.equal(ruim.erros.length, 4);
  assert.equal(ruim.corpo.prioridade, "media");
  assert.equal(ruim.corpo.repositorio, null);
});

test("missão em foco: selecionada, senão a que espera você, senão a primeira ativa", () => {
  const ms = [
    { id: 1, estado: "entregue" },
    { id: 2, estado: "executando" },
    { id: 3, estado: "aguardando_plano" },
  ];
  assert.equal(missaoEmFoco("1", ms), 1);
  assert.equal(missaoEmFoco("99", ms), 3);
  assert.equal(missaoEmFoco(null, ms.slice(0, 2)), 2);
  assert.equal(missaoEmFoco(null, [ms[0]]), 1);
  assert.equal(missaoEmFoco(null, []), null);
});

test("feito sozinho = só o que o modo resolveu", () => {
  const ds = [
    { id: 1, resolvida_por: "modo autônomo (leitura)" },
    { id: 2, resolvida_por: "daniel" },
    { id: 3, resolvida_por: "regra #2" },
    { id: 4, resolvida_por: null },
  ];
  assert.deepEqual(feitasSozinho(ds).map((d) => d.id), [1]);
  assert.equal(progresso(["a", "b"], 1), "1/2 passos");
  assert.equal(progresso([], 0), "sem plano");
});

test("placar: linhas das missões e uso somado por agente (tokens n/d)", () => {
  const l = Object.fromEntries(linhasDoPlacar({ entregues: 3, canceladas: 2, revertidas: 1, ajustes: 1, replanejamentos: 0, pausas_automaticas: 4, horas_ate_entregar: 2.5 }));
  assert.equal(l.Canceladas, "2 (1 revertida(s))");
  assert.equal(l["Até entregar (mediana)"], "2,5 h");
  assert.equal(Object.fromEntries(linhasDoPlacar({ entregues: 0, canceladas: 0, revertidas: 0, ajustes: 0, replanejamentos: 0, pausas_automaticas: 0, horas_ate_entregar: null }))["Até entregar (mediana)"], "n/d");
  const dias = [
    { agente: "api", acoes: 10, permissoes: 2, minutos_ativo: 5.4 },
    { agente: "web", acoes: 30, permissoes: 1, minutos_ativo: 20 },
    { agente: "api", acoes: 25, permissoes: 0, minutos_ativo: 4.4 },
  ];
  assert.deepEqual(usoPorAgente(dias), [["api", "35", "2", "10", "n/d"], ["web", "30", "1", "20", "n/d"]]);
});

test("agenda: hoje, amanhã ou dia da semana com data", () => {
  const agora = new Date(2026, 10, 28, 14, 0); // sábado
  assert.equal(quandoAgenda(new Date(2026, 10, 28, 23, 59), agora), "hoje 23:59");
  assert.equal(quandoAgenda(new Date(2026, 10, 29, 8, 0), agora), "amanhã 08:00");
  assert.equal(quandoAgenda(new Date(2026, 10, 30, 8, 5), agora), "seg 30/11 08:05");
});

test("radar: servidor, nós, agentes, ações de hoje e alertas — só dados reais", () => {
  const ov = {
    thresholds: { cpu_warning: 80, memory_warning: 80, memory_critical: 92, disk_warning: 80, disk_critical: 90 },
    nodes: [
      { role: "display", online: true, cpu_percent: 5 },
      { role: "principal", online: true, cpu_percent: 85.4, memory_percent: 40, disk_percent: null },
      { role: "sentinela", online: false },
    ],
    alerts: [{ severity: "warning" }],
  };
  const uso = { ativos: 3, limite: 3, dias: [{ dia: "2026-11-28", acoes: 30 }, { dia: "2026-11-28", acoes: 11 }, { dia: "2026-11-27", acoes: 99 }] };
  const por = Object.fromEntries(itensDoRadar(ov, uso, "2026-11-28").map((i) => [i.rotulo, i]));
  assert.deepEqual([por.CPU.valor, por.CPU.tom], ["85%", "a"]); // o principal, não o primeiro da lista
  assert.deepEqual([por.disco.valor, por.disco.tom], ["n/d", "n"]); // sem métrica: n/d, nunca inventa
  assert.deepEqual([por["nós"].valor, por["nós"].tom], ["2/3", "a"]);
  assert.deepEqual([por.agentes.valor, por.agentes.tom], ["3/3", "a"]);
  assert.equal(por.hoje.valor, "41 ações");
  assert.equal(por.alertas.tom, "a");
  assert.equal(itensDoRadar({ ...ov, alerts: [{ severity: "critical" }] }, null, "x").find((i) => i.rotulo === "alertas").tom, "r");
  assert.deepEqual(itensDoRadar(null, null, "x"), []);
});

test("MIS-08: dependências da missão e candidatas sem ciclo", () => {
  const ms = [
    { id: 1, titulo: "a", estado: "backlog" },
    { id: 2, titulo: "b", estado: "executando" },
    { id: 3, titulo: "c", estado: "backlog" },
    { id: 4, titulo: "d", estado: "cancelada" },
  ];
  const arestas = [[3, 2], [2, 1]]; // 3 espera 2, 2 espera 1
  const d = dependenciasDe(arestas, ms, 2);
  assert.deepEqual(d.antes.map((x) => x.id), [1]);
  assert.deepEqual(d.depois.map((x) => x.id), [3]);
  // 1 não pode esperar 2 nem 3 (ciclo), nem a si mesma, nem a cancelada.
  assert.deepEqual(candidatasADependencia(arestas, ms, 1).map((x) => x.id), []);
  assert.deepEqual(candidatasADependencia(arestas, ms, 3).map((x) => x.id), [1]); // 2 já ligada
  assert.equal(dependenciasDe([[5, 9]], ms, 5).antes[0].titulo, "#9"); // missão fora da lista
});

test("MIS-11: horário da recorrência nos dois formatos do agendador", () => {
  assert.deepEqual(horarioDaRecorrencia("  Semanal  SEG 08:00 "), { erro: null, horario: "semanal seg 08:00" });
  assert.equal(horarioDaRecorrencia("diario 07:30").horario, "diario 07:30");
  for (const ruim of ["0 8 * * *", "diario 8:00", "diario 24:00", "semanal 08:00", "diario seg 08:00", ""]) {
    assert.ok(horarioDaRecorrencia(ruim).erro, ruim);
  }
});

test("MIS-11: recorrências da missão, ligadas primeiro, e a frase", () => {
  const lista = [
    { id: 1, modelo_id: 5, ativa: false, horario: "diario 08:00", ultima_missao: null },
    { id: 2, modelo_id: 6, ativa: true, horario: "diario 09:00", ultima_missao: null },
    { id: 3, modelo_id: 5, ativa: true, horario: "semanal seg 08:00", ultima_missao: 12 },
  ];
  assert.deepEqual(recorrenciasDe(lista, 5).map((r) => r.id), [3, 1]);
  assert.equal(fraseRecorrencia(lista[2]), "semanal seg 08:00 · ligada · última vez criou #12");
  assert.equal(fraseRecorrencia(lista[0]), "diario 08:00 · desligada · ainda não criou");
});
