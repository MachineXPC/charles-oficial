"""Entidades de domínio para Charles NEXO — Framework de Missões Estruturadas.

Estas entidades modelam missões com alternativas, hipóteses, tarefas, experimentos,
evidências, decisões, cápsulas de continuidade e pontos de retomada.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, StrEnum
from typing import Any
from uuid import uuid4


def now_iso() -> str:
    return datetime.now().isoformat()


def new_id() -> str:
    return str(uuid4())


class MissionState(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class AlternativeState(StrEnum):
    EXPLORING = "exploring"
    CHOSEN = "chosen"
    DISCARDED = "discarded"


class HypothesisClassification(StrEnum):
    HYPOTHESIS = "hypothesis"
    ESTIMATE = "estimate"
    OBSERVATION = "observation"


class HypothesisOrigin(StrEnum):
    USER = "user"
    MODEL = "model"
    TOOL = "tool"


class VerificationState(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REFUTED = "refuted"


class TaskState(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    COMPLETED = "completed"


class TaskPriority(int, Enum):
    LOW = 1
    MEDIUM_LOW = 2
    MEDIUM = 3
    HIGH = 4
    CRITICAL = 5


class ExperimentState(StrEnum):
    NOT_EXECUTED = "not_executed"
    IN_PROGRESS = "in_progress"
    APPROVED = "approved"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"


class ResultOrigin(StrEnum):
    MANUAL = "manual"
    TOOL_VERIFIED = "tool_verified"
    MODEL_SUGGESTED = "model_suggested"


class EvidenceType(StrEnum):
    TEXT = "text"
    EXTERNAL_REF = "external_ref"
    ARTIFACT = "artifact"


class CapsuleFormatVersion(StrEnum):
    V1_0_0 = "1.0.0"


@dataclass(frozen=True, slots=True)
class Alternative:
    """Uma alternativa de abordagem para uma missão."""

    alternativa_id: str
    mission_id: str
    parent_alternativa_id: str | None
    title: str
    proposal: str
    assumptions: list[str]
    risks: list[str]
    expected_benefits: list[str]
    state: str = AlternativeState.EXPLORING
    discard_reason: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    revision: int = 1

    @classmethod
    def criar(
        cls,
        mission_id: str,
        title: str,
        proposal: str,
        assumptions: list[str] | None = None,
        risks: list[str] | None = None,
        expected_benefits: list[str] | None = None,
        parent_alternativa_id: str | None = None,
    ) -> Alternative:
        return cls(
            alternativa_id=new_id(),
            mission_id=mission_id,
            parent_alternativa_id=parent_alternativa_id,
            title=title.strip(),
            proposal=proposal.strip(),
            assumptions=assumptions or [],
            risks=risks or [],
            expected_benefits=expected_benefits or [],
        )

    def ramificar(self, novo_title: str, nova_proposal: str) -> Alternative:
        """Cria uma ramificação desta alternativa (copia assumptions/risks/benefits)."""
        return Alternative.criar(
            mission_id=self.mission_id,
            title=novo_title,
            proposal=nova_proposal,
            assumptions=list(self.assumptions),
            risks=list(self.risks),
            expected_benefits=list(self.expected_benefits),
            parent_alternativa_id=self.alternativa_id,
        )

    def escolher(self) -> Alternative:
        return Alternative(
            alternativa_id=self.alternativa_id,
            mission_id=self.mission_id,
            parent_alternativa_id=self.parent_alternativa_id,
            title=self.title,
            proposal=self.proposal,
            assumptions=list(self.assumptions),
            risks=list(self.risks),
            expected_benefits=list(self.expected_benefits),
            state=AlternativeState.CHOSEN,
            discard_reason=self.discard_reason,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def descartar(self, motivo: str) -> Alternative:
        return Alternative(
            alternativa_id=self.alternativa_id,
            mission_id=self.mission_id,
            parent_alternativa_id=self.parent_alternativa_id,
            title=self.title,
            proposal=self.proposal,
            assumptions=list(self.assumptions),
            risks=list(self.risks),
            expected_benefits=list(self.expected_benefits),
            state=AlternativeState.DISCARDED,
            discard_reason=motivo,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """Uma hipótese, estimativa ou observação vinculada a uma alternativa."""

    hypothesis_id: str
    mission_id: str
    alternative_id: str
    text: str
    classification: str
    origin: str
    evidence_ids: list[str]
    validation_condition: str
    verification_state: str = VerificationState.UNVERIFIED
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    revision: int = 1

    @classmethod
    def criar(
        cls,
        mission_id: str,
        alternative_id: str,
        text: str,
        classification: HypothesisClassification,
        origin: HypothesisOrigin,
        validation_condition: str,
        evidence_ids: list[str] | None = None,
    ) -> Hypothesis:
        return cls(
            hypothesis_id=new_id(),
            mission_id=mission_id,
            alternative_id=alternative_id,
            text=text.strip(),
            classification=classification.value,
            origin=origin.value,
            evidence_ids=evidence_ids or [],
            validation_condition=validation_condition.strip(),
        )

    def verificar(self) -> Hypothesis:
        return Hypothesis(
            hypothesis_id=self.hypothesis_id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            text=self.text,
            classification=self.classification,
            origin=self.origin,
            evidence_ids=list(self.evidence_ids),
            validation_condition=self.validation_condition,
            verification_state=VerificationState.VERIFIED,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def refutar(self) -> Hypothesis:
        return Hypothesis(
            hypothesis_id=self.hypothesis_id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            text=self.text,
            classification=self.classification,
            origin=self.origin,
            evidence_ids=list(self.evidence_ids),
            validation_condition=self.validation_condition,
            verification_state=VerificationState.REFUTED,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def adicionar_evidencia(self, evidencia_id: str) -> Hypothesis:
        if evidencia_id not in self.evidence_ids:
            novos = [*list(self.evidence_ids), evidencia_id]
        else:
            novos = list(self.evidence_ids)
        return Hypothesis(
            hypothesis_id=self.hypothesis_id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            text=self.text,
            classification=self.classification,
            origin=self.origin,
            evidence_ids=novos,
            validation_condition=self.validation_condition,
            verification_state=self.verification_state,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )


@dataclass(frozen=True, slots=True)
class TaskNexo:
    """Uma tarefa vinculada a uma alternativa de missão."""

    id: str
    mission_id: str
    alternative_id: str
    title: str
    description: str
    priority: int
    state: str = TaskState.PENDING
    dependencies: list[str] = field(default_factory=list)
    completion_criterion: str = ""
    blocked_reason: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    revision: int = 1

    @classmethod
    def criar(
        cls,
        mission_id: str,
        alternative_id: str,
        title: str,
        description: str,
        priority: int = TaskPriority.MEDIUM,
        completion_criterion: str = "",
        dependencies: list[str] | None = None,
    ) -> TaskNexo:
        return cls(
            id=new_id(),
            mission_id=mission_id,
            alternative_id=alternative_id,
            title=title.strip(),
            description=description.strip(),
            priority=priority,
            completion_criterion=completion_criterion.strip(),
            dependencies=dependencies or [],
        )

    def iniciar(self) -> TaskNexo:
        return TaskNexo(
            id=self.id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            title=self.title,
            description=self.description,
            priority=self.priority,
            state=TaskState.IN_PROGRESS,
            dependencies=list(self.dependencies),
            completion_criterion=self.completion_criterion,
            blocked_reason=self.blocked_reason,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def bloquear(self, motivo: str) -> TaskNexo:
        return TaskNexo(
            id=self.id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            title=self.title,
            description=self.description,
            priority=self.priority,
            state=TaskState.BLOCKED,
            dependencies=list(self.dependencies),
            completion_criterion=self.completion_criterion,
            blocked_reason=motivo,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def concluir(self) -> TaskNexo:
        return TaskNexo(
            id=self.id,
            mission_id=self.mission_id,
            alternative_id=self.alternative_id,
            title=self.title,
            description=self.description,
            priority=self.priority,
            state=TaskState.COMPLETED,
            dependencies=list(self.dependencies),
            completion_criterion=self.completion_criterion,
            blocked_reason=None,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def validar_dependencias(self, tarefas_concluidas: set[str]) -> bool:
        """Verifica se todas as dependências estão concluídas."""
        return all(dep in tarefas_concluidas for dep in self.dependencies)


@dataclass(frozen=True, slots=True)
class Experiment:
    """Um experimento para validar/refutar uma hipótese."""

    experimento_id: str
    alternative_id: str
    hypothesis_id: str
    question: str
    procedure: str
    preconditions: list[str]
    approval_criterion: str
    state: str = ExperimentState.NOT_EXECUTED
    result: str | None = None
    evidence_ids: list[str] = field(default_factory=list)
    result_origin: str = ResultOrigin.MANUAL
    executed_by: str | None = None
    executed_at: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    revision: int = 1

    @classmethod
    def criar(
        cls,
        alternative_id: str,
        hypothesis_id: str,
        question: str,
        procedure: str,
        preconditions: list[str] | None = None,
        approval_criterion: str = "",
    ) -> Experiment:
        return cls(
            experimento_id=new_id(),
            alternative_id=alternative_id,
            hypothesis_id=hypothesis_id,
            question=question.strip(),
            procedure=procedure.strip(),
            preconditions=preconditions or [],
            approval_criterion=approval_criterion.strip(),
        )

    def registrar_resultado(
        self,
        result: str,
        evidence_ids: list[str],
        result_origin: ResultOrigin,
        executed_by: str,
    ) -> Experiment:
        if self.state in (ExperimentState.APPROVED, ExperimentState.REJECTED):
            raise ValueError("Cannot record result for completed experiment")
        return Experiment(
            experimento_id=self.experimento_id,
            alternative_id=self.alternative_id,
            hypothesis_id=self.hypothesis_id,
            question=self.question,
            procedure=self.procedure,
            preconditions=list(self.preconditions),
            approval_criterion=self.approval_criterion,
            state=ExperimentState.IN_PROGRESS,
            result=result.strip(),
            evidence_ids=evidence_ids,
            result_origin=result_origin.value,
            executed_by=executed_by,
            executed_at=now_iso(),
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def aprovar(self) -> Experiment:
        if self.state != ExperimentState.IN_PROGRESS:
            raise ValueError("Can only approve experiment in progress")
        return Experiment(
            experimento_id=self.experimento_id,
            alternative_id=self.alternative_id,
            hypothesis_id=self.hypothesis_id,
            question=self.question,
            procedure=self.procedure,
            preconditions=list(self.preconditions),
            approval_criterion=self.approval_criterion,
            state=ExperimentState.APPROVED,
            result=self.result,
            evidence_ids=list(self.evidence_ids),
            result_origin=self.result_origin,
            executed_by=self.executed_by,
            executed_at=self.executed_at,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def rejeitar(self) -> Experiment:
        if self.state != ExperimentState.IN_PROGRESS:
            raise ValueError("Can only reject experiment in progress")
        return Experiment(
            experimento_id=self.experimento_id,
            alternative_id=self.alternative_id,
            hypothesis_id=self.hypothesis_id,
            question=self.question,
            procedure=self.procedure,
            preconditions=list(self.preconditions),
            approval_criterion=self.approval_criterion,
            state=ExperimentState.REJECTED,
            result=self.result,
            evidence_ids=list(self.evidence_ids),
            result_origin=self.result_origin,
            executed_by=self.executed_by,
            executed_at=self.executed_at,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )

    def marcar_inconclusivo(self) -> Experiment:
        if self.state != ExperimentState.IN_PROGRESS:
            raise ValueError("Can only mark inconclusive experiment in progress")
        return Experiment(
            experimento_id=self.experimento_id,
            alternative_id=self.alternative_id,
            hypothesis_id=self.hypothesis_id,
            question=self.question,
            procedure=self.procedure,
            preconditions=list(self.preconditions),
            approval_criterion=self.approval_criterion,
            state=ExperimentState.INCONCLUSIVE,
            result=self.result,
            evidence_ids=list(self.evidence_ids),
            result_origin=self.result_origin,
            executed_by=self.executed_by,
            executed_at=self.executed_at,
            created_at=self.created_at,
            updated_at=now_iso(),
            revision=self.revision + 1,
        )


@dataclass(frozen=True, slots=True)
class Evidence:
    """Uma evidência (texto, referência externa ou artefato)."""

    evidencia_id: str
    type: str
    content: str
    origin: str
    recorded_at: str
    verification_method: str | None
    experimento_id: str | None
    checksum: str

    @classmethod
    def criar(
        cls,
        type: EvidenceType,
        content: str,
        origin: str,
        verification_method: str | None = None,
        experimento_id: str | None = None,
    ) -> Evidence:
        checksum = f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"
        return cls(
            evidencia_id=new_id(),
            type=type.value,
            content=content,
            origin=origin,
            recorded_at=now_iso(),
            verification_method=verification_method,
            experimento_id=experimento_id,
            checksum=checksum,
        )

    def validar_checksum(self) -> bool:
        esperado = f"sha256:{hashlib.sha256(self.content.encode('utf-8')).hexdigest()}"
        return self.checksum == esperado


@dataclass(frozen=True, slots=True)
class RetrospectPoint:
    """Ponto de retomada gerado deterministicamente sem IA."""

    mission_id: str
    objective: str
    current_path: str
    last_decision: str | None
    completed_tasks: list[str]
    pending_items: list[str]
    blocking_items: list[str]
    unverified_hypotheses: list[str]
    next_action: str | None
    generated_at: str = field(default_factory=now_iso)

    @classmethod
    def gerar(
        cls,
        mission_id: str,
        objective: str,
        current_path: str,
        last_decision: str | None,
        completed_tasks: list[str],
        pending_items: list[str],
        blocking_items: list[str],
        unverified_hypotheses: list[str],
        next_action: str | None,
    ) -> RetrospectPoint:
        return cls(
            mission_id=mission_id,
            objective=objective,
            current_path=current_path,
            last_decision=last_decision,
            completed_tasks=completed_tasks,
            pending_items=pending_items,
            blocking_items=blocking_items,
            unverified_hypotheses=unverified_hypotheses,
            next_action=next_action,
        )


@dataclass(frozen=True, slots=True)
class ArtifactReference:
    """Referência a um artefato (arquivo, documento, etc.)."""

    ref_id: str
    name: str
    type: str
    reference: str
    state: str
    size: int | None
    checksum: str | None
    related_to: str | None
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        name: str,
        type: str,
        reference: str,
        state: str,
        size: int | None = None,
        checksum: str | None = None,
        related_to: str | None = None,
    ) -> ArtifactReference:
        return cls(
            ref_id=new_id(),
            name=name,
            type=type,
            reference=reference,
            state=state,
            size=size,
            checksum=checksum,
            related_to=related_to,
        )


@dataclass(frozen=True, slots=True)
class ExternalReference:
    """Referência externa (URL, documento, etc.)."""

    ref_id: str
    description: str
    url: str
    related_to: str | None
    note: str
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        description: str,
        url: str,
        related_to: str | None = None,
        note: str = "",
    ) -> ExternalReference:
        return cls(
            ref_id=new_id(),
            description=description,
            url=url,
            related_to=related_to,
            note=note,
        )


@dataclass(frozen=True, slots=True)
class DecisionNexo:
    """Decisão registrada ao escolher uma alternativa."""

    decisao_id: str
    mission_id: str
    context: str
    alternatives_considered: list[str]
    chosen_alternative_id: str
    justification: str
    evidence_ids: list[str]
    revisit_conditions: list[str]
    decided_at: str
    revision: int = 1

    @classmethod
    def criar(
        cls,
        mission_id: str,
        context: str,
        alternatives_considered: list[str],
        chosen_alternative_id: str,
        justification: str,
        evidence_ids: list[str] | None = None,
        revisit_conditions: list[str] | None = None,
    ) -> DecisionNexo:
        if chosen_alternative_id not in alternatives_considered:
            raise ValueError("chosen_alternative_id must be in alternatives_considered")
        return cls(
            decisao_id=new_id(),
            mission_id=mission_id,
            context=context.strip(),
            alternatives_considered=alternatives_considered,
            chosen_alternative_id=chosen_alternative_id,
            justification=justification.strip(),
            evidence_ids=evidence_ids or [],
            revisit_conditions=revisit_conditions or [],
            decided_at=now_iso(),
        )


@dataclass(frozen=True, slots=True)
class CapsuleManifest:
    """Manifesto de uma cápsula de continuidade (export/import)."""

    capsula_id: str
    format_version: str
    exported_at: str
    counts: dict[str, int]
    entities: dict[str, list[dict[str, Any]]]
    retrospect_point: dict[str, Any] | None
    artifact_references: list[dict[str, Any]]
    external_references: list[dict[str, Any]]
    checksum: str
    criado_em: str = field(default_factory=now_iso)

    @classmethod
    def criar(
        cls,
        format_version: str,
        exported_at: str,
        counts: dict[str, int],
        entities: dict[str, list[dict[str, Any]]],
        retrospect_point: dict[str, Any] | None,
        artifact_references: list[dict[str, Any]],
        external_references: list[dict[str, Any]],
    ) -> CapsuleManifest:

        # JSON canônico para checksum
        data = {
            "format_version": format_version,
            "exported_at": exported_at,
            "counts": counts,
            "entities": entities,
            "retrospect_point": retrospect_point,
            "artifact_references": artifact_references,
            "external_references": external_references,
        }
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        checksum = f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"

        return cls(
            capsula_id=new_id(),
            format_version=format_version,
            exported_at=exported_at,
            counts=counts,
            entities=entities,
            retrospect_point=retrospect_point,
            artifact_references=artifact_references,
            external_references=external_references,
            checksum=checksum,
        )

    def validar_checksum(self) -> bool:

        data = {
            "format_version": self.format_version,
            "exported_at": self.exported_at,
            "counts": self.counts,
            "entities": self.entities,
            "retrospect_point": self.retrospect_point,
            "artifact_references": self.artifact_references,
            "external_references": self.external_references,
        }
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        esperado = f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"
        return self.checksum == esperado

    def validar_contagens(self) -> bool:
        """Verifica se as contagens conferem com as entidades."""
        return all(self.counts.get(tipo, 0) == len(lista) for tipo, lista in self.entities.items())

    def _normalizar_entidades(self) -> dict[str, list[dict[str, Any]]]:
        """Normaliza chaves de entidades para português."""
        tipo_map = {
            "missions": "missoes",
            "alternatives": "alternativas",
            "hypotheses": "hipoteses",
            "tasks": "tarefas",
            "experiments": "experimentos",
            "evidence": "evidencias",
            "decisions": "decisoes",
        }
        entities_norm: dict[str, list[dict[str, Any]]] = {}
        for k, v in self.entities.items():
            entities_norm[tipo_map.get(k, k)] = v
        return entities_norm

    def _coletar_ids(self, entities_norm: dict[str, list[dict[str, Any]]]) -> dict[str, set[str]]:
        """Coleta todos os IDs das entidades normalizadas."""
        ids_por_tipo: dict[str, set[str]] = {}
        for tipo, lista in entities_norm.items():
            ids_por_tipo[tipo] = {
                id_val
                for item in lista
                if item
                for id_val in (
                    item.get("id"),
                    item.get("alternativa_id"),
                    item.get("hypothesis_id"),
                    item.get("experimento_id"),
                    item.get("evidencia_id"),
                    item.get("decisao_id"),
                    item.get("mission_id"),
                )
                if id_val is not None
            }
        return ids_por_tipo

    def _verificar_orfas(
        self,
        entities_norm: dict[str, list[dict[str, Any]]],
        ids_por_tipo: dict[str, set[str]],
    ) -> bool:
        """Verifica referências órfãs. Retorna True se OK, False se houver órfão."""
        for tipo, lista in entities_norm.items():
            if tipo == "alternativas" and not self._verificar_orfas_alternativas(lista, ids_por_tipo):
                return False
            if tipo == "hipoteses" and not self._verificar_orfas_hipoteses(lista, ids_por_tipo):
                return False
            if tipo == "tarefas" and not self._verificar_orfas_tarefas(lista, ids_por_tipo):
                return False
            if tipo == "experimentos" and not self._verificar_orfas_experimentos(lista, ids_por_tipo):
                return False
            if tipo == "evidencias" and not self._verificar_orfas_evidencias(lista, ids_por_tipo):
                return False
            if tipo == "decisoes" and not self._verificar_orfas_decisoes(lista, ids_por_tipo):
                return False
        return True

    def _verificar_orfas_alternativas(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        for item in lista:
            if item.get("parent_alternativa_id") and item["parent_alternativa_id"] not in ids_por_tipo.get(
                "alternativas", set()
            ):
                return False
        return True

    def _verificar_orfas_hipoteses(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        return all(item.get("alternative_id") in ids_por_tipo.get("alternativas", set()) for item in lista)

    def _verificar_orfas_tarefas(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        for item in lista:
            if item.get("alternative_id") not in ids_por_tipo.get("alternativas", set()):
                return False
            for dep in item.get("dependencies", []):
                if dep not in ids_por_tipo.get("tarefas", set()):
                    return False
        return True

    def _verificar_orfas_experimentos(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        for item in lista:
            if item.get("alternative_id") not in ids_por_tipo.get("alternativas", set()):
                return False
            if item.get("hypothesis_id") not in ids_por_tipo.get("hipoteses", set()):
                return False
            for eid in item.get("evidence_ids", []):
                if eid not in ids_por_tipo.get("evidencias", set()):
                    return False
        return True

    def _verificar_orfas_evidencias(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        for item in lista:
            if item.get("experimento_id") and item["experimento_id"] not in ids_por_tipo.get("experimentos", set()):
                return False
        return True

    def _verificar_orfas_decisoes(self, lista: list[dict[str, Any]], ids_por_tipo: dict[str, set[str]]) -> bool:
        for item in lista:
            if item.get("chosen_alternative_id") not in ids_por_tipo.get("alternativas", set()):
                return False
            for aid in item.get("alternatives_considered", []):
                if aid not in ids_por_tipo.get("alternativas", set()):
                    return False
            for eid in item.get("evidence_ids", []):
                if eid not in ids_por_tipo.get("evidencias", set()):
                    return False
        return True

    def _detectar_ciclos_alternativas(self, entities_norm: dict[str, list[dict[str, Any]]]) -> bool:
        """Detecta ciclos em alternative.parent_alternativa_id (DFS). Retorna True se houver ciclo."""
        if "alternativas" not in entities_norm:
            return False
        alt_map = {
            item["alternativa_id"]: item.get("parent_alternativa_id")
            for item in entities_norm["alternativas"]
            if item.get("alternativa_id")
        }
        visited: set[str] = set()
        rec_stack: set[str] = set()

        def dfs(node: str) -> bool:
            if node not in alt_map:
                return False
            if node in rec_stack:
                return True  # ciclo detectado
            if node in visited:
                return False
            visited.add(node)
            rec_stack.add(node)
            parent = alt_map.get(node)
            if parent and dfs(parent):
                return True
            rec_stack.remove(node)
            return False

        return any(alt_id not in visited and dfs(alt_id) for alt_id in alt_map)

    def validar_referencias_cruzadas(self) -> bool:
        """Valida referências cruzadas básicas (sem órfãos, sem ciclos).
        Aceita chaves em inglês (JSON Schema) ou português (entidades Python).
        """
        # Mapeamento de chaves inglês -> português
        tipo_map = {
            "missions": "missoes",
            "alternatives": "alternativas",
            "hypotheses": "hipoteses",
            "tasks": "tarefas",
            "experiments": "experimentos",
            "evidence": "evidencias",
            "decisions": "decisoes",
        }

        # Normaliza chaves para português
        entities_norm: dict[str, list[dict[str, Any]]] = {}
        for k, v in self.entities.items():
            entities_norm[tipo_map.get(k, k)] = v

        # Coleta todos os IDs (usa chaves normalizadas)
        ids_por_tipo = self._coletar_ids(entities_norm)

        # Verifica referências órfãs
        if not self._verificar_orfas(entities_norm, ids_por_tipo):
            return False

        # Detecta ciclos em alternative.parent_alternativa_id (DFS)
        return not self._detectar_ciclos_alternativas(entities_norm)
