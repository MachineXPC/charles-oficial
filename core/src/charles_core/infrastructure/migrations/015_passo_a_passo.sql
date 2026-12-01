-- Charles 3.0, etapa 3d: modo passo a passo da Cabine (CAB-03). Só cria a tabela.
-- Uma linha = este agente para depois de cada passo concluído do plano, até o Daniel liberar.
CREATE TABLE passo_a_passo (
    agente TEXT PRIMARY KEY CHECK (length(agente) BETWEEN 1 AND 40),
    por    TEXT NOT NULL CHECK (length(por) <= 40),
    desde  TEXT NOT NULL
)
