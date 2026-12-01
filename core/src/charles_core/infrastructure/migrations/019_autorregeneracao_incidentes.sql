-- Charles 3.0, Autorregeneração: Incidentes e Diagnósticos
-- Só acrescenta: nenhuma linha existente muda.
CREATE TABLE incidentes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    incidente_id          TEXT NOT NULL UNIQUE CHECK (length(incidente_id) = 36),
    timestamp             TEXT NOT NULL,
    fonte                 TEXT NOT NULL CHECK (fonte IN ('auditoria','metrica','ferramenta','teste','usuario')),
    sintomas              TEXT NOT NULL, -- JSON array
    severidade            TEXT NOT NULL CHECK (severidade IN ('baixa','media','alta','critica')),
    contexto_sanitizado   TEXT NOT NULL, -- JSON object
    status                TEXT NOT NULL DEFAULT 'novo' CHECK (status IN ('novo','classificado','reproduzindo','corrigindo','testando','revisando','aprovando','aplicando','verificando','recuperando','concluido','arquivado','escalado','cancelado_usuario')),
    contador_reproducao   INTEGER NOT NULL DEFAULT 0,
    contador_correcao     INTEGER NOT NULL DEFAULT 0,
    contador_revisao      INTEGER NOT NULL DEFAULT 0,
    contador_deploy       INTEGER NOT NULL DEFAULT 0,
    contador_recovery     INTEGER NOT NULL DEFAULT 0,
    criado_em             TEXT NOT NULL,
    atualizado_em         TEXT NOT NULL
);
CREATE INDEX incidentes_status ON incidentes (status);
CREATE INDEX incidentes_severidade ON incidentes (severidade);

CREATE TABLE diagnosticos (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    incidente_id          TEXT NOT NULL REFERENCES incidentes (incidente_id),
    tipo                  TEXT NOT NULL CHECK (tipo IN ('bug','config','indisponibilidade')),
    componente_afetado    TEXT NOT NULL,
    hipotesa_raiz         TEXT NOT NULL,
    reproduzivel          INTEGER NOT NULL DEFAULT 1 CHECK (reproduzivel IN (0, 1)),
    prioridade            TEXT NOT NULL CHECK (prioridade IN ('P1','P2','P3')),
    tags                  TEXT NOT NULL, -- JSON array
    classificador_id      TEXT NOT NULL,
    confianca             REAL NOT NULL CHECK (confianca >= 0 AND confianca <= 1),
    alternativas_consideradas TEXT NOT NULL, -- JSON array
    criado_em             TEXT NOT NULL
);
CREATE INDEX diagnosticos_incidente ON diagnosticos (incidente_id);