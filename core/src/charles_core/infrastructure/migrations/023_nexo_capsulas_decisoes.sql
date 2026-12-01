-- Charles 3.0, NEXO: Cápsulas, Ponto de Retomada, Referências, Decisões
-- Só acrescenta: nenhuma linha existente muda.
CREATE TABLE capsulas (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    capsula_id            TEXT NOT NULL UNIQUE CHECK (length(capsula_id) = 36),
    format_version        TEXT NOT NULL DEFAULT '1.0.0',
    exported_at           TEXT NOT NULL,
    counts                TEXT NOT NULL, -- JSON object
    entities              TEXT NOT NULL, -- JSON object (all entities)
    retrospect_point      TEXT, -- JSON object
    artifact_references   TEXT NOT NULL, -- JSON array
    external_references   TEXT NOT NULL, -- JSON array
    checksum              TEXT NOT NULL CHECK (checksum LIKE 'sha256:%'),
    criado_em             TEXT NOT NULL
);
CREATE INDEX capsulas_checksum ON capsulas (checksum);

CREATE TABLE retrospect_points (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id            TEXT NOT NULL REFERENCES missoes (id),
    objective             TEXT NOT NULL,
    current_path          TEXT NOT NULL,
    last_decision         TEXT,
    completed_tasks       TEXT NOT NULL, -- JSON array
    pending_items         TEXT NOT NULL, -- JSON array
    blocking_items        TEXT NOT NULL, -- JSON array
    unverified_hypotheses TEXT NOT NULL, -- JSON array
    next_action           TEXT,
    generated_at          TEXT NOT NULL
);
CREATE INDEX retrospect_mission ON retrospect_points (mission_id);

CREATE TABLE referencias_artefatos (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_id                TEXT NOT NULL UNIQUE CHECK (length(ref_id) = 36),
    name                  TEXT NOT NULL,
    type                  TEXT NOT NULL,
    reference             TEXT NOT NULL,
    state                 TEXT NOT NULL,
    size                  INTEGER,
    checksum              TEXT,
    related_to            TEXT,
    criado_em             TEXT NOT NULL
);

CREATE TABLE referencias_externas (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_id                TEXT NOT NULL UNIQUE CHECK (length(ref_id) = 36),
    description           TEXT NOT NULL,
    url                   TEXT NOT NULL,
    related_to            TEXT,
    note                  TEXT,
    criado_em             TEXT NOT NULL
);

CREATE TABLE decisoes_nexo (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    decisao_id            TEXT NOT NULL UNIQUE CHECK (length(decisao_id) = 36),
    mission_id            TEXT NOT NULL REFERENCES missoes (id),
    context               TEXT NOT NULL CHECK (length(context) <= 5000),
    alternatives_considered TEXT NOT NULL, -- JSON array
    chosen_alternative_id TEXT NOT NULL,
    justification         TEXT NOT NULL CHECK (length(justification) BETWEEN 1 AND 10000),
    evidence_ids          TEXT NOT NULL, -- JSON array
    revisit_conditions    TEXT NOT NULL, -- JSON array
    decided_at            TEXT NOT NULL,
    revision              INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX decisoes_mission ON decisoes_nexo (mission_id);