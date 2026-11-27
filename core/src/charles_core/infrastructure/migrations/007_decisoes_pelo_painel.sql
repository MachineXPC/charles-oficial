-- Etapa 2 da bancada: decidir pelo painel, trocar o modo e falar com os agentes.
-- Só acrescenta: nenhuma linha existente é alterada.
ALTER TABLE decisoes ADD COLUMN resposta TEXT CHECK (resposta IS NULL OR length(resposta) <= 500);

CREATE TABLE agentes_config (
    chave TEXT PRIMARY KEY CHECK (length(chave) BETWEEN 1 AND 40),
    valor TEXT NOT NULL CHECK (length(valor) <= 200)
);

CREATE TABLE agentes_mensagens (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agente      TEXT NOT NULL CHECK (length(agente) BETWEEN 1 AND 40),
    texto       TEXT NOT NULL CHECK (length(texto) BETWEEN 1 AND 2000),
    autor       TEXT NOT NULL CHECK (length(autor) BETWEEN 1 AND 64),
    criada_em   TEXT NOT NULL,
    entregue_em TEXT
);
CREATE INDEX agentes_mensagens_fila ON agentes_mensagens(agente, entregue_em)
