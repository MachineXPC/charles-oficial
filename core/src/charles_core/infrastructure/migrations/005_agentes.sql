-- Agentes (IAs do Claude Code) e a fila de decisões "Esperando você".
-- Só cria tabelas: nenhum dado existente é alterado. A atividade (cada ação) fica só na memória
-- do Core, para não gastar o cartão SD com uma escrita por comando.
CREATE TABLE agentes (
    nome           TEXT PRIMARY KEY CHECK (length(nome) BETWEEN 1 AND 40),
    estado         TEXT NOT NULL CHECK (estado IN ('trabalhando', 'aguardando', 'ocioso', 'encerrado')),
    sessao         TEXT NOT NULL CHECK (length(sessao) <= 64),
    worktree       TEXT CHECK (worktree IS NULL OR length(worktree) <= 300),
    branch         TEXT CHECK (branch IS NULL OR length(branch) <= 200),
    modo_permissao TEXT CHECK (modo_permissao IS NULL OR length(modo_permissao) <= 30),
    ultima_acao    TEXT CHECK (ultima_acao IS NULL OR length(ultima_acao) <= 300),
    plano          TEXT NOT NULL DEFAULT '[]' CHECK (length(plano) <= 16000),
    iniciado_em    TEXT NOT NULL,
    atualizado_em  TEXT NOT NULL
);

CREATE TABLE decisoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    agente        TEXT NOT NULL CHECK (length(agente) BETWEEN 1 AND 40),
    chave         TEXT NOT NULL CHECK (length(chave) BETWEEN 16 AND 64),
    tipo          TEXT NOT NULL CHECK (tipo IN ('permissao', 'pergunta')),
    ferramenta    TEXT CHECK (ferramenta IS NULL OR length(ferramenta) <= 64),
    resumo        TEXT NOT NULL CHECK (length(resumo) <= 300),
    detalhe       TEXT CHECK (detalhe IS NULL OR length(detalhe) <= 2000),
    risco         TEXT NOT NULL CHECK (risco IN ('normal', 'alto', 'irreversivel')),
    opcoes        TEXT NOT NULL DEFAULT '[]' CHECK (length(opcoes) <= 2000),
    status        TEXT NOT NULL CHECK (status IN ('pendente', 'aprovada', 'negada', 'expirada')),
    criada_em     TEXT NOT NULL,
    resolvida_em  TEXT,
    resolvida_por TEXT CHECK (resolvida_por IS NULL OR length(resolvida_por) <= 40)
);
-- Uma mesma ação só pode ter UMA decisão pendente por agente (o hook pode relatar duas vezes).
CREATE UNIQUE INDEX decisoes_pendente_unica ON decisoes(agente, chave) WHERE status = 'pendente';
CREATE INDEX decisoes_status ON decisoes(status, criada_em)
