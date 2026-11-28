// MISSÃO · 3 telas — esquerda "Radar", centro "Missões", direita "Comando".
const lado = { colunas: "minmax(0, 2fr) minmax(300px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco lateral"] };

export const esquerda = {
  sistema: "missao",
  edicao: "3telas",
  tela: "esquerda",
  titulo: "Radar",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "radar", titulo: "Cluster e globo", componentes: [{ c: "cluster3d", variante: "G" }, { c: "globo", variante: "G" }] },
        { id: "sondas", titulo: "Sondas e rede", componentes: [{ c: "sondas" }] },
        { id: "agenda", titulo: "Agenda", componentes: [{ c: "agenda" }] },
      ],
    },
    lateral: { componentes: [{ c: "radar-faixa", variante: "coluna" }, { c: "alertas" }] },
  },
};

export const centro = {
  sistema: "missao",
  edicao: "3telas",
  tela: "centro",
  titulo: "Missões",
  grade: { colunas: "minmax(0, 2.4fr) minmax(320px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco detalhe"] },
  areas: {
    palco: {
      visoes: [
        { id: "quadro", titulo: "Quadro", componentes: [{ c: "kanban-missoes", variante: "G" }] },
        { id: "grafo", titulo: "Dependências", componentes: [{ c: "grafo" }] },
        { id: "gantt", titulo: "Linha do tempo", componentes: [{ c: "gantt" }] },
        { id: "atividade", titulo: "Atividade", componentes: [{ c: "atividade" }] },
      ],
    },
    detalhe: { componentes: [{ c: "detalhe-missao" }, { c: "relatorio-entrega", variante: "P" }] },
  },
};

export const direita = {
  sistema: "missao",
  edicao: "3telas",
  tela: "direita",
  titulo: "Comando",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "fila", titulo: "Fila de risco", componentes: [{ c: "decisoes", variante: "cartao" }] },
        { id: "resumo", titulo: "Resumo da manhã", componentes: [{ c: "resumo-manha" }] },
        { id: "placar", titulo: "Placar", componentes: [{ c: "placar" }, { c: "agentes" }] },
      ],
    },
    lateral: { componentes: [{ c: "feito-sozinho" }, { c: "chat", variante: "G" }] },
  },
};
