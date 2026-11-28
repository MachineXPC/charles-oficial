// Regras puras dos componentes da Cabine (etapa 3f).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  agenteDaCabine,
  ARVORE_MAX,
  classeLinha,
  decisaoDoCartao,
  filtrarNos,
  foraDaWorktree,
  impactoDoDiff,
  indexarGrafo,
  maisImportados,
  marcarArquivos,
  marcasDe,
  montarArvore,
  progressoPlano,
  resumoDiff,
  situacaoVerificacao,
} from "../../web/js/componentes/revisao/regras.js";

test("classe de cada linha do diff", () => {
  assert.equal(classeLinha("+novo"), "diff__add");
  assert.equal(classeLinha("-velho"), "diff__del");
  assert.equal(classeLinha(" igual"), "diff__ctx");
  assert.equal(classeLinha("\\ No newline at end of file"), "diff__meta");
  assert.equal(classeLinha(""), "diff__ctx");
});

test("agente da Cabine: selecionado com worktree, senão quem espera, senão o primeiro", () => {
  const agentes = [
    { nome: "a", worktree: "/w/a", estado: "trabalhando" },
    { nome: "b", worktree: "/w/b", estado: "aguardando" },
    { nome: "c", worktree: null, estado: "aguardando" },
    { nome: "../x", worktree: "/w/x", estado: "aguardando" },
  ];
  assert.equal(agenteDaCabine("a", agentes), "a");
  assert.equal(agenteDaCabine("c", agentes), "b"); // sem worktree: não dá para revisar
  assert.equal(agenteDaCabine(null, agentes), "b");
  assert.equal(agenteDaCabine(null, [agentes[0]]), "a");
  assert.equal(agenteDaCabine(null, []), null);
  assert.equal(agenteDaCabine(null, undefined), null);
});

test("resumo do diff", () => {
  const d = { arquivos: [{ trechos: [{ adicionadas: 2, removidas: 1 }, { adicionadas: 1, removidas: 0 }] }, { trechos: [] }] };
  assert.equal(resumoDiff(d), "2 arquivos · 2 trechos · +3 −1");
  assert.equal(resumoDiff({ arquivos: [{ trechos: [{ adicionadas: 1, removidas: 1 }] }] }), "1 arquivo · 1 trecho · +1 −1");
  assert.equal(resumoDiff(null), "0 arquivos · 0 trechos · +0 −0");
});

test("situação de uma verificação", () => {
  assert.deepEqual(situacaoVerificacao(null), { tom: "n", texto: "não rodou" });
  assert.equal(situacaoVerificacao({ ok: true, segundos: 1.234, codigo: 0 }).texto, "passou em 1.2 s");
  assert.equal(situacaoVerificacao({ ok: false, segundos: 1, codigo: 2 }).tom, "r");
  assert.equal(situacaoVerificacao({ ok: false, tempo_esgotado: true, segundos: 300, codigo: null }).tom, "a");
});

test("progresso do plano e decisão do cartão", () => {
  const p = progressoPlano([{ estado: "feito" }, { estado: "fazendo" }, { estado: "pendente" }]);
  assert.deepEqual(p, { feitos: 1, total: 3, atual: 1 });
  assert.deepEqual(progressoPlano(undefined), { feitos: 0, total: 0, atual: -1 });
  const pend = [
    { id: 3, agente: "b", criada_em: "2026-11-28T10:00:00Z" },
    { id: 1, agente: "a", criada_em: "2026-11-28T11:00:00Z" },
    { id: 2, agente: "a", criada_em: "2026-11-28T09:00:00Z" },
  ];
  assert.equal(decisaoDoCartao(pend, "a").id, 2);
  assert.equal(decisaoDoCartao(pend, "z").id, 2); // ninguém desse agente: a mais antiga de todas
  assert.equal(decisaoDoCartao([], "a"), null);
});

test("árvore marcada: junta log, diff e travas", () => {
  const linhas = [
    { texto: "Read README.md" },
    { texto: "Read README.md" },
    { texto: "Edit core/app.py" },
    { texto: "Write ./core/novo.py" },
    { texto: "Bash: ls -la" }, // não é ferramenta de arquivo: ignorado
    { texto: "Grep: TODO" },
    { texto: "Read /etc/hosts" },
    { texto: "Read ../fora.txt" },
    { texto: "ReadX nada" },
    { texto: null },
  ];
  const diff = {
    arquivos: [
      { caminho: "core/app.py", novo: false, apagado: false },
      { caminho: "core/novo.py", novo: true, apagado: false },
      { caminho: "scripts/gerado.sh", novo: false, apagado: false },
      { caminho: "velho.txt", novo: false, apagado: true },
    ],
    travados_tocados: ["scripts/gerado.sh"],
  };
  const travas = [{ caminho: "scripts/gerado.sh" }, { caminho: "LICENSE" }];
  const { arquivos, cortado } = marcarArquivos({ linhas, diff, travas });
  assert.equal(cortado, false);
  const por = Object.fromEntries(arquivos.map((a) => [a.caminho, a]));
  assert.deepEqual(Object.keys(por), ["core/app.py", "core/novo.py", "LICENSE", "README.md", "scripts/gerado.sh", "velho.txt", "../fora.txt", "/etc/hosts"].sort((x, y) => {
    const fx = foraDaWorktree(x);
    const fy = foraDaWorktree(y);
    return fx === fy ? x.localeCompare(y) : fx ? 1 : -1;
  }));
  assert.equal(por["README.md"].lido, 2);
  assert.equal(por["README.md"].alterado, false);
  assert.equal(por["core/novo.py"].editado, 1); // "./" tirado: casa com o caminho do diff
  assert.equal(por["core/novo.py"].novo, true);
  assert.equal(por["/etc/hosts"].fora, true);
  assert.equal(por["../fora.txt"].fora, true);
  assert.equal(por["scripts/gerado.sh"].travadoTocado, true);
  assert.equal(por["LICENSE"].travado, true);
  assert.equal(por["LICENSE"].travadoTocado, false);

  const t = (c) => marcasDe(por[c]).map((x) => x.texto);
  assert.deepEqual(t("scripts/gerado.sh"), ["travado e mudou", "mudou", "mudou sem Edit/Write"]);
  assert.deepEqual(t("core/app.py"), ["mudou", "editou 1×"]);
  assert.deepEqual(t("velho.txt"), ["apagado", "mudou sem Edit/Write"]);
  assert.deepEqual(t("README.md"), ["leu 2×"]);
  assert.equal(marcasDe(por["scripts/gerado.sh"])[0].tom, "r");
});

test("grafo de código: índice, impacto do diff com raio, mais importados e filtro", () => {
  const g = {
    nos: [
      { caminho: "core/risco.py", entra: 2, sai: 0 },
      { caminho: "core/agentes.py", entra: 1, sai: 1 },
      { caminho: "core/missoes.py", entra: 0, sai: 2 },
      { caminho: "core/api.py", entra: 0, sai: 1 },
    ],
    arestas: [
      ["core/agentes.py", "core/risco.py"],
      ["core/missoes.py", "core/risco.py"],
      ["core/missoes.py", "core/agentes.py"],
      ["core/api.py", "core/agentes.py"],
    ],
  };
  const idx = indexarGrafo(g);
  assert.deepEqual(idx.importadoPor.get("core/risco.py"), ["core/agentes.py", "core/missoes.py"]);
  assert.deepEqual(idx.importa.get("core/missoes.py"), ["core/agentes.py", "core/risco.py"]);
  const [risco, novo] = impactoDoDiff(idx, ["core/risco.py", "web/novo.js"]);
  assert.deepEqual(risco.diretos, ["core/agentes.py", "core/missoes.py"]);
  assert.equal(risco.raio, 3); // agentes, missoes e (via agentes) api
  assert.deepEqual([novo.diretos, novo.raio], [[], 0]);
  // ciclo não trava
  const ciclo = indexarGrafo({ nos: [], arestas: [["a", "b"], ["b", "a"]] });
  assert.equal(impactoDoDiff(ciclo, ["a"])[0].raio, 1);
  assert.deepEqual(maisImportados(g, 2).map((n) => n.caminho), ["core/risco.py", "core/agentes.py"]);
  assert.deepEqual(filtrarNos(idx, "  MISS "), ["core/missoes.py"]);
  assert.deepEqual(filtrarNos(idx, ""), []);
  assert.deepEqual(impactoDoDiff(indexarGrafo(null), undefined), []);
});

test("árvore marcada: pastas antes de arquivos, fora da worktree à parte, limite", () => {
  const { arquivos } = marcarArquivos({
    linhas: [{ texto: "Read b.txt" }, { texto: "Read a/z.py" }, { texto: "Read a/b/c.py" }, { texto: "Read /tmp/x" }],
  });
  const arv = montarArvore(arquivos);
  assert.deepEqual(arv.pastas.map((p) => p.nome), ["a"]);
  assert.deepEqual(arv.pastas[0].pastas.map((p) => p.nome), ["b"]);
  assert.deepEqual(arv.pastas[0].arquivos.map((f) => f.nome), ["z.py"]);
  assert.deepEqual(arv.arquivos.map((f) => f.nome), ["b.txt"]);
  assert.deepEqual(arv.fora.map((f) => f.nome), ["/tmp/x"]);

  const muitas = Array.from({ length: ARVORE_MAX + 5 }, (_, i) => ({ texto: `Read f${i}.txt` }));
  const r = marcarArquivos({ linhas: muitas });
  assert.equal(r.arquivos.length, ARVORE_MAX);
  assert.equal(r.cortado, true);
  assert.deepEqual(marcarArquivos(), { arquivos: [], cortado: false });
});
