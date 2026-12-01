// OFICINA · 1 tela — "Bancada completa": explorar à esquerda, editor/terminais no palco,
// ferramentas (chamar agente, plano, permissões, log) à direita.
export default {
  sistema: "oficina",
  edicao: "1tela",
  tela: null,
  titulo: "Bancada completa",
  grade: {
    colunas: "minmax(240px, 0.8fr) minmax(0, 2.6fr) minmax(320px, 1fr)",
    linhas: "minmax(0, 1fr)",
    areas: ["explorar palco ferramentas"],
  },
  compacta: { colunas: "minmax(0, 2fr) minmax(300px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco ferramentas"] },
  areas: {
    explorar: { componentes: [{ c: "busca", variante: "P" }, { c: "agentes" }] },
    palco: {
      visoes: [
        { id: "editor", titulo: "Editor", componentes: [{ c: "editor" }] },
        { id: "git", titulo: "Git", componentes: [{ c: "git" }] },
        { id: "terminais", titulo: "Terminais", componentes: [{ c: "terminal" }] },
        { id: "banco", titulo: "Banco", componentes: [{ c: "db-leitura" }] },
        { id: "inspetor", titulo: "Inspetor", componentes: [{ c: "inspetor" }] },
        { id: "api", titulo: "API e ferramentas", componentes: [{ c: "console-api" }, { c: "caixa-ferramentas" }, { c: "snippets" }, { c: "macros" }] },
        {
          id: "infra",
          titulo: "Infra",
          componentes: [{ c: "cluster3d", variante: "M" }, { c: "globo", variante: "M" }, { c: "sondas" }, { c: "alertas" }],
        },
        // A atividade saiu do palco (máximo de 9 visões, Ctrl+1…9): o log ao vivo das ferramentas
        // mostra o mesmo fluxo, com filtros.
        { id: "tarefas", titulo: "Tarefas", componentes: [{ c: "tarefas" }] },
        { id: "auditoria", titulo: "Auditoria", componentes: [{ c: "auditoria" }] },
      ],
    },
    ferramentas: { componentes: [{ c: "chamar-agente" }, { c: "plano" }, { c: "decisoes" }, { c: "log" }] },
  },
};
