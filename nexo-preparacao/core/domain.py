"""
Core domain entities and business rules for Charles NEXO.
Version 1.0.0 - Preparation release.
"""
from __future__ import annotations

import uuid
import json
import hashlib
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import Any, Optional, List, Dict, Set, Tuple
from enum import Enum
import copy


class MissionState(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class AlternativeState(str, Enum):
    EXPLORING = "exploring"
    CHOSEN = "chosen"
    DISCARDED = "discarded"


class HypothesisClassification(str, Enum):
    HYPOTHESIS = "hypothesis"
    ESTIMATE = "estimate"
    OBSERVATION = "observation"


class HypothesisOrigin(str, Enum):
    USER = "user"
    MODEL = "model"
    TOOL = "tool"


class VerificationState(str, Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REFUTED = "refuted"


class TaskState(str, Enum):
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


class ExperimentState(str, Enum):
    NOT_EXECUTED = "not_executed"
    IN_PROGRESS = "in_progress"
    APPROVED = "approved"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"


class ResultOrigin(str, Enum):
    MANUAL = "manual"
    TOOL_VERIFIED = "tool_verified"
    MODEL_SUGGESTED = "model_suggested"


class EvidenceType(str, Enum):
    TEXT = "text"
    EXTERNAL_REF = "external_ref"
    ARTIFACT = "artifact"


class EventOrigin(str, Enum):
    USER = "user"
    SYSTEM = "system"
    MODEL = "model"
    IMPORT = "import"


class EntityType(str, Enum):
    MISSION = "mission"
    ALTERNATIVE = "alternative"
    HYPOTHESIS = "hypothesis"
    TASK = "task"
    EXPERIMENT = "experiment"
    EVIDENCE = "evidence"
    DECISION = "decision"


class ActionType(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    STATE_CHANGED = "state_changed"
    CHOSEN = "chosen"
    DISCARDED = "discarded"
    BRANCHED = "branched"
    DECISION_RECORDED = "decision_recorded"
    RETROSPECT_GENERATED = "retrospect_generated"
    EXPORTED = "exported"
    IMPORTED = "imported"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def compute_checksum(content: str) -> str:
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


class DomainError(Exception):
    def __init__(self, message: str, code: str = "DOMAIN_ERROR"):
        super().__init__(message)
        self.code = code


class ValidationError(DomainError):
    def __init__(self, message: str, field: str = ""):
        super().__init__(message, "VALIDATION_ERROR")
        self.field = field


class BusinessRuleError(DomainError):
    def __init__(self, message: str, rule: str = ""):
        super().__init__(message, "BUSINESS_RULE_VIOLATION")
        self.rule = rule


class NotFoundError(DomainError):
    def __init__(self, entity_type: str, entity_id: str):
        super().__init__(f"{entity_type} not found: {entity_id}", "NOT_FOUND")
        self.entity_type = entity_type
        self.entity_id = entity_id


class ConflictError(DomainError):
    def __init__(self, message: str):
        super().__init__(message, "CONFLICT")


@dataclass
class Event:
    id: str
    entity_type: str
    entity_id: str
    action_type: str
    timestamp: str
    origin: str
    summary: str
    revision_before: Optional[int]
    revision_after: Optional[int]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        entity_type: str,
        entity_id: str,
        action_type: str,
        origin: str,
        summary: str,
        revision_before: Optional[int] = None,
        revision_after: Optional[int] = None
    ) -> "Event":
        return cls(
            id=new_id(),
            entity_type=entity_type,
            entity_id=entity_id,
            action_type=action_type,
            timestamp=now_iso(),
            origin=origin,
            summary=summary,
            revision_before=revision_before,
            revision_after=revision_after
        )


@dataclass
class Mission:
    id: str
    title: str
    objective: str
    scope_included: List[str]
    scope_excluded: List[str]
    constraints: List[str]
    success_criteria: List[str]
    state: str
    chosen_alternative_id: Optional[str]
    next_action: Optional[str]
    created_at: str
    updated_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        title: str,
        objective: str,
        scope_included: Optional[List[str]] = None,
        scope_excluded: Optional[List[str]] = None,
        constraints: Optional[List[str]] = None,
        success_criteria: Optional[List[str]] = None
    ) -> "Mission":
        now = now_iso()
        return cls(
            id=new_id(),
            title=title.strip(),
            objective=objective.strip(),
            scope_included=scope_included or [],
            scope_excluded=scope_excluded or [],
            constraints=constraints or [],
            success_criteria=success_criteria or [],
            state=MissionState.ACTIVE.value,
            chosen_alternative_id=None,
            next_action=None,
            created_at=now,
            updated_at=now,
            revision=1
        )


@dataclass
class Alternative:
    id: str
    mission_id: str
    parent_alternative_id: Optional[str]
    title: str
    proposal: str
    assumptions: List[str]
    risks: List[str]
    expected_benefits: List[str]
    state: str
    discard_reason: Optional[str]
    created_at: str
    updated_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        mission_id: str,
        title: str,
        proposal: str,
        assumptions: Optional[List[str]] = None,
        risks: Optional[List[str]] = None,
        expected_benefits: Optional[List[str]] = None,
        parent_alternative_id: Optional[str] = None
    ) -> "Alternative":
        now = now_iso()
        return cls(
            id=new_id(),
            mission_id=mission_id,
            parent_alternative_id=parent_alternative_id,
            title=title.strip(),
            proposal=proposal.strip(),
            assumptions=assumptions or [],
            risks=risks or [],
            expected_benefits=expected_benefits or [],
            state=AlternativeState.EXPLORING.value,
            discard_reason=None,
            created_at=now,
            updated_at=now,
            revision=1
        )

    def branch(self, new_title: str, new_proposal: str) -> "Alternative":
        return Alternative.create(
            mission_id=self.mission_id,
            title=new_title,
            proposal=new_proposal,
            assumptions=copy.deepcopy(self.assumptions),
            risks=copy.deepcopy(self.risks),
            expected_benefits=copy.deepcopy(self.expected_benefits),
            parent_alternative_id=self.id
        )


@dataclass
class Hypothesis:
    id: str
    mission_id: str
    alternative_id: str
    text: str
    classification: str
    origin: str
    evidence_ids: List[str]
    validation_condition: str
    verification_state: str
    created_at: str
    updated_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        mission_id: str,
        alternative_id: str,
        text: str,
        classification: str,
        origin: str,
        validation_condition: str,
        evidence_ids: Optional[List[str]] = None
    ) -> "Hypothesis":
        now = now_iso()
        return cls(
            id=new_id(),
            mission_id=mission_id,
            alternative_id=alternative_id,
            text=text.strip(),
            classification=classification,
            origin=origin,
            evidence_ids=evidence_ids or [],
            validation_condition=validation_condition.strip(),
            verification_state=VerificationState.UNVERIFIED.value,
            created_at=now,
            updated_at=now,
            revision=1
        )


@dataclass
class Task:
    id: str
    mission_id: str
    alternative_id: str
    title: str
    description: str
    priority: int
    state: str
    dependencies: List[str]
    completion_criterion: str
    blocked_reason: Optional[str]
    created_at: str
    updated_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        mission_id: str,
        alternative_id: str,
        title: str,
        description: str,
        priority: int = TaskPriority.MEDIUM.value,
        completion_criterion: str = "",
        dependencies: Optional[List[str]] = None
    ) -> "Task":
        now = now_iso()
        return cls(
            id=new_id(),
            mission_id=mission_id,
            alternative_id=alternative_id,
            title=title.strip(),
            description=description.strip(),
            priority=priority,
            state=TaskState.PENDING.value,
            dependencies=dependencies or [],
            completion_criterion=completion_criterion.strip(),
            blocked_reason=None,
            created_at=now,
            updated_at=now,
            revision=1
        )


@dataclass
class Experiment:
    id: str
    alternative_id: str
    hypothesis_id: str
    question: str
    procedure: str
    preconditions: List[str]
    approval_criterion: str
    state: str
    result: Optional[str]
    evidence_ids: List[str]
    result_origin: str
    executed_by: Optional[str]
    executed_at: Optional[str]
    created_at: str
    updated_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        alternative_id: str,
        hypothesis_id: str,
        question: str,
        procedure: str,
        preconditions: Optional[List[str]] = None,
        approval_criterion: str = ""
    ) -> "Experiment":
        now = now_iso()
        return cls(
            id=new_id(),
            alternative_id=alternative_id,
            hypothesis_id=hypothesis_id,
            question=question.strip(),
            procedure=procedure.strip(),
            preconditions=preconditions or [],
            approval_criterion=approval_criterion.strip(),
            state=ExperimentState.NOT_EXECUTED.value,
            result=None,
            evidence_ids=[],
            result_origin=ResultOrigin.MANUAL.value,
            executed_by=None,
            executed_at=None,
            created_at=now,
            updated_at=now,
            revision=1
        )

    def record_result(
        self,
        result: str,
        evidence_ids: List[str],
        result_origin: str,
        executed_by: str
    ) -> None:
        if self.state == ExperimentState.APPROVED.value or self.state == ExperimentState.REJECTED.value:
            raise BusinessRuleError("Cannot record result for completed experiment")
        self.result = result.strip()
        self.evidence_ids = evidence_ids
        self.result_origin = result_origin
        self.executed_by = executed_by
        self.executed_at = now_iso()
        self.state = ExperimentState.IN_PROGRESS.value
        self.updated_at = now_iso()
        self.revision += 1

    def approve(self) -> None:
        if self.state != ExperimentState.IN_PROGRESS.value:
            raise BusinessRuleError("Can only approve experiment in progress")
        self.state = ExperimentState.APPROVED.value
        self.updated_at = now_iso()
        self.revision += 1

    def reject(self) -> None:
        if self.state != ExperimentState.IN_PROGRESS.value:
            raise BusinessRuleError("Can only reject experiment in progress")
        self.state = ExperimentState.REJECTED.value
        self.updated_at = now_iso()
        self.revision += 1

    def mark_inconclusive(self) -> None:
        if self.state != ExperimentState.IN_PROGRESS.value:
            raise BusinessRuleError("Can only mark inconclusive experiment in progress")
        self.state = ExperimentState.INCONCLUSIVE.value
        self.updated_at = now_iso()
        self.revision += 1


@dataclass
class Evidence:
    id: str
    type: str
    content: str
    origin: str
    recorded_at: str
    verification_method: Optional[str]
    experiment_id: Optional[str]
    checksum: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        type: str,
        content: str,
        origin: str,
        verification_method: Optional[str] = None,
        experiment_id: Optional[str] = None
    ) -> "Evidence":
        now = now_iso()
        checksum = compute_checksum(content)
        return cls(
            id=new_id(),
            type=type,
            content=content,
            origin=origin,
            recorded_at=now,
            verification_method=verification_method,
            experiment_id=experiment_id,
            checksum=checksum
        )


@dataclass
class Decision:
    id: str
    mission_id: str
    context: str
    alternatives_considered: List[str]
    chosen_alternative_id: str
    justification: str
    evidence_ids: List[str]
    revisit_conditions: List[str]
    decided_at: str
    revision: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        mission_id: str,
        context: str,
        alternatives_considered: List[str],
        chosen_alternative_id: str,
        justification: str,
        evidence_ids: Optional[List[str]] = None,
        revisit_conditions: Optional[List[str]] = None
    ) -> "Decision":
        now = now_iso()
        return cls(
            id=new_id(),
            mission_id=mission_id,
            context=context.strip(),
            alternatives_considered=alternatives_considered,
            chosen_alternative_id=chosen_alternative_id,
            justification=justification.strip(),
            evidence_ids=evidence_ids or [],
            revisit_conditions=revisit_conditions or [],
            decided_at=now,
            revision=1
        )


@dataclass
class RetrospectPoint:
    objective: str
    current_path: str
    last_decision: Optional[str]
    completed_tasks: List[str]
    pending_items: List[str]
    blocking_items: List[str]
    unverified_hypotheses: List[str]
    next_action: Optional[str]
    generated_at: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ArtifactReference:
    id: str
    name: str
    type: str
    reference: str
    state: str
    size: Optional[int]
    checksum: Optional[str]
    related_to: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExternalReference:
    id: str
    description: str
    url: str
    related_to: Optional[str]
    note: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CapsuleManifest:
    format_version: str
    exported_at: str
    counts: Dict[str, int]
    entities: Dict[str, List[Dict[str, Any]]]
    retrospect_point: Optional[Dict[str, Any]]
    artifact_references: List[Dict[str, Any]]
    external_references: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def canonical_json(self) -> str:
        data = self.to_dict()
        return json.dumps(data, sort_keys=True, separators=(',', ':'))

    def compute_checksum(self) -> str:
        return compute_checksum(self.canonical_json())