"""Testes das entidades de domínio da Autorregeneração."""

from __future__ import annotations

from charles_core.domain.autorregeneracao import (
    Aplicacao,
    AplicacaoAcao,
    Aprovacao,
    AprovacaoStatus,
    CorrecaoCandidata,
    CorrecaoStatus,
    Diagnostico,
    DiagnosticoTipo,
    Incidente,
    IncidenteFonte,
    IncidenteSeveridade,
    IncidenteStatus,
    Prioridade,
    Recuperacao,
    RecuperacaoAcao,
    RecuperacaoCenario,
    Reproducao,
    ResultadoTestes,
    Revisao,
    Verificacao,
)


def test_incidente_criacao() -> None:
    inc = Incidente.criar(
        fonte=IncidenteFonte.AUDITORIA,
        sintomas=["event loop closed", "streaming failed"],
        severidade=IncidenteSeveridade.ALTA,
        contexto_sanitizado={"agente": "test-agent", "erro": "Event loop is closed"},
    )
    assert inc.incidente_id
    assert inc.fonte == "auditoria"
    assert inc.sintomas == ["event loop closed", "streaming failed"]
    assert inc.severidade == "alta"
    assert inc.status == IncidenteStatus.NOVO
    assert inc.contador_reproducao == 0


def test_incidente_mudar_status() -> None:
    inc = Incidente.criar(
        fonte=IncidenteFonte.METRICA,
        sintomas=["high latency"],
        severidade=IncidenteSeveridade.MEDIA,
        contexto_sanitizado={},
    )
    inc2 = inc.mudar_status(IncidenteStatus.CLASSIFICADO)
    assert inc2.status == "classificado"
    assert inc2.incidente_id == inc.incidente_id
    assert inc2.atualizado_em != inc.atualizado_em


def test_incidente_incrementar_contador() -> None:
    inc = Incidente.criar(
        fonte=IncidenteFonte.FERRAMENTA,
        sintomas=["timeout"],
        severidade=IncidenteSeveridade.BAIXA,
        contexto_sanitizado={},
    )
    inc2 = inc.incrementar_contador("contador_reproducao")
    assert inc2.contador_reproducao == 1
    inc3 = inc2.incrementar_contador("contador_correcao")
    assert inc3.contador_correcao == 1
    assert inc3.contador_reproducao == 1


def test_diagnostico_criacao() -> None:
    diag = Diagnostico.criar(
        incidente_id="test-incidente-id",
        tipo=DiagnosticoTipo.BUG,
        componente_afetado="domain/nemotron.py",
        hipotesa_raiz="Missing await in async loop",
        reproduzivel=True,
        prioridade=Prioridade.P1,
        tags=["async", "streaming"],
        classificador_id="classificador-llm",
        confianca=0.92,
        alternativas_consideradas=["fix await", "add timeout", "rewrite loop"],
    )
    assert diag.incidente_id == "test-incidente-id"
    assert diag.tipo == "bug"
    assert diag.reproduzivel is True
    assert diag.prioridade == "P1"
    assert diag.confianca == 0.92


def test_reproducao_criacao() -> None:
    rep = Reproducao.criar(
        incidente_id="test-incidente-id",
        sucesso=True,
        passos=["iniciar servidor", "conectar cliente", "enviar stream"],
        ambiente_isolado_id="container-abc123",
        logs=["server started", "client connected", "stream ok"],
        artefatos={"server.log": "hash1", "client.log": "hash2"},
        erro=None,
        tentativa=1,
    )
    assert rep.sucesso is True
    assert rep.tentativa == 1
    assert rep.ambiente_isolado_id == "container-abc123"


def test_correcao_candidata_criacao() -> None:
    corr = CorrecaoCandidata.criar(
        incidente_id="test-incidente-id",
        diff="--- a/domain/nemotron.py\n+++ b/domain/nemotron.py\n@@ -1,3 +1,4 @@\n+await asyncio.sleep(0)\n",
        arquivos_afetados=["domain/nemotron.py"],
        testes_regressao=["test_streaming_event_loop"],
        hipoteses_correcao="Adicionar await faltante no loop de streaming",
        hash_versao_testada="sha256:abc123def456",
        autor_id="corretor-llm",
        branch_manutencao="regen/incidente-123/1",
    )
    assert corr.incidente_id == "test-incidente-id"
    assert "await" in corr.diff
    assert corr.hash_versao_testada == "sha256:abc123def456"
    assert corr.status == CorrecaoStatus.PENDENTE


def test_correcao_status_transicao() -> None:
    corr = CorrecaoCandidata.criar(
        incidente_id="test",
        diff="diff",
        arquivos_afetados=[],
        testes_regressao=[],
        hipoteses_correcao="hipotese",
        hash_versao_testada="sha256:test",
        autor_id="autor",
        branch_manutencao="branch",
    )
    corr2 = corr.com_status(CorrecaoStatus.TESTANDO)
    assert corr2.status == "testando"
    assert corr2.atualizado_em != corr.atualizado_em


def test_resultado_testes_criacao() -> None:
    res = ResultadoTestes.criar(
        correcao_id=1,
        passou=True,
        relatorio={"unitarios": "passed", "integracao": "passed"},
        cobertura={"domain/nemotron.py": 0.95},
        metricas={"latencia_p99_ms": 120, "taxa_erro": 0.0005},
        hash_versao_testada="sha256:abc123def456",
        duracao_segundos=180,
    )
    assert res.passou is True
    assert res.cobertura["domain/nemotron.py"] == 0.95
    assert res.metricas["latencia_p99_ms"] == 120


def test_revisao_criacao() -> None:
    rev = Revisao.criar(
        correcao_id=1,
        aprovada=True,
        revisor_id="revisor-llm",
        comentarios=["Correção mínima", "Testes adequados"],
        riscos_identificados=["Pequena chance de race condition"],
        checklist={
            "seguranca": True,
            "contratos": True,
            "performance": True,
            "observabilidade": True,
            "independencia_autor": True,
        },
    )
    assert rev.aprovada is True
    assert rev.checklist["seguranca"] is True


def test_aprovacao_criacao_e_validacao() -> None:
    apro = Aprovacao.criar(
        correcao_id=1,
        hash_versao_aprovada="sha256:abc123def456",
        aprovador_id="daniel",
        escopo_aprovado=["domain/nemotron.py", "tests/test_nemotron.py"],
        expiracao="2026-12-02T00:00:00",
        assinatura="ed25519:signature",
        sessao_id="sessao-123",
    )
    assert apro.hash_versao_aprovada == "sha256:abc123def456"
    assert apro.status == AprovacaoStatus.VALIDA
    assert apro.expirada is False  # expiração futura


def test_aprovacao_invalidar_recusar() -> None:
    apro = Aprovacao.criar(
        correcao_id=1,
        hash_versao_aprovada="sha256:test",
        aprovador_id="daniel",
        escopo_aprovado=["file.py"],
        expiracao="2026-12-02T00:00:00",
    )
    invalida = apro.invalidar()
    assert invalida.status == AprovacaoStatus.INVALIDADA
    recusada = apro.recusar()
    assert recusada.status == AprovacaoStatus.RECUSADA


def test_aplicacao_criacao_e_conclusao() -> None:
    apl = Aplicacao.criar(
        correcao_id=1,
        aprovacao_id=1,
        versao_anterior_hash="sha256:old",
        versao_nova_hash="sha256:new",
        steps=["backup", "apply", "migrate", "verify", "commit"],
    )
    assert apl.sucesso is False
    assert apl.versao_anterior_hash == "sha256:old"

    apl2 = apl.concluir(
        sucesso=True,
        tempo_deploy_segundos=45,
        rollback_automatico=False,
        saude_pos_deploy={"latencia_p99_ms": 110, "taxa_erro": 0.0001},
    )
    assert apl2.sucesso is True
    assert apl2.tempo_deploy_segundos == 45
    assert apl2.concluido_em is not None


def test_verificacao_criacao() -> None:
    ver = Verificacao.criar(
        aplicacao_id=1,
        saudavel=True,
        metricas={"latencia_p99_ms": 115, "taxa_erro": 0.0002, "throughput": 1000},
        anomalias=[],
        janela_inicio="2026-12-01T10:00:00",
        janela_fim="2026-12-01T10:10:00",
        acao=AplicacaoAcao.CONCLUIDO,
    )
    assert ver.saudavel is True
    assert ver.acao == "concluido"


def test_recuperacao_criacao_e_escalacao() -> None:
    rec = Recuperacao.criar(
        incidente_id="test-incidente",
        cenario=RecuperacaoCenario.A,
        acao=RecuperacaoAcao.ROLLBACK_CODIGO,
        sucesso=True,
        evidencias=["symlink reverted", "service restarted"],
        tempo_decorrido_segundos=8,
        versao_restaurada_hash="sha256:old",
    )
    assert rec.cenario == "a"
    assert rec.acao == "rollback_codigo"
    assert rec.deve_escalar is False

    rec2 = rec.proxima_tentativa()
    assert rec2.contador == 2

    rec3 = rec2.proxima_tentativa()
    assert rec3.contador == 3
    assert rec3.deve_escalar is True


def test_recuperacao_cenario_f_escalacao_imediata() -> None:
    """Cenário f: versão anterior também falha -> escalação imediata."""
    rec = Recuperacao.criar(
        incidente_id="test",
        cenario=RecuperacaoCenario.F,
        acao=RecuperacaoAcao.ESCALACAO_HUMANA,
        sucesso=False,
        evidencias=["health-check falhou em ambas versões"],
        tempo_decorrido_segundos=30,
    )
    assert rec.cenario == "f"
    assert rec.acao == "escalacao_humana"
    assert rec.deve_escalar is True  # contador=1 mas cenário f escala
