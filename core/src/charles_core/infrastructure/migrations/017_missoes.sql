-- Charles 3.0, etapa 5a: missões (sistema MISSÃO). Só acrescenta: nenhuma linha existente muda.
-- Os estados seguem a spec 6.4. Os campos de texto já chegam limpos (limpar_texto, R4).
CREATE TABLE missoes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo         TEXT NOT NULL CHECK (length(titulo) BETWEEN 1 AND 120),
    objetivo       TEXT NOT NULL CHECK (length(objetivo) BETWEEN 1 AND 4000),
    criterios      TEXT NOT NULL DEFAULT '[]' CHECK (length(criterios) <= 8000),
    prioridade     TEXT NOT NULL DEFAULT 'media' CHECK (prioridade IN ('baixa', 'media', 'alta')),
    prazo          TEXT,
    max_acoes      INTEGER CHECK (max_acoes IS NULL OR max_acoes > 0),
    max_minutos    INTEGER CHECK (max_minutos IS NULL OR max_minutos > 0),
    coleira        TEXT NOT NULL DEFAULT '{}' CHECK (length(coleira) <= 4000),
    repositorio    TEXT CHECK (repositorio IS NULL OR length(repositorio) <= 400),
    projeto_id     INTEGER,
    estado         TEXT NOT NULL DEFAULT 'backlog' CHECK (estado IN (
                       'backlog', 'planejando', 'aguardando_plano', 'executando',
                       'em_revisao', 'entregue', 'pausada', 'cancelada')),
    antes_da_pausa TEXT CHECK (antes_da_pausa IS NULL OR antes_da_pausa IN ('planejando', 'executando')),
    motivo_pausa   TEXT CHECK (motivo_pausa IS NULL OR length(motivo_pausa) <= 300),
    agente         TEXT CHECK (agente IS NULL OR length(agente) BETWEEN 1 AND 40),
    branch         TEXT CHECK (branch IS NULL OR length(branch) <= 200),
    autor          TEXT NOT NULL CHECK (length(autor) BETWEEN 1 AND 64),
    criada_em      TEXT NOT NULL,
    atualizada_em  TEXT NOT NULL
);
CREATE INDEX missoes_estado ON missoes (estado, prioridade);
CREATE UNIQUE INDEX missoes_agente ON missoes (agente) WHERE agente IS NOT NULL;

-- Plano aprovado (MIS-02): cópia dos passos do TodoWrite no momento em que o Daniel aprovou.
CREATE TABLE missao_plano (
    missao_id INTEGER NOT NULL REFERENCES missoes (id),
    ordem     INTEGER NOT NULL CHECK (ordem BETWEEN 1 AND 30),
    texto     TEXT NOT NULL CHECK (length(texto) BETWEEN 1 AND 500),
    PRIMARY KEY (missao_id, ordem)
);

-- Linha do tempo da missão (transições, pausas do detector, aceitar/reverter).
CREATE TABLE missao_eventos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    missao_id INTEGER NOT NULL REFERENCES missoes (id),
    em        TEXT NOT NULL,
    tipo      TEXT NOT NULL CHECK (length(tipo) BETWEEN 1 AND 40),
    de        TEXT,
    para      TEXT,
    por       TEXT NOT NULL CHECK (length(por) BETWEEN 1 AND 64),
    texto     TEXT CHECK (texto IS NULL OR length(texto) <= 1000)
);
CREATE INDEX missao_eventos_missao ON missao_eventos (missao_id, id);

-- Relatório de entrega (MIS-04), gerado ao chegar em em_revisao. JSON já sanitizado.
CREATE TABLE missao_relatorios (
    missao_id INTEGER PRIMARY KEY REFERENCES missoes (id),
    em        TEXT NOT NULL,
    conteudo  TEXT NOT NULL CHECK (length(conteudo) <= 200000)
);

-- Dependências (MIS-08): missao_id depende de depende_de. Ciclos são recusados no domínio.
CREATE TABLE missao_dependencias (
    missao_id  INTEGER NOT NULL REFERENCES missoes (id),
    depende_de INTEGER NOT NULL REFERENCES missoes (id),
    PRIMARY KEY (missao_id, depende_de),
    CHECK (missao_id <> depende_de)
);

-- Busca universal (012): fonte 6 = missão.
CREATE TRIGGER busca_missao_ai AFTER INSERT ON missoes BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto) VALUES (
        new.id * 8 + 6, 'missao', new.id, new.agente, new.atualizada_em, new.titulo,
        new.objetivo || ' ' || new.criterios);
END;
CREATE TRIGGER busca_missao_au AFTER UPDATE OF titulo, objetivo, criterios, agente ON missoes BEGIN
    UPDATE busca SET agente = new.agente, em = new.atualizada_em, titulo = new.titulo,
                     texto = new.objetivo || ' ' || new.criterios
    WHERE rowid = new.id * 8 + 6;
END
