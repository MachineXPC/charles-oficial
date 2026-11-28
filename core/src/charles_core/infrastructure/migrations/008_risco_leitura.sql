-- Charles 3.0, etapa 0: nova classe de risco 'leitura' (somente leitura, reconhecida com certeza).
-- O SQLite não altera CHECK no lugar, então a tabela é recriada com as mesmas colunas e os dados são copiados.
CREATE TABLE decisoes_nova (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    agente        TEXT NOT NULL CHECK (length(agente) BETWEEN 1 AND 40),
    chave         TEXT NOT NULL CHECK (length(chave) BETWEEN 16 AND 64),
    tipo          TEXT NOT NULL CHECK (tipo IN ('permissao', 'pergunta')),
    ferramenta    TEXT CHECK (ferramenta IS NULL OR length(ferramenta) <= 64),
    resumo        TEXT NOT NULL CHECK (length(resumo) <= 300),
    detalhe       TEXT CHECK (detalhe IS NULL OR length(detalhe) <= 2000),
    risco         TEXT NOT NULL CHECK (risco IN ('leitura', 'normal', 'alto', 'irreversivel')),
    opcoes        TEXT NOT NULL DEFAULT '[]' CHECK (length(opcoes) <= 2000),
    status        TEXT NOT NULL CHECK (status IN ('pendente', 'aprovada', 'negada', 'expirada')),
    criada_em     TEXT NOT NULL,
    resolvida_em  TEXT,
    resolvida_por TEXT CHECK (resolvida_por IS NULL OR length(resolvida_por) <= 40),
    resposta      TEXT CHECK (resposta IS NULL OR length(resposta) <= 500)
);
INSERT INTO decisoes_nova (id, agente, chave, tipo, ferramenta, resumo, detalhe, risco, opcoes, status, criada_em, resolvida_em, resolvida_por, resposta)
    SELECT id, agente, chave, tipo, ferramenta, resumo, detalhe, risco, opcoes, status, criada_em, resolvida_em, resolvida_por, resposta FROM decisoes;
DROP TABLE decisoes;
ALTER TABLE decisoes_nova RENAME TO decisoes;
CREATE UNIQUE INDEX decisoes_pendente_unica ON decisoes(agente, chave) WHERE status = 'pendente';
CREATE INDEX decisoes_status ON decisoes(status, criada_em)
