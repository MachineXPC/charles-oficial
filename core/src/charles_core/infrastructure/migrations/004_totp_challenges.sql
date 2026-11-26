-- Desafios do 2FA (TOTP) no banco, não na memória do processo: assim o consumo do desafio e o
-- avanço do contador acontecem numa só transação (atômico entre threads e entre processos).
-- Só cria tabela: nenhum dado existente é alterado.
CREATE TABLE totp_challenges (
    key_hash   TEXT PRIMARY KEY CHECK (length(key_hash) = 64),
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kiosk      INTEGER NOT NULL CHECK (kiosk IN (0, 1)),
    ip         TEXT NOT NULL CHECK (length(ip) <= 64),
    expires_at TEXT NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0)
);
CREATE INDEX totp_challenges_expires ON totp_challenges(expires_at)
