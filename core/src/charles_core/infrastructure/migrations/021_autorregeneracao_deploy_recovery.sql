-- Charles 3.0, Autorregeneração: Aplicação (Deploy), Verificação, Recuperação
-- Só acrescenta: nenhuma linha existente muda.
CREATE TABLE aplicacoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    correcao_id           INTEGER NOT NULL REFERENCES correcoes_candidatas (id),
    aprovacao_id          INTEGER NOT NULL REFERENCES aprovacoes (id),
    sucesso               INTEGER NOT NULL CHECK (sucesso IN (0, 1)),
    versao_anterior_hash  TEXT NOT NULL,
    versao_nova_hash      TEXT NOT NULL,
    tempo_deploy_segundos INTEGER NOT NULL,
    rollback_automatico   INTEGER NOT NULL DEFAULT 0 CHECK (rollback_automatico IN (0, 1)),
    saude_pos_deploy      TEXT NOT NULL, -- JSON object
    steps                 TEXT NOT NULL, -- JSON array
    erro                  TEXT,
    criado_em             TEXT NOT NULL,
    concluido_em          TEXT
);
CREATE INDEX aplicacoes_correcao ON aplicacoes (correcao_id);
CREATE INDEX aplicacoes_aprovacao ON aplicacoes (aprovacao_id);

CREATE TABLE verificacoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    aplicacao_id          INTEGER NOT NULL REFERENCES aplicacoes (id),
    saudavel              INTEGER NOT NULL CHECK (saudavel IN (0, 1)),
    metricas              TEXT NOT NULL, -- JSON object
    anomalias             TEXT NOT NULL, -- JSON array
    janela_inicio         TEXT NOT NULL,
    janela_fim            TEXT NOT NULL,
    acao                  TEXT NOT NULL CHECK (acao IN ('concluido','rollback','monitoramento_estendido')),
    criado_em             TEXT NOT NULL
);
CREATE INDEX verificacoes_aplicacao ON verificacoes (aplicacao_id);

CREATE TABLE recuperacoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    incidente_id          TEXT NOT NULL REFERENCES incidentes (incidente_id),
    cenario               TEXT NOT NULL CHECK (cenario IN ('a','b','c','d','e','f')),
    acao                  TEXT NOT NULL CHECK (acao IN ('rollback_codigo','rollback_banco','restart_servico','notify_humano','halt','escalacao_humana')),
    sucesso               INTEGER NOT NULL CHECK (sucesso IN (0, 1)),
    evidencias            TEXT NOT NULL, -- JSON array
    tempo_decorrido_segundos INTEGER NOT NULL,
    versao_restaurada_hash TEXT,
    contador              INTEGER NOT NULL DEFAULT 1,
    criado_em             TEXT NOT NULL
);
CREATE INDEX recuperacoes_incidente ON recuperacoes (incidente_id);
CREATE INDEX recuperacoes_contador ON recuperacoes (contador);