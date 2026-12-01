// Catálogo dos componentes que um manifesto de layout pode usar (seção 6.2 da spec). Puro (sem DOM):
// o motor valida os manifestos contra esta lista, inclusive nos testes em Node.
//   unico  → painel da V2 que usa ids fixos: no máximo uma vez por janela.
//   etapa  → ainda não existe: a tela mostra um aviso honesto "chega na etapa N".

export const CATALOGO = {
  // reaproveitados da V2 (já funcionam)
  decisoes: { titulo: "Esperando você", unico: true },
  chat: { titulo: "Chat com os agentes", unico: true },
  agentes: { titulo: "Agentes", unico: true },
  atividade: { titulo: "Atividade", unico: true },
  cluster3d: { titulo: "Cluster", unico: true },
  globo: { titulo: "Globo", unico: true },
  // V3 prontos (Cabine, etapa 3). `unico`: o título usa id fixo na janela.
  "cartao-pedido": { titulo: "Cartão de pedido", unico: true },
  passos: { titulo: "Passo a passo", unico: true },
  diff: { titulo: "Diff por trecho", unico: true },
  testes: { titulo: "Testes · lint · tipos", unico: true },
  checkpoints: { titulo: "Checkpoints", unico: true },
  // V3 prontos (Oficina, etapa 4)
  git: { titulo: "Git", unico: true },
  log: { titulo: "Log ao vivo", unico: true },
  inspetor: { titulo: "Inspetor", unico: true },
  "db-leitura": { titulo: "Banco (somente leitura)", unico: true },
  "chamar-agente": { titulo: "Chamar agente", unico: true },
  "caixa-ferramentas": { titulo: "Caixa de ferramentas", unico: true },
  "console-api": { titulo: "Console da API", unico: true },
  // V3 prontos (Missão, etapa 5)
  "kanban-missoes": { titulo: "Quadro de missões", unico: true },
  "detalhe-missao": { titulo: "Missão aberta", unico: true },
  "relatorio-entrega": { titulo: "Relatório de entrega", unico: true },
  "feito-sozinho": { titulo: "Feito sozinho (só leitura)", unico: true },
  "resumo-manha": { titulo: "Resumo da manhã", unico: true },
  // V3 prontos (conhecimento, etapa 8d+)
  plano: { titulo: "Plano de passos", unico: true },
  busca: { titulo: "Busca universal", unico: true },
  notas: { titulo: "Notas e memória", unico: true },
  precedentes: { titulo: "Decisões passadas e regras", unico: true },
  checklist: { titulo: "Checklist de revisão", unico: true },
  snippets: { titulo: "Snippets e favoritos", unico: true },
  macros: { titulo: "Macros", unico: true },
  // V3: editor e terminal embutidos (os mesmos da V2, sem ids fixos)
  editor: { titulo: "Editor", unico: true },
  terminal: { titulo: "Terminal do Claude", unico: true },
  tarefas: { titulo: "Tarefas e projetos", unico: true },
  sondas: { titulo: "Infra: nós, internet, armazenamento e conexões", unico: true },
  alertas: { titulo: "Alertas", unico: true },
  auditoria: { titulo: "Auditoria e caixa-preta", unico: true },
  "radar-faixa": { titulo: "Radar", unico: true },
  agenda: { titulo: "Agenda", unico: true },
  placar: { titulo: "Placar", unico: true },
  "arvore-marcada": { titulo: "Arquivos que o agente tocou", unico: true },
  gantt: { titulo: "Linha do tempo das missões", unico: true },
  grafo: { titulo: "Dependências entre missões", unico: true },
  "grafo-codigo": { titulo: "Grafo de código", unico: true },
  // novos, ainda por fazer
  preview: { titulo: "Preview", etapa: 3 },
};
