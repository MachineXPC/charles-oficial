-- Charles 3.0, etapa 2c: busca universal (FTS5). Só acrescenta: nenhuma linha existente muda.
--
-- Um índice só para todas as fontes. O rowid é id * 8 + código da fonte (1 decisão, 2 mensagem,
-- 3 caixa-preta, 4 auditoria; 5 e 6 ficam para notas e missões): assim apagar ou atualizar uma
-- linha do índice é uma busca pelo rowid, não uma varredura (a poda da caixa-preta apaga milhares).
--
-- Gatilhos mantêm o índice em dia sozinhos: ninguém no código precisa lembrar de indexar. O texto
-- indexado é cópia do que já foi gravado sanitizado (limpar_texto, R4).
-- remove_diacritics 2: "decisao" acha "decisão".
CREATE VIRTUAL TABLE busca USING fts5(
    fonte UNINDEXED,
    ref UNINDEXED,
    agente UNINDEXED,
    em UNINDEXED,
    titulo,
    texto,
    tokenize = 'unicode61 remove_diacritics 2'
);

INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    SELECT id * 8 + 1, 'decisao', id, agente, criada_em, resumo,
           coalesce(ferramenta, '') || ' ' || coalesce(detalhe, '') || ' ' || coalesce(resposta, '')
    FROM decisoes;
INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    SELECT id * 8 + 2, 'mensagem', id, agente, criada_em, '', texto FROM agentes_mensagens;
INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    SELECT id * 8 + 3, 'caixa_preta', id, agente, em, tipo, texto FROM caixa_preta;
INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    SELECT id * 8 + 4, 'auditoria', id, NULL, at, event, detail FROM audit_log;

CREATE TRIGGER busca_decisao_ai AFTER INSERT ON decisoes BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto) VALUES (
        new.id * 8 + 1, 'decisao', new.id, new.agente, new.criada_em, new.resumo,
        coalesce(new.ferramenta, '') || ' ' || coalesce(new.detalhe, '') || ' ' || coalesce(new.resposta, ''));
END;
CREATE TRIGGER busca_decisao_au AFTER UPDATE ON decisoes BEGIN
    UPDATE busca SET titulo = new.resumo,
        texto = coalesce(new.ferramenta, '') || ' ' || coalesce(new.detalhe, '') || ' ' || coalesce(new.resposta, '')
    WHERE rowid = new.id * 8 + 1;
END;
CREATE TRIGGER busca_decisao_ad AFTER DELETE ON decisoes BEGIN
    DELETE FROM busca WHERE rowid = old.id * 8 + 1;
END;

CREATE TRIGGER busca_mensagem_ai AFTER INSERT ON agentes_mensagens BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    VALUES (new.id * 8 + 2, 'mensagem', new.id, new.agente, new.criada_em, '', new.texto);
END;
CREATE TRIGGER busca_mensagem_ad AFTER DELETE ON agentes_mensagens BEGIN
    DELETE FROM busca WHERE rowid = old.id * 8 + 2;
END;

CREATE TRIGGER busca_caixa_preta_ai AFTER INSERT ON caixa_preta BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    VALUES (new.id * 8 + 3, 'caixa_preta', new.id, new.agente, new.em, new.tipo, new.texto);
END;
CREATE TRIGGER busca_caixa_preta_ad AFTER DELETE ON caixa_preta BEGIN
    DELETE FROM busca WHERE rowid = old.id * 8 + 3;
END;

CREATE TRIGGER busca_auditoria_ai AFTER INSERT ON audit_log BEGIN
    INSERT INTO busca (rowid, fonte, ref, agente, em, titulo, texto)
    VALUES (new.id * 8 + 4, 'auditoria', new.id, NULL, new.at, new.event, new.detail);
END;
CREATE TRIGGER busca_auditoria_ad AFTER DELETE ON audit_log BEGIN
    DELETE FROM busca WHERE rowid = old.id * 8 + 4;
END
