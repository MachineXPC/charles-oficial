-- Charles 3.0, Autorregeneração: Reprodução, Correção, Testes, Revisão, Aprovação
-- Só acrescenta: nenhuma linha existente muda.
CREATE TABLE reproducoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    incidente_id          TEXT NOT NULL REFERENCES incidentes (incidente_id),
    sucesso               INTEGER NOT NULL CHECK (sucesso IN (0, 1)),
    passos                TEXT NOT NULL, -- JSON array
    ambiente_isolado_id   TEXT,
    logs                  TEXT NOT NULL, -- JSON array
    artefatos             TEXT NOT NULL, -- JSON object
    erro                  TEXT,
    tentativa             INTEGER NOT NULL DEFAULT 1,
    criado_em             TEXT NOT NULL
);
CREATE INDEX reproducoes_incidente ON reproducoes (incidente_id);

CREATE TABLE correcoes_candidatas (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    incidente_id          TEXT NOT NULL REFERENCES incidentes (incidente_id),
    diff                  TEXT NOT NULL,
    arquivos_afetados     TEXT NOT NULL, -- JSON array
    testes_regressao      TEXT NOT NULL, -- JSON array
    hipoteses_correcao    TEXT NOT NULL,
    hash_versao_testada   TEXT NOT NULL CHECK (length(hash_versao_testada) >= 8),
    autor_id              TEXT NOT NULL,
    branch_manutencao     TEXT NOT NULL,
    status                TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente','testando','revisando','aprovada','rejeitada','implantada')),
    criado_em             TEXT NOT NULL,
    atualizado_em         TEXT NOT NULL
);
CREATE INDEX correcoes_incidente ON correcoes_candidatas (incidente_id);
CREATE INDEX correcoes_hash ON correcoes_candidatas (hash_versao_testada);

CREATE TABLE resultados_testes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    correcao_id           INTEGER NOT NULL REFERENCES correcoes_candidatas (id),
    passou                INTEGER NOT NULL CHECK (passou IN (0, 1)),
    relatorio             TEXT NOT NULL, -- JSON object
    cobertura             TEXT NOT NULL, -- JSON object
    metricas              TEXT NOT NULL, -- JSON object
    hash_versao_testada   TEXT NOT NULL,
    duracao_segundos      INTEGER NOT NULL,
    criado_em             TEXT NOT NULL
);
CREATE INDEX resultados_correcao ON resultados_testes (correcao_id);

CREATE TABLE revisoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    correcao_id           INTEGER NOT NULL REFERENCES correcoes_candidatas (id),
    aprovada              INTEGER NOT NULL CHECK (aprovada IN (0, 1)),
    revisor_id            TEXT NOT NULL,
    comentarios           TEXT NOT NULL, -- JSON array
    riscos_identificados  TEXT NOT NULL, -- JSON array
    checklist             TEXT NOT NULL, -- JSON object
    timestamp             TEXT NOT NULL
);
CREATE INDEX revisoes_correcao ON revisoes (correcao_id);

CREATE TABLE aprovacoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    correcao_id           INTEGER NOT NULL REFERENCES correcoes_candidatas (id),
    hash_versao_aprovada  TEXT NOT NULL CHECK (length(hash_versao_aprovada) >= 8),
    aprovador_id          TEXT NOT NULL,
    timestamp             TEXT NOT NULL,
    escopo_aprovado       TEXT NOT NULL, -- JSON array
    expiracao             TEXT NOT NULL,
    assinatura            TEXT,
    sessao_id             TEXT,
    status                TEXT NOT NULL DEFAULT 'valida' CHECK (status IN ('valida','expirada','recusada','invalidada')),
    criado_em             TEXT NOT NULL
);
CREATE INDEX aprovacoes_correcao ON aprovacoes (correcao_id);
CREATE INDEX aprovacoes_hash ON aprovacoes (hash_versao_aprovada);
CREATE INDEX aprovacoes_status ON aprovacoes (status);