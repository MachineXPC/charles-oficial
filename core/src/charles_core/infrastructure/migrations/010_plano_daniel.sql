-- Charles 3.0, etapa 2: a camada "plano do Daniel" (o plano que ele escreve para um agente).
-- Só cria a tabela: o plano do agente (agentes.plano, vindo do TodoWrite) continua como está.
CREATE TABLE plano_daniel (
    agente TEXT PRIMARY KEY CHECK (length(agente) BETWEEN 1 AND 40),
    passos TEXT NOT NULL CHECK (length(passos) <= 16000),
    por    TEXT NOT NULL CHECK (length(por) <= 40),
    em     TEXT NOT NULL
)
