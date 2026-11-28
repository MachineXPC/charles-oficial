// CABINE · 1 tela — "Mesa de revisão": contexto à esquerda, revisão no palco, conversa e fila de
// permissões à direita.
export default {
  sistema: "cabine",
  edicao: "1tela",
  tela: null,
  titulo: "Mesa de revisão",
  grade: {
    colunas: "minmax(240px, 0.8fr) minmax(0, 2.4fr) minmax(340px, 1.1fr)",
    linhas: "minmax(0, 1fr)",
    areas: ["contexto palco conversa"],
  },
  compacta: { colunas: "minmax(0, 1.8fr) minmax(320px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco conversa"] },
  areas: {
    contexto: { componentes: [{ c: "arvore-marcada" }, { c: "checklist" }, { c: "busca", variante: "P" }] },
    palco: {
      visoes: [
        { id: "revisao", titulo: "Revisão", componentes: [{ c: "passos" }, { c: "diff" }, { c: "testes" }] },
        { id: "agentes", titulo: "Agentes", componentes: [{ c: "agentes" }] },
        { id: "preview", titulo: "Preview", componentes: [{ c: "preview" }] },
        { id: "passadas", titulo: "Decisões passadas", componentes: [{ c: "precedentes" }] },
        { id: "notas", titulo: "Notas", componentes: [{ c: "notas" }] },
        { id: "git", titulo: "Git", componentes: [{ c: "git" }, { c: "checkpoints" }] },
        { id: "atividade", titulo: "Atividade", componentes: [{ c: "atividade" }] },
      ],
    },
    conversa: { componentes: [{ c: "decisoes", variante: "cartao" }, { c: "cartao-pedido" }, { c: "chat" }] },
  },
};
