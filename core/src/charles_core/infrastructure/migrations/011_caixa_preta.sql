-- Charles 3.0, etapa 2: caixa-preta (registro encadeado por hash). Só cria a tabela.
CREATE TABLE caixa_preta (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    em            TEXT NOT NULL,
    agente        TEXT NOT NULL CHECK (length(agente) BETWEEN 1 AND 40),
    tipo          TEXT NOT NULL CHECK (length(tipo) BETWEEN 1 AND 40),
    texto         TEXT NOT NULL CHECK (length(texto) <= 2000),
    hash_anterior TEXT NOT NULL CHECK (length(hash_anterior) = 64),
    hash          TEXT NOT NULL CHECK (length(hash) = 64)
);
CREATE INDEX caixa_preta_em ON caixa_preta (em);
CREATE INDEX caixa_preta_agente ON caixa_preta (agente, id)
