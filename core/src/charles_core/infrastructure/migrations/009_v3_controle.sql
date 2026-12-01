-- Charles 3.0, etapa 1: PARAR (pausa cooperativa), pânico e preferências do painel.
-- Só cria tabelas: nenhum dado existente é alterado.

-- O que o Daniel mandou cada agente fazer. Sem linha = seguir normalmente.
CREATE TABLE agente_controle (
    agente  TEXT PRIMARY KEY CHECK (length(agente) BETWEEN 1 AND 40),
    comando TEXT NOT NULL CHECK (comando IN ('pausar', 'encerrar')),
    motivo  TEXT CHECK (motivo IS NULL OR length(motivo) <= 200),
    por     TEXT NOT NULL CHECK (length(por) <= 40),
    em      TEXT NOT NULL
);

-- Estado que vale para todos (uma linha só): "pausar todos" e o pânico.
CREATE TABLE controle_geral (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    pausa_geral INTEGER NOT NULL DEFAULT 0 CHECK (pausa_geral IN (0, 1)),
    panico      INTEGER NOT NULL DEFAULT 0 CHECK (panico IN (0, 1)),
    desde       TEXT,
    por         TEXT CHECK (por IS NULL OR length(por) <= 40)
);
INSERT INTO controle_geral (id) VALUES (1);

-- Preferências do painel por usuário (edição, tema, densidade, atalhos, perfis de layout).
-- valor_json é validado na aplicação (lista fechada de chaves e tamanho máximo).
CREATE TABLE preferencias (
    usuario       TEXT NOT NULL CHECK (length(usuario) BETWEEN 1 AND 32),
    chave         TEXT NOT NULL CHECK (length(chave) BETWEEN 1 AND 40),
    valor_json    TEXT NOT NULL CHECK (length(valor_json) <= 8000),
    atualizado_em TEXT NOT NULL,
    PRIMARY KEY (usuario, chave)
)
