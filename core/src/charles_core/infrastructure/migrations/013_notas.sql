-- Charles 3.0, etapa 2d: notas e memória do Charles (NUC-12). Só acrescenta.
-- R11: o que vem de agente nasce 'sugerida' e com contexto = 0; só o Daniel muda isso.
CREATE TABLE notas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    escopo        TEXT NOT NULL CHECK (escopo IN ('global', 'projeto', 'agente')),
    alvo          TEXT CHECK ((escopo = 'global' AND alvo IS NULL) OR (escopo <> 'global' AND length(alvo) BETWEEN 1 AND 40)),
    titulo        TEXT NOT NULL CHECK (length(titulo) BETWEEN 1 AND 120),
    texto         TEXT NOT NULL CHECK (length(texto) <= 4000),
    tags          TEXT NOT NULL DEFAULT '[]' CHECK (length(tags) <= 400),
    origem        TEXT NOT NULL CHECK (origem IN ('daniel', 'agente')),
    estado        TEXT NOT NULL CHECK (estado IN ('ativa', 'sugerida', 'rejeitada')),
    contexto      INTEGER NOT NULL DEFAULT 0 CHECK (contexto IN (0, 1) AND (contexto = 0 OR estado = 'ativa')),
    autor         TEXT NOT NULL CHECK (length(autor) BETWEEN 1 AND 64),
    criada_em     TEXT NOT NULL,
    atualizada_em TEXT NOT NULL
);
CREATE INDEX notas_escopo ON notas (escopo, alvo, estado);
CREATE INDEX notas_sugeridas ON notas (autor, estado);

-- Busca universal (012): fonte 5 = nota. O agente da busca é o alvo quando a nota é de um agente.
CREATE TRIGGER busca_nota_ai AFTER INSERT ON notas BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto) VALUES (
        new.id * 8 + 5, 'nota', new.id, CASE WHEN new.escopo = 'agente' THEN new.alvo END,
        new.atualizada_em, new.titulo, new.texto || ' ' || new.tags);
END;
CREATE TRIGGER busca_nota_au AFTER UPDATE ON notas BEGIN
    UPDATE busca SET em = new.atualizada_em, titulo = new.titulo, texto = new.texto || ' ' || new.tags
    WHERE rowid = new.id * 8 + 5;
END;
CREATE TRIGGER busca_nota_ad AFTER DELETE ON notas BEGIN
    DELETE FROM busca WHERE rowid = old.id * 8 + 5;
END
