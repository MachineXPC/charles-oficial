// CABINE · 3 telas — esquerda "Contexto", centro "Revisão", direita "Conversa".
const lado = { colunas: "minmax(0, 2fr) minmax(300px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco lateral"] };

export const esquerda = {
  sistema: "cabine",
  edicao: "3telas",
  tela: "esquerda",
  titulo: "Contexto",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "arvore", titulo: "Arquivos marcados", componentes: [{ c: "arvore-marcada", variante: "G" }] },
        { id: "grafo", titulo: "Grafo de código", componentes: [{ c: "grafo-codigo" }] },
        { id: "busca", titulo: "Busca", componentes: [{ c: "busca" }] },
        { id: "notas", titulo: "Notas", componentes: [{ c: "notas" }] },
      ],
    },
    lateral: { componentes: [{ c: "precedentes" }] },
  },
};

export const centro = {
  sistema: "cabine",
  edicao: "3telas",
  tela: "centro",
  titulo: "Revisão",
  grade: { colunas: "minmax(0, 2.6fr) minmax(300px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco lateral"] },
  areas: {
    palco: {
      visoes: [
        { id: "revisao", titulo: "Revisão", componentes: [{ c: "passos" }, { c: "diff", variante: "lado-a-lado" }] },
        { id: "preview", titulo: "Preview", componentes: [{ c: "preview" }] },
        { id: "checkpoints", titulo: "Checkpoints", componentes: [{ c: "checkpoints" }] },
      ],
    },
    lateral: { componentes: [{ c: "testes" }, { c: "checklist" }, { c: "agentes" }] },
  },
};

export const direita = {
  sistema: "cabine",
  edicao: "3telas",
  tela: "direita",
  titulo: "Conversa",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "conversa", titulo: "Conversa", componentes: [{ c: "chat", variante: "G" }] },
        { id: "atividade", titulo: "Atividade", componentes: [{ c: "atividade" }] },
      ],
    },
    lateral: { componentes: [{ c: "decisoes", variante: "cartao" }, { c: "cartao-pedido" }] },
  },
};
