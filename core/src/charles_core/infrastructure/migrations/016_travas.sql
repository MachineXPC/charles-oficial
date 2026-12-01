-- Charles 3.0, etapa 4b: arquivos travados por agente (OFI-05). Só cria a tabela.
-- Cada trava tem uma regra "negar" ligada (regras_ensinadas): apagar a trava apaga a regra.
CREATE TABLE travas (
    agente   TEXT NOT NULL CHECK (length(agente) BETWEEN 1 AND 40),
    caminho  TEXT NOT NULL CHECK (length(caminho) BETWEEN 1 AND 300),
    regra_id INTEGER NOT NULL,
    por      TEXT NOT NULL CHECK (length(por) <= 40),
    em       TEXT NOT NULL,
    PRIMARY KEY (agente, caminho)
)
