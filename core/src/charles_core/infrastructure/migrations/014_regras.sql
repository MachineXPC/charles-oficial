-- Charles 3.0, etapa 2e: regras que o Daniel ensina. Só acrescenta.
-- R2: efeito só 'perguntar' ou 'negar'. Não existe regra de aprovar, nem no banco.
CREATE TABLE regras_ensinadas (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    efeito     TEXT NOT NULL CHECK (efeito IN ('perguntar', 'negar')),
    casamento  TEXT NOT NULL CHECK (casamento IN ('contem', 'comeca', 'regex')),
    padrao     TEXT NOT NULL CHECK (length(padrao) BETWEEN 1 AND 200),
    ferramenta TEXT CHECK (ferramenta IS NULL OR length(ferramenta) BETWEEN 1 AND 64),
    agente     TEXT CHECK (agente IS NULL OR length(agente) BETWEEN 1 AND 40),
    motivo     TEXT NOT NULL CHECK (length(motivo) BETWEEN 1 AND 300),
    ativa      INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    criada_por TEXT NOT NULL CHECK (length(criada_por) BETWEEN 1 AND 64),
    criada_em  TEXT NOT NULL
);
-- Precedentes: procurar decisões já resolvidas pela ferramenta, das mais novas para as mais velhas.
CREATE INDEX decisoes_ferramenta ON decisoes (ferramenta, resolvida_em)
