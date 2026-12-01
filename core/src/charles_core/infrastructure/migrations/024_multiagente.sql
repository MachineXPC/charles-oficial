-- Charles V3, Fase 2: Sistema Multiagente (Planner/Executor/Reviewer + Orquestrador)
-- Persistência de planos multiagente, tarefas, execuções, revisões e histórico de estados.

-- Planos multiagente (decomposição do Planner em tarefas para Planner/Executor/Reviewer)
CREATE TABLE multiagente_planos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    missao_id       INTEGER NOT NULL REFERENCES missoes (id),
    objetivo        TEXT NOT NULL CHECK (length(objetivo) BETWEEN 1 AND 4000),
    versao          INTEGER NOT NULL DEFAULT 1 CHECK (versao > 0),
    estado          TEXT NOT NULL DEFAULT 'criado' CHECK (estado IN (
                        'criado', 'validando', 'aguardando_aprovacao', 'aprovado',
                        'executando', 'em_revisao', 'concluido', 'reprovado', 'falhou', 'cancelado')),
    criado_por      TEXT NOT NULL CHECK (length(criado_por) BETWEEN 1 AND 64),
    criado_em       TEXT NOT NULL,
    atualizado_em   TEXT NOT NULL
);
CREATE INDEX multiagente_planos_missao ON multiagente_planos (missao_id, versao);

-- Tarefas do plano multiagente (cada tarefa atribuída a um agente: planner/executor/reviewer)
CREATE TABLE multiagente_tarefas (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    plano_id            INTEGER NOT NULL REFERENCES multiagente_planos (id),
    tarefa_id           TEXT NOT NULL CHECK (length(tarefa_id) BETWEEN 1 AND 100),  -- ex.: "1-planner-0"
    papel               TEXT NOT NULL CHECK (papel IN ('planner', 'executor', 'reviewer')),
    objetivo            TEXT NOT NULL CHECK (length(objetivo) BETWEEN 1 AND 4000),
    dependencias        TEXT NOT NULL DEFAULT '[]' CHECK (length(dependencias) <= 4000),  -- JSON array de tarefa_ids
    limites_json        TEXT NOT NULL DEFAULT '{}' CHECK (length(limites_json) <= 4000), -- max_acoes, max_minutos, escopo_arquivos[], ferramentas_permitidas[]
    estado              TEXT NOT NULL DEFAULT 'ocioso' CHECK (estado IN (
                        'ocioso', 'planejando', 'executando', 'aguardando_aprovacao',
                        'concluido', 'falhou', 'cancelado')),
    tentativas          INTEGER NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
    max_tentativas      INTEGER NOT NULL DEFAULT 3 CHECK (max_tentativas > 0),
    criado_em           TEXT NOT NULL,
    iniciada_em         TEXT,
    concluida_em        TEXT,
    resultado_json      TEXT CHECK (resultado_json IS NULL OR length(resultado_json) <= 20000),
    erro                TEXT CHECK (erro IS NULL OR length(erro) <= 3000)
);
CREATE INDEX multiagente_tarefas_plano ON multiagente_tarefas (plano_id, papel, estado);
CREATE UNIQUE INDEX multiagente_tarefas_unique ON multiagente_tarefas (plano_id, tarefa_id);

-- Execuções de tarefas (histórico de cada tentativa de execução)
CREATE TABLE multiagente_execucoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tarefa_id           INTEGER NOT NULL REFERENCES multiagente_tarefas (id),
    tentativa           INTEGER NOT NULL CHECK (tentativa > 0),
    agente_nome         TEXT NOT NULL CHECK (length(agente_nome) BETWEEN 1 AND 100),  -- ex.: "planner-1-planner-0"
    ferramentas_json    TEXT NOT NULL DEFAULT '[]' CHECK (length(ferramentas_json) <= 4000),
    entrada_json        TEXT NOT NULL DEFAULT '{}' CHECK (length(entrada_json) <= 20000),
    saida_json          TEXT CHECK (saida_json IS NULL OR length(saida_json) <= 50000),
    estado              TEXT NOT NULL DEFAULT 'em_andamento' CHECK (estado IN (
                        'em_andamento', 'concluida', 'falhou', 'timeout', 'cancelada')),
    erro                TEXT CHECK (erro IS NULL OR length(erro) <= 3000),
    iniciada_em         TEXT NOT NULL,
    concluida_em        TEXT
);
CREATE INDEX multiagente_execucoes_tarefa ON multiagente_execucoes (tarefa_id, tentativa);

-- Revisões (resultado da avaliação do Reviewer)
CREATE TABLE multiagente_revisoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tarefa_id           INTEGER NOT NULL REFERENCES multiagente_tarefas (id),  -- tarefa do reviewer
    tarefa_executada_id INTEGER NOT NULL REFERENCES multiagente_tarefas (id),  -- tarefa do executor que foi revisada
    execucao_id         INTEGER NOT NULL REFERENCES multiagente_execucoes (id),
    aprovada            INTEGER NOT NULL CHECK (aprovada IN (0, 1)),
    criterios_json      TEXT NOT NULL DEFAULT '[]' CHECK (length(criterios_json) <= 4000),
    evidencias_json     TEXT NOT NULL DEFAULT '[]' CHECK (length(evidencias_json) <= 20000),
    problemas_json      TEXT NOT NULL DEFAULT '[]' CHECK (length(problemas_json) <= 20000),
    justificativa       TEXT NOT NULL CHECK (length(justificativa) BETWEEN 1 AND 4000),
    necessita_reexecucao INTEGER NOT NULL DEFAULT 0 CHECK (necessita_reexecucao IN (0, 1)),
    recomendacoes_json  TEXT NOT NULL DEFAULT '[]' CHECK (length(recomendacoes_json) <= 4000),
    rodada              INTEGER NOT NULL DEFAULT 1 CHECK (rodada > 0),
    max_rodadas         INTEGER NOT NULL DEFAULT 3 CHECK (max_rodadas > 0),
    criada_em           TEXT NOT NULL
);
CREATE INDEX multiagente_revisoes_tarefa ON multiagente_revisoes (tarefa_executada_id, rodada);

-- Histórico de transições de estado do plano multiagente
CREATE TABLE multiagente_historico (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    plano_id        INTEGER NOT NULL REFERENCES multiagente_planos (id),
    tarefa_id       INTEGER REFERENCES multiagente_tarefas (id),  -- NULL = transição do plano inteiro
    de_estado       TEXT,
    para_estado     TEXT NOT NULL,
    agente_responsavel TEXT CHECK (agente_responsavel IS NULL OR length(agente_responsavel) <= 100),
    detalhes_json   TEXT CHECK (detalhes_json IS NULL OR length(detalhes_json) <= 4000),
    em              TEXT NOT NULL
);
CREATE INDEX multiagente_historico_plano ON multiagente_historico (plano_id, em);
CREATE INDEX multiagente_historico_tarefa ON multiagente_historico (tarefa_id, em);

-- Limites configuráveis do orquestrador (persistidos para sobrevivência a restart)
CREATE TABLE multiagente_limites (
    chave           TEXT PRIMARY KEY CHECK (length(chave) BETWEEN 1 AND 100),
    valor           TEXT NOT NULL,
    descricao       TEXT CHECK (descricao IS NULL OR length(descricao) <= 500),
    atualizado_em   TEXT NOT NULL
);
INSERT INTO multiagente_limites (chave, valor, descricao, atualizado_em) VALUES
    ('max_tentativas_execucao', '3', 'Máximo de tentativas de execução por tarefa', datetime('now')),
    ('max_rodadas_revisao', '3', 'Máximo de rodadas de revisão por tarefa', datetime('now')),
    ('timeout_tarefa_segundos', '1800', 'Timeout máximo por tarefa (30 min)', datetime('now')),
    ('timeout_missao_segundos', '86400', 'Timeout máximo da missão completa (24h)', datetime('now')),
    ('max_tarefas_simultaneas', '5', 'Máximo de tarefas executando simultaneamente', datetime('now')),
    ('max_acoes_por_tarefa', '50', 'Máximo de ações por tarefa', datetime('now')),
    ('max_minutos_por_tarefa', '30', 'Máximo de minutos por tarefa', datetime('now'));

-- Busca universal: fonte 7 = multiagente_plano, 8 = multiagente_tarefa
CREATE TRIGGER busca_multiagente_plano_ai AFTER INSERT ON multiagente_planos BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto) VALUES (
        new.id * 8 + 7, 'multiagente_plano', new.missao_id, new.criado_por, new.criado_em, 
        'Plano multiagente v' || new.versao, new.objetivo);
END;
CREATE TRIGGER busca_multiagente_tarefa_ai AFTER INSERT ON multiagente_tarefas BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto) VALUES (
        new.id * 8 + 8, 'multiagente_tarefa', new.plano_id, new.papel, new.criado_em,
        'Tarefa ' || new.tarefa_id || ' (' || new.papel || ')', new.objetivo);
END;