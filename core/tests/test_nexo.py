"""Testes das entidades de domínio do NEXO."""

from __future__ import annotations

from charles_core.domain.nexo import (
    Alternative,
    AlternativeState,
    ArtifactReference,
    CapsuleManifest,
    DecisionNexo,
    Evidence,
    EvidenceType,
    Experiment,
    ExperimentState,
    ExternalReference,
    Hypothesis,
    HypothesisClassification,
    HypothesisOrigin,
    ResultOrigin,
    RetrospectPoint,
    TaskNexo,
    TaskPriority,
    TaskState,
    VerificationState,
)


def test_alternative_criacao() -> None:
    alt = Alternative.criar(
        mission_id="missao-123",
        title="Refatorar streaming",
        proposal="Usar async/await nativo em vez de callbacks",
        assumptions=["asyncio disponível", "Python 3.11+"],
        risks=["Quebra compatibilidade com código antigo"],
        expected_benefits=["Melhor performance", "Código mais limpo"],
    )
    assert alt.alternativa_id
    assert alt.mission_id == "missao-123"
    assert alt.title == "Refatorar streaming"
    assert alt.state == AlternativeState.EXPLORING
    assert alt.assumptions == ["asyncio disponível", "Python 3.11+"]


def test_alternative_ramificar() -> None:
    alt = Alternative.criar(
        mission_id="missao-123",
        title="Original",
        proposal="Proposta original",
        assumptions=["a1"],
        risks=["r1"],
        expected_benefits=["b1"],
    )
    alt2 = alt.ramificar("Variação", "Nova proposta")
    assert alt2.title == "Variação"
    assert alt2.proposal == "Nova proposta"
    assert alt2.parent_alternativa_id == alt.alternativa_id
    assert alt2.assumptions == ["a1"]  # copiado
    assert alt2.risks == ["r1"]  # copiado
    assert alt2.state == AlternativeState.EXPLORING


def test_alternative_escolher_descartar() -> None:
    alt = Alternative.criar(
        mission_id="missao-123",
        title="Teste",
        proposal="Teste",
    )
    escolhida = alt.escolher()
    assert escolhida.state == AlternativeState.CHOSEN
    assert escolhida.revision == 2

    descartada = alt.descartar("Não viável")
    assert descartada.state == AlternativeState.DISCARDED
    assert descartada.discard_reason == "Não viável"


def test_hypothesis_criacao() -> None:
    hyp = Hypothesis.criar(
        mission_id="missao-123",
        alternative_id="alt-123",
        text="O streaming async melhora latência em 30%",
        classification=HypothesisClassification.HYPOTHESIS,
        origin=HypothesisOrigin.MODEL,
        validation_condition="Latência P99 < 150ms em carga",
        evidence_ids=["ev-1", "ev-2"],
    )
    assert hyp.hypothesis_id
    assert hyp.classification == "hypothesis"
    assert hyp.origin == "model"
    assert hyp.verification_state == VerificationState.UNVERIFIED


def test_hypothesis_verificar_refutar() -> None:
    hyp = Hypothesis.criar(
        mission_id="m1",
        alternative_id="a1",
        text="Teste",
        classification=HypothesisClassification.ESTIMATE,
        origin=HypothesisOrigin.USER,
        validation_condition="Condição",
    )
    verificada = hyp.verificar()
    assert verificada.verification_state == VerificationState.VERIFIED
    assert verificada.revision == 2

    refutada = hyp.refutar()
    assert refutada.verification_state == VerificationState.REFUTED


def test_hypothesis_adicionar_evidencia() -> None:
    hyp = Hypothesis.criar(
        mission_id="m1",
        alternative_id="a1",
        text="Teste",
        classification=HypothesisClassification.OBSERVATION,
        origin=HypothesisOrigin.TOOL,
        validation_condition="Condição",
    )
    hyp2 = hyp.adicionar_evidencia("ev-3")
    assert "ev-3" in hyp2.evidence_ids
    assert hyp2.revision == 2

    # Duplicata não adiciona
    hyp3 = hyp2.adicionar_evidencia("ev-3")
    assert len(hyp3.evidence_ids) == 1


def test_task_nexo_criacao() -> None:
    task = TaskNexo.criar(
        mission_id="m1",
        alternative_id="a1",
        title="Implementar fix",
        description="Adicionar await no loop de streaming",
        priority=TaskPriority.HIGH,
        completion_criterion="Testes passam e latência < 150ms",
        dependencies=["task-1", "task-2"],
    )
    assert task.id
    assert task.priority == 4  # HIGH = 4
    assert task.dependencies == ["task-1", "task-2"]
    assert task.state == TaskState.PENDING


def test_task_nexo_transicoes() -> None:
    task = TaskNexo.criar(
        mission_id="m1",
        alternative_id="a1",
        title="Teste",
        description="Teste",
    )
    em_progresso = task.iniciar()
    assert em_progresso.state == TaskState.IN_PROGRESS

    bloqueada = task.bloquear("Aguardando revisão")
    assert bloqueada.state == TaskState.BLOCKED
    assert bloqueada.blocked_reason == "Aguardando revisão"

    concluida = task.concluir()
    assert concluida.state == TaskState.COMPLETED
    assert concluida.blocked_reason is None


def test_task_validar_dependencias() -> None:
    task = TaskNexo.criar(
        mission_id="m1",
        alternative_id="a1",
        title="Teste",
        description="Teste",
        dependencies=["t1", "t2"],
    )
    assert task.validar_dependencias({"t1", "t2"}) is True
    assert task.validar_dependencias({"t1"}) is False


def test_experiment_criacao() -> None:
    exp = Experiment.criar(
        alternative_id="a1",
        hypothesis_id="h1",
        question="O streaming async reduz latência?",
        procedure="1. Medir latência atual\n2. Implementar async\n3. Medir novamente",
        preconditions=["Servidor rodando", "Carga simulada"],
        approval_criterion="Latência P99 < 150ms",
    )
    assert exp.experimento_id
    assert exp.state == ExperimentState.NOT_EXECUTED
    assert exp.result_origin == ResultOrigin.MANUAL


def test_experiment_registrar_resultado() -> None:
    exp = Experiment.criar(
        alternative_id="a1",
        hypothesis_id="h1",
        question="Teste",
        procedure="Teste",
    )
    exp2 = exp.registrar_resultado(
        result="Latência caiu de 200ms para 120ms",
        evidence_ids=["ev-1", "ev-2"],
        result_origin=ResultOrigin.TOOL_VERIFIED,
        executed_by="test-runner",
    )
    assert exp2.state == ExperimentState.IN_PROGRESS
    assert exp2.result == "Latência caiu de 200ms para 120ms"
    assert exp2.evidence_ids == ["ev-1", "ev-2"]
    assert exp2.result_origin == "tool_verified"


def test_experiment_aprovar_rejeitar_inconclusivo() -> None:
    exp = Experiment.criar(
        alternative_id="a1",
        hypothesis_id="h1",
        question="Teste",
        procedure="Teste",
    ).registrar_resultado(
        result="Resultado",
        evidence_ids=[],
        result_origin=ResultOrigin.MANUAL,
        executed_by="user",
    )
    aprovado = exp.aprovar()
    assert aprovado.state == ExperimentState.APPROVED

    rejeitado = exp.rejeitar()
    assert rejeitado.state == ExperimentState.REJECTED

    inconclusivo = exp.marcar_inconclusivo()
    assert inconclusivo.state == ExperimentState.INCONCLUSIVE


def test_experiment_erro_estado_invalido() -> None:
    exp = Experiment.criar(
        alternative_id="a1",
        hypothesis_id="h1",
        question="Teste",
        procedure="Teste",
    )
    # Tentar aprovar sem registrar resultado
    try:
        exp.aprovar()
        raise AssertionError("Deveria ter levantado ValueError")
    except ValueError as e:
        assert "Can only approve experiment in progress" in str(e)


def test_evidence_criacao_checksum() -> None:
    ev = Evidence.criar(
        type=EvidenceType.TEXT,
        content="Latência medida: 120ms",
        origin="benchmark-runner",
        verification_method="Automated benchmark",
        experimento_id="exp-123",
    )
    assert ev.evidencia_id
    assert ev.checksum.startswith("sha256:")
    assert ev.validar_checksum() is True

    # Tampering detection
    ev_tampered = Evidence(
        evidencia_id=ev.evidencia_id,
        type=ev.type,
        content="Latência medida: 200ms",  # alterado
        origin=ev.origin,
        recorded_at=ev.recorded_at,
        verification_method=ev.verification_method,
        experimento_id=ev.experimento_id,
        checksum=ev.checksum,  # checksum original
    )
    assert ev_tampered.validar_checksum() is False


def test_retrospect_point_gerar() -> None:
    rp = RetrospectPoint.gerar(
        mission_id="missao-123",
        objective="Corrigir streaming",
        current_path="Implementando fix no nemotron.py",
        last_decision="Escolhida alternativa 'async nativo'",
        completed_tasks=["Analisar código", "Identificar bug"],
        pending_items=["Implementar fix", "Testar"],
        blocking_items=["Aguardando revisão"],
        unverified_hypotheses=["Async melhora latência"],
        next_action="Implementar fix",
    )
    assert rp.mission_id == "missao-123"
    assert rp.completed_tasks == ["Analisar código", "Identificar bug"]
    assert rp.pending_items == ["Implementar fix", "Testar"]


def test_capsule_manifest_criacao_e_validacao() -> None:

    capsula = CapsuleManifest.criar(
        format_version="1.0.0",
        exported_at="2026-12-01T10:00:00",
        counts={"missions": 1, "alternatives": 1, "hypotheses": 1},
        entities={
            "missions": [{"id": "m1", "title": "Teste"}],
            "alternatives": [{"alternativa_id": "a1", "title": "Alt 1"}],
            "hypotheses": [{"hypothesis_id": "h1", "text": "Hipótese"}],
        },
        retrospect_point={"mission_id": "m1", "objective": "Teste"},
        artifact_references=[{"ref_id": "r1", "name": "doc.pdf"}],
        external_references=[{"ref_id": "e1", "url": "https://example.com"}],
    )
    assert capsula.capsula_id
    assert capsula.format_version == "1.0.0"
    assert capsula.validar_checksum() is True
    assert capsula.validar_contagens() is True

    # Checksum inválido se modificar
    capsula_modificada = CapsuleManifest(
        capsula_id=capsula.capsula_id,
        format_version=capsula.format_version,
        exported_at=capsula.exported_at,
        counts=capsula.counts,
        entities=capsula.entities,
        retrospect_point=capsula.retrospect_point,
        artifact_references=capsula.artifact_references,
        external_references=capsula.external_references,
        checksum="sha256:errado",
        criado_em=capsula.criado_em,
    )
    assert capsula_modificada.validar_checksum() is False


def test_capsule_validar_referencias_cruzadas() -> None:
    """Testa validação de referências cruzadas (órfãos, ciclos)."""

    # Cápsula válida
    capsula_ok = CapsuleManifest.criar(
        format_version="1.0.0",
        exported_at="2026-12-01T10:00:00",
        counts={"alternatives": 2, "hypotheses": 1},
        entities={
            "alternatives": [
                {"alternativa_id": "a1", "title": "A1"},
                {"alternativa_id": "a2", "title": "A2", "parent_alternativa_id": "a1"},
            ],
            "hypotheses": [
                {"hypothesis_id": "h1", "alternative_id": "a1", "text": "H1"},
            ],
        },
        retrospect_point=None,
        artifact_references=[],
        external_references=[],
    )
    assert capsula_ok.validar_referencias_cruzadas() is True

    # Órfão: hypothesis aponta para alternative inexistente
    capsula_orfao = CapsuleManifest(
        capsula_id="c1",
        format_version="1.0.0",
        exported_at="2026-12-01T10:00:00",
        counts={"alternatives": 1, "hypotheses": 1},
        entities={
            "alternatives": [{"alternativa_id": "a1", "title": "A1"}],
            "hypotheses": [{"hypothesis_id": "h1", "alternative_id": "a999", "text": "H1"}],
        },
        retrospect_point=None,
        artifact_references=[],
        external_references=[],
        checksum="sha256:test",
        criado_em="2026-12-01T10:00:00",
    )
    assert capsula_orfao.validar_referencias_cruzadas() is False

    # Ciclo: alternative parent aponta para ela mesma (indiretamente)
    capsula_ciclo = CapsuleManifest(
        capsula_id="c1",
        format_version="1.0.0",
        exported_at="2026-12-01T10:00:00",
        counts={"alternatives": 2},
        entities={
            "alternatives": [
                {"alternativa_id": "a1", "title": "A1", "parent_alternativa_id": "a2"},
                {"alternativa_id": "a2", "title": "A2", "parent_alternativa_id": "a1"},
            ],
        },
        retrospect_point=None,
        artifact_references=[],
        external_references=[],
        checksum="sha256:test",
        criado_em="2026-12-01T10:00:00",
    )
    assert capsula_ciclo.validar_referencias_cruzadas() is False


def test_decision_nexo_criacao() -> None:
    dec = DecisionNexo.criar(
        mission_id="m1",
        context="Escolhida abordagem async nativo",
        alternatives_considered=["a1", "a2", "a3"],
        chosen_alternative_id="a2",
        justification="Melhor performance e manutenibilidade",
        evidence_ids=["ev-1", "ev-2"],
        revisit_conditions=["Se latência não melhorar em 20%"],
    )
    assert dec.decisao_id
    assert dec.chosen_alternative_id == "a2"
    assert dec.chosen_alternative_id in dec.alternatives_considered


def test_decision_nexo_erro_chosen_nao_in_lista() -> None:
    try:
        DecisionNexo.criar(
            mission_id="m1",
            context="Teste",
            alternatives_considered=["a1", "a2"],
            chosen_alternative_id="a999",  # não está na lista
            justification="Teste",
        )
        raise AssertionError("Deveria ter levantado ValueError")
    except ValueError as e:
        assert "chosen_alternative_id must be in alternatives_considered" in str(e)


def test_artifact_reference_criacao() -> None:
    ref = ArtifactReference.criar(
        name="documento.pdf",
        type="pdf",
        reference="/docs/documento.pdf",
        state="active",
        size=102400,
        checksum="sha256:abc123",
        related_to="missao-123",
    )
    assert ref.ref_id
    assert ref.name == "documento.pdf"
    assert ref.size == 102400


def test_external_reference_criacao() -> None:
    ref = ExternalReference.criar(
        description="Documentação asyncio",
        url="https://docs.python.org/3/library/asyncio.html",
        related_to="missao-123",
        note="Referência oficial",
    )
    assert ref.ref_id
    assert ref.url == "https://docs.python.org/3/library/asyncio.html"
    assert ref.note == "Referência oficial"
