// MISSÃO · 1 tela — "Observatório de missões": faixa de radar, palco com o quadro de missões,
// coluna de comando (fila de risco, feito sozinho, chat) e a linha do tempo embaixo.
export default {
  sistema: "missao",
  edicao: "1tela",
  tela: null,
  titulo: "Observatório de missões",
  grade: {
    colunas: "minmax(0, 2.2fr) minmax(340px, 1fr)",
    linhas: "auto minmax(0, 1fr) minmax(140px, 0.3fr)",
    areas: ["radar radar", "palco comando", "tempo tempo"],
  },
  compacta: {
    colunas: "minmax(0, 1.6fr) minmax(300px, 1fr)",
    linhas: "auto minmax(0, 1fr)",
    areas: ["radar radar", "palco comando"],
  },
  areas: {
    radar: { componentes: [{ c: "radar-faixa", variante: "faixa" }] },
    palco: {
      visoes: [
        { id: "missoes", titulo: "Missões", componentes: [{ c: "kanban-missoes" }, { c: "detalhe-missao" }] },
        { id: "resumo", titulo: "Resumo da manhã", componentes: [{ c: "resumo-manha" }] },
        { id: "radar", titulo: "Radar", componentes: [{ c: "cluster3d", variante: "G" }, { c: "globo", variante: "M" }] },
        { id: "agenda", titulo: "Agenda", componentes: [{ c: "agenda" }] },
        { id: "agentes", titulo: "Agentes", componentes: [{ c: "agentes" }] },
        { id: "relatorios", titulo: "Relatórios", componentes: [{ c: "relatorio-entrega" }] },
        { id: "historico", titulo: "Histórico", componentes: [{ c: "gantt" }] },
        { id: "infra", titulo: "Infra", componentes: [{ c: "sondas" }, { c: "alertas" }] },
      ],
    },
    comando: { componentes: [{ c: "decisoes", variante: "cartao" }, { c: "feito-sozinho" }, { c: "chat" }] },
    tempo: { componentes: [{ c: "atividade" }] },
  },
};
