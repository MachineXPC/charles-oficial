-- Charles 3.0, MIS-11: missões recorrentes. Só acrescenta: nenhuma linha existente muda.
-- Cada vez só CRIA uma missão no backlog copiando a missão-modelo (o portão do plano continua).
CREATE TABLE recorrencias (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    modelo_id     INTEGER NOT NULL REFERENCES missoes (id),
    horario       TEXT NOT NULL CHECK (length(horario) BETWEEN 1 AND 40),
    ativa         INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    ultima_em     TEXT NOT NULL,
    ultima_missao INTEGER REFERENCES missoes (id),
    autor         TEXT NOT NULL CHECK (length(autor) BETWEEN 1 AND 64),
    criada_em     TEXT NOT NULL
);
CREATE INDEX recorrencias_modelo ON recorrencias (modelo_id);
