-- Avisos no celular (Telegram): estado persistido para não repetir avisos após reiniciar
-- e fila de saída para não perder avisos quando a internet cai.
CREATE TABLE notify_alerts (
    key           TEXT PRIMARY KEY CHECK (length(key) <= 200),
    name          TEXT NOT NULL CHECK (length(name) <= 100),
    severity      TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    summary       TEXT NOT NULL CHECK (length(summary) <= 300),
    node          TEXT CHECK (node IS NULL OR length(node) <= 40),
    first_seen    TEXT NOT NULL,
    missing_since TEXT,
    notified      INTEGER NOT NULL DEFAULT 0 CHECK (notified IN (0, 1))
);

CREATE TABLE notify_outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    text       TEXT NOT NULL CHECK (length(text) <= 4096)
);

CREATE TABLE notify_state (
    key   TEXT PRIMARY KEY CHECK (length(key) <= 40),
    value TEXT NOT NULL CHECK (length(value) <= 200)
);
