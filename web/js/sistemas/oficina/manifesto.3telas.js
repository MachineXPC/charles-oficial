// OFICINA · 3 telas — esquerda "Explorar", centro "Editor", direita "Ferramentas".
const lado = { colunas: "minmax(0, 2fr) minmax(300px, 1fr)", linhas: "minmax(0, 1fr)", areas: ["palco lateral"] };

export const esquerda = {
  sistema: "oficina",
  edicao: "3telas",
  tela: "esquerda",
  titulo: "Explorar",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "arquivos", titulo: "Arquivos e busca", componentes: [{ c: "busca", variante: "G" }] },
        { id: "git", titulo: "Git", componentes: [{ c: "git", variante: "G" }] },
        { id: "tarefas", titulo: "Tarefas e projetos", componentes: [{ c: "tarefas" }] },
        { id: "infra", titulo: "Infra", componentes: [{ c: "cluster3d", variante: "M" }, { c: "sondas" }, { c: "alertas" }] },
      ],
    },
    lateral: { componentes: [{ c: "agentes" }] },
  },
};

export const centro = {
  sistema: "oficina",
  edicao: "3telas",
  tela: "centro",
  titulo: "Editor",
  grade: {
    colunas: "minmax(0, 1fr)",
    linhas: "minmax(0, 1fr) minmax(160px, 0.35fr)",
    areas: ["palco", "baixo"],
  },
  areas: {
    palco: {
      visoes: [
        { id: "editor", titulo: "Editor", componentes: [{ c: "editor", variante: "G" }] },
        { id: "terminais", titulo: "Terminais", componentes: [{ c: "terminal", variante: "G" }] },
      ],
    },
    baixo: { componentes: [{ c: "atividade" }] },
  },
};

export const direita = {
  sistema: "oficina",
  edicao: "3telas",
  tela: "direita",
  titulo: "Ferramentas",
  grade: lado,
  areas: {
    palco: {
      visoes: [
        { id: "permissoes", titulo: "Permissões", componentes: [{ c: "decisoes" }] },
        { id: "log", titulo: "Log ao vivo", componentes: [{ c: "log", variante: "G" }] },
        { id: "inspetor", titulo: "Inspetor", componentes: [{ c: "inspetor" }] },
        { id: "banco", titulo: "Banco", componentes: [{ c: "db-leitura" }] },
        { id: "api", titulo: "API", componentes: [{ c: "console-api" }] },
        { id: "ferramentas", titulo: "Caixa de ferramentas", componentes: [{ c: "caixa-ferramentas" }, { c: "snippets" }, { c: "macros" }] },
        { id: "auditoria", titulo: "Auditoria", componentes: [{ c: "auditoria" }] },
      ],
    },
    lateral: { componentes: [{ c: "chamar-agente" }, { c: "plano" }, { c: "chat" }] },
  },
};
