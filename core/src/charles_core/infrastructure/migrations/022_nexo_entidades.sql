-- Charles 3.0, NEXO: Alternativas, Hipóteses, Experimentos, Evidências
-- Só acrescenta: nenhuma linha existente muda.
CREATE TABLE alternativas (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    alternativa_id        TEXT NOT NULL UNIQUE CHECK (length(alternativa_id) = 36),
    mission_id            TEXT NOT NULL REFERENCES missoes (id),
    parent_alternativa_id TEXT REFERENCES alternativas (alternativa_id),
    title                 TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    proposal              TEXT NOT NULL CHECK (length(proposal) BETWEEN 1 AND 10000),
    assumptions           TEXT NOT NULL, -- JSON array
    risks                 TEXT NOT NULL, -- JSON array
    expected_benefits     TEXT NOT NULL, -- JSON array
    state                 TEXT NOT NULL DEFAULT 'exploring' CHECK (state IN ('exploring','chosen','discarded')),
    discard_reason        TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    revision              INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX alternativas_mission ON alternativas (mission_id);
CREATE INDEX alternativas_parent ON alternativas (parent_alternativa_id);
CREATE INDEX alternativas_state ON alternativas (state);

CREATE TABLE hypotheses (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id         TEXT NOT NULL UNIQUE CHECK (length(hypothesis_id) = 36),
    mission_id            TEXT NOT NULL REFERENCES missoes (id),
    alternative_id        TEXT NOT NULL REFERENCES alternativas (alternativa_id),
    text                  TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 5000),
    classification        TEXT NOT NULL CHECK (classification IN ('hypothesis','estimate','observation')),
    origin                TEXT NOT NULL CHECK (origin IN ('user','model','tool')),
    evidence_ids          TEXT NOT NULL, -- JSON array
    validation_condition  TEXT NOT NULL CHECK (length(validation_condition) <= 2000),
    verification_state    TEXT NOT NULL DEFAULT 'unverified' CHECK (verification_state IN ('unverified','verified','refuted')),
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    revision              INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX hypotheses_alternative ON hypotheses (alternative_id);
CREATE INDEX hypotheses_state ON hypotheses (verification_state);

CREATE TABLE experimentos (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    experimento_id        TEXT NOT NULL UNIQUE CHECK (length(experimento_id) = 36),
    alternative_id        TEXT NOT NULL REFERENCES alternativas (alternativa_id),
    hypothesis_id         TEXT NOT NULL REFERENCES hypotheses (hypothesis_id),
    question              TEXT NOT NULL CHECK (length(question) BETWEEN 1 AND 2000),
    procedure             TEXT NOT NULL CHECK (length(procedure) <= 10000),
    preconditions         TEXT NOT NULL, -- JSON array
    approval_criterion    TEXT NOT NULL CHECK (length(approval_criterion) <= 2000),
    state                 TEXT NOT NULL DEFAULT 'not_executed' CHECK (state IN ('not_executed','in_progress','approved','rejected','inconclusive')),
    result                TEXT,
    evidence_ids          TEXT NOT NULL, -- JSON array
    result_origin         TEXT NOT NULL DEFAULT 'manual' CHECK (result_origin IN ('manual','tool_verified','model_suggested')),
    executed_by           TEXT,
    executed_at           TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    revision              INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX experimentos_hypothesis ON experimentos (hypothesis_id);
CREATE INDEX experimentos_state ON experimentos (state);

CREATE TABLE evidencias (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    evidencia_id          TEXT NOT NULL UNIQUE CHECK (length(evidencia_id) = 36),
    type                  TEXT NOT NULL CHECK (type IN ('text','external_ref','artifact')),
    content               TEXT NOT NULL CHECK (length(content) <= 50000),
    origin                TEXT NOT NULL CHECK (length(origin) <= 500),
    recorded_at           TEXT NOT NULL,
    verification_method   TEXT,
    experimento_id        TEXT REFERENCES experimentos (experimento_id),
    checksum              TEXT NOT NULL CHECK (checksum LIKE 'sha256:%')
);
CREATE INDEX evidencias_experimento ON evidencias (experimento_id);