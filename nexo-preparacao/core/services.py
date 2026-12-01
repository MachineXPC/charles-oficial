"""
Application services implementing business logic for Charles NEXO.
Version 1.0.0 - Preparation release.
"""
from __future__ import annotations

import copy
import json
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from .domain import (
    Mission, Alternative, Hypothesis, Task, Experiment,
    Evidence, Decision, Event, RetrospectPoint,
    ArtifactReference, ExternalReference, CapsuleManifest,
    MissionState, AlternativeState, TaskState, ExperimentState,
    EntityType, ActionType, ResultOrigin, VerificationState,
    EventOrigin, HypothesisClassification, HypothesisOrigin, EvidenceType,
    DomainError, ValidationError, BusinessRuleError, NotFoundError, ConflictError,
    new_id, now_iso, compute_checksum
)
from .repository import (
    InMemoryUnitOfWork, SQLiteUnitOfWork, MissionRepository,
    AlternativeRepository, HypothesisRepository, TaskRepository,
    ExperimentRepository, EvidenceRepository, DecisionRepository, EventRepository
)


class NexusService:
    def __init__(self, uow: InMemoryUnitOfWork | SQLiteUnitOfWork):
        self.uow = uow

    def commit(self):
        """Commit the current unit of work."""
        if hasattr(self.uow, 'commit'):
            self.uow.commit()

    def rollback(self):
        """Rollback the current unit of work."""
        if hasattr(self.uow, 'rollback'):
            self.uow.rollback()

    def _record_event(
        self,
        entity_type: str,
        entity_id: str,
        action_type: str,
        origin: str,
        summary: str,
        revision_before: Optional[int] = None,
        revision_after: Optional[int] = None
    ) -> Event:
        event = Event.create(
            entity_type=entity_type,
            entity_id=entity_id,
            action_type=action_type,
            origin=origin,
            summary=summary,
            revision_before=revision_before,
            revision_after=revision_after
        )
        self.uow.events.save(event)
        return event

    # --- Mission operations ---

    def create_mission(
        self,
        title: str,
        objective: str,
        scope_included: Optional[List[str]] = None,
        scope_excluded: Optional[List[str]] = None,
        constraints: Optional[List[str]] = None,
        success_criteria: Optional[List[str]] = None
    ) -> Mission:
        if not title or not title.strip():
            raise ValidationError("Title is required", "title")
        if not objective or not objective.strip():
            raise ValidationError("Objective is required", "objective")

        mission = Mission.create(
            title=title.strip(),
            objective=objective.strip(),
            scope_included=scope_included,
            scope_excluded=scope_excluded,
            constraints=constraints,
            success_criteria=success_criteria
        )
        self.uow.missions.save(mission)
        self._record_event(
            EntityType.MISSION.value, mission.id, ActionType.CREATED.value,
            EventOrigin.USER.value, f"Mission created: {title}"
        )
        return mission

    def get_mission(self, mission_id: str) -> Mission:
        mission = self.uow.missions.get(mission_id)
        if not mission:
            raise NotFoundError("Mission", mission_id)
        return mission

    def update_mission(
        self,
        mission_id: str,
        title: Optional[str] = None,
        objective: Optional[str] = None,
        scope_included: Optional[List[str]] = None,
        scope_excluded: Optional[List[str]] = None,
        constraints: Optional[List[str]] = None,
        success_criteria: Optional[List[str]] = None,
        next_action: Optional[str] = None
    ) -> Mission:
        mission = self.get_mission(mission_id)
        old_revision = mission.revision

        if title is not None:
            if not title.strip():
                raise ValidationError("Title cannot be empty", "title")
            mission.title = title.strip()
        if objective is not None:
            if not objective.strip():
                raise ValidationError("Objective cannot be empty", "objective")
            mission.objective = objective.strip()
        if scope_included is not None:
            mission.scope_included = scope_included
        if scope_excluded is not None:
            mission.scope_excluded = scope_excluded
        if constraints is not None:
            mission.constraints = constraints
        if success_criteria is not None:
            mission.success_criteria = success_criteria
        if next_action is not None:
            mission.next_action = next_action.strip() if next_action else None

        mission.updated_at = now_iso()
        mission.revision += 1
        self.uow.missions.save(mission)
        self._record_event(
            EntityType.MISSION.value, mission.id, ActionType.UPDATED.value,
            EventOrigin.USER.value, "Mission updated",
            revision_before=old_revision, revision_after=mission.revision
        )
        return mission

    def set_mission_state(self, mission_id: str, state: str) -> Mission:
        mission = self.get_mission(mission_id)
        if state not in [s.value for s in MissionState]:
            raise ValidationError(f"Invalid state: {state}", "state")
        old_revision = mission.revision
        old_state = mission.state
        mission.state = state
        mission.updated_at = now_iso()
        mission.revision += 1
        self.uow.missions.save(mission)
        self._record_event(
            EntityType.MISSION.value, mission.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"State changed: {old_state} -> {state}",
            revision_before=old_revision, revision_after=mission.revision
        )
        return mission

    def archive_mission(self, mission_id: str) -> Mission:
        return self.set_mission_state(mission_id, MissionState.ARCHIVED.value)

    def list_missions(self, state: Optional[str] = None) -> List[Mission]:
        if state:
            return self.uow.missions.get_by_state(state)
        return self.uow.missions.list_all()

    # --- Alternative operations ---

    def create_alternative(
        self,
        mission_id: str,
        title: str,
        proposal: str,
        assumptions: Optional[List[str]] = None,
        risks: Optional[List[str]] = None,
        expected_benefits: Optional[List[str]] = None,
        parent_alternative_id: Optional[str] = None
    ) -> Alternative:
        self.get_mission(mission_id)  # Validate mission exists

        if parent_alternative_id:
            parent = self.uow.alternatives.get(parent_alternative_id)
            if not parent:
                raise NotFoundError("Alternative", parent_alternative_id)
            if parent.mission_id != mission_id:
                raise BusinessRuleError("Parent alternative must belong to same mission")

        if not title or not title.strip():
            raise ValidationError("Title is required", "title")
        if not proposal or not proposal.strip():
            raise ValidationError("Proposal is required", "proposal")

        alternative = Alternative.create(
            mission_id=mission_id,
            title=title.strip(),
            proposal=proposal.strip(),
            assumptions=assumptions,
            risks=risks,
            expected_benefits=expected_benefits,
            parent_alternative_id=parent_alternative_id
        )
        self.uow.alternatives.save(alternative)
        action = ActionType.BRANCHED.value if parent_alternative_id else ActionType.CREATED.value
        self._record_event(
            EntityType.ALTERNATIVE.value, alternative.id, action,
            EventOrigin.USER.value, f"Alternative {'branched' if parent_alternative_id else 'created'}: {title}"
        )
        return alternative

    def get_alternative(self, alternative_id: str) -> Alternative:
        alt = self.uow.alternatives.get(alternative_id)
        if not alt:
            raise NotFoundError("Alternative", alternative_id)
        return alt

    def list_alternatives(self, mission_id: str) -> List[Alternative]:
        self.get_mission(mission_id)
        return self.uow.alternatives.get_by_mission(mission_id)

    def get_chosen_alternative(self, mission_id: str) -> Optional[Alternative]:
        self.get_mission(mission_id)
        return self.uow.alternatives.get_chosen(mission_id)

    def choose_alternative(self, mission_id: str, alternative_id: str, justification: str) -> Decision:
        mission = self.get_mission(mission_id)
        alternative = self.get_alternative(alternative_id)

        if alternative.mission_id != mission_id:
            raise BusinessRuleError("Alternative does not belong to this mission")

        if not justification or not justification.strip():
            raise ValidationError("Justification is required", "justification")

        current_chosen = self.get_chosen_alternative(mission_id)
        alternatives = self.list_alternatives(mission_id)
        alternative_ids = [a.id for a in alternatives]

        if current_chosen and current_chosen.id == alternative_id:
            raise BusinessRuleError("Alternative is already chosen")

        old_revision = mission.revision

        if current_chosen:
            current_chosen.state = AlternativeState.EXPLORING.value
            current_chosen.updated_at = now_iso()
            current_chosen.revision += 1
            self.uow.alternatives.save(current_chosen)
            self._record_event(
                EntityType.ALTERNATIVE.value, current_chosen.id, ActionType.STATE_CHANGED.value,
                EventOrigin.USER.value, f"Unchosen: {current_chosen.title}",
                revision_before=current_chosen.revision - 1, revision_after=current_chosen.revision
            )

        alternative.state = AlternativeState.CHOSEN.value
        alternative.updated_at = now_iso()
        alternative.revision += 1
        self.uow.alternatives.save(alternative)
        self._record_event(
            EntityType.ALTERNATIVE.value, alternative.id, ActionType.CHOSEN.value,
            EventOrigin.USER.value, f"Chosen: {alternative.title}",
            revision_before=alternative.revision - 1, revision_after=alternative.revision
        )

        mission.chosen_alternative_id = alternative_id
        mission.updated_at = now_iso()
        mission.revision += 1
        self.uow.missions.save(mission)

        decision = Decision.create(
            mission_id=mission_id,
            context=f"Choosing alternative for mission: {mission.title}",
            alternatives_considered=alternative_ids,
            chosen_alternative_id=alternative_id,
            justification=justification.strip()
        )
        self.uow.decisions.save(decision)
        self._record_event(
            EntityType.DECISION.value, decision.id, ActionType.DECISION_RECORDED.value,
            EventOrigin.USER.value, f"Decision recorded for mission {mission.title}"
        )
        self._record_event(
            EntityType.MISSION.value, mission.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"Chosen alternative updated",
            revision_before=old_revision, revision_after=mission.revision
        )

        return decision

    def discard_alternative(self, alternative_id: str, reason: str) -> Alternative:
        alternative = self.get_alternative(alternative_id)
        if alternative.state == AlternativeState.CHOSEN.value:
            raise BusinessRuleError("Cannot discard chosen alternative. Choose another first.")
        if not reason or not reason.strip():
            raise ValidationError("Discard reason is required", "discard_reason")

        old_revision = alternative.revision
        alternative.state = AlternativeState.DISCARDED.value
        alternative.discard_reason = reason.strip()
        alternative.updated_at = now_iso()
        alternative.revision += 1
        self.uow.alternatives.save(alternative)
        self._record_event(
            EntityType.ALTERNATIVE.value, alternative.id, ActionType.DISCARDED.value,
            EventOrigin.USER.value, f"Discarded: {reason.strip()}",
            revision_before=old_revision, revision_after=alternative.revision
        )
        return alternative

    def branch_alternative(
        self,
        alternative_id: str,
        new_title: str,
        new_proposal: str
    ) -> Alternative:
        source = self.get_alternative(alternative_id)
        branched = source.branch(new_title, new_proposal)
        self.uow.alternatives.save(branched)
        self._record_event(
            EntityType.ALTERNATIVE.value, branched.id, ActionType.BRANCHED.value,
            EventOrigin.USER.value, f"Branched from {source.title}: {new_title}"
        )
        return branched

    # --- Hypothesis operations ---

    def create_hypothesis(
        self,
        mission_id: str,
        alternative_id: str,
        text: str,
        classification: str,
        origin: str,
        validation_condition: str,
        evidence_ids: Optional[List[str]] = None
    ) -> Hypothesis:
        self.get_mission(mission_id)
        self.get_alternative(alternative_id)

        if classification not in [c.value for c in HypothesisClassification]:
            raise ValidationError(f"Invalid classification: {classification}", "classification")
        if origin not in [o.value for o in HypothesisOrigin]:
            raise ValidationError(f"Invalid origin: {origin}", "origin")
        if not text or not text.strip():
            raise ValidationError("Hypothesis text is required", "text")
        if not validation_condition or not validation_condition.strip():
            raise ValidationError("Validation condition is required", "validation_condition")

        if evidence_ids:
            for eid in evidence_ids:
                if not self.uow.evidence.get(eid):
                    raise NotFoundError("Evidence", eid)

        hypothesis = Hypothesis.create(
            mission_id=mission_id,
            alternative_id=alternative_id,
            text=text.strip(),
            classification=classification,
            origin=origin,
            validation_condition=validation_condition.strip(),
            evidence_ids=evidence_ids
        )
        self.uow.hypotheses.save(hypothesis)
        self._record_event(
            EntityType.HYPOTHESIS.value, hypothesis.id, ActionType.CREATED.value,
            EventOrigin.USER.value, f"Hypothesis created: {text[:50]}..."
        )
        return hypothesis

    def get_hypothesis(self, hypothesis_id: str) -> Hypothesis:
        hyp = self.uow.hypotheses.get(hypothesis_id)
        if not hyp:
            raise NotFoundError("Hypothesis", hypothesis_id)
        return hyp

    def list_hypotheses(self, alternative_id: str) -> List[Hypothesis]:
        self.get_alternative(alternative_id)
        return self.uow.hypotheses.get_by_alternative(alternative_id)

    def update_hypothesis_verification(self, hypothesis_id: str, state: str) -> Hypothesis:
        hypothesis = self.get_hypothesis(hypothesis_id)
        if state not in [s.value for s in VerificationState]:
            raise ValidationError(f"Invalid verification state: {state}", "verification_state")

        old_revision = hypothesis.revision
        hypothesis.verification_state = state
        hypothesis.updated_at = now_iso()
        hypothesis.revision += 1
        self.uow.hypotheses.save(hypothesis)
        self._record_event(
            EntityType.HYPOTHESIS.value, hypothesis.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"Verification state: {state}",
            revision_before=old_revision, revision_after=hypothesis.revision
        )
        return hypothesis

    # --- Task operations ---

    def create_task(
        self,
        mission_id: str,
        alternative_id: str,
        title: str,
        description: str,
        priority: int = 3,
        completion_criterion: str = "",
        dependencies: Optional[List[str]] = None
    ) -> Task:
        self.get_mission(mission_id)
        self.get_alternative(alternative_id)

        if not title or not title.strip():
            raise ValidationError("Title is required", "title")
        if priority < 1 or priority > 5:
            raise ValidationError("Priority must be 1-5", "priority")

        if dependencies:
            for dep_id in dependencies:
                dep = self.uow.tasks.get(dep_id)
                if not dep:
                    raise NotFoundError("Task", dep_id)
                if dep.mission_id != mission_id:
                    raise BusinessRuleError("Dependencies must belong to same mission")
                if dep.alternative_id != alternative_id:
                    raise BusinessRuleError("Dependencies must belong to same alternative")

        if self._would_create_cycle(alternative_id, dependencies or []):
            raise BusinessRuleError("Dependencies would create a cycle")

        task = Task.create(
            mission_id=mission_id,
            alternative_id=alternative_id,
            title=title.strip(),
            description=description.strip(),
            priority=priority,
            completion_criterion=completion_criterion.strip(),
            dependencies=dependencies
        )
        self.uow.tasks.save(task)
        self._record_event(
            EntityType.TASK.value, task.id, ActionType.CREATED.value,
            EventOrigin.USER.value, f"Task created: {title}"
        )
        return task

    def _would_create_cycle(self, alternative_id: str, new_dependencies: List[str]) -> bool:
        visited: Set[str] = set()
        stack: List[str] = list(new_dependencies)

        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            task = self.uow.tasks.get(current)
            if task and task.alternative_id == alternative_id:
                for dep in task.dependencies:
                    if dep in new_dependencies or dep in visited:
                        return True
                    stack.append(dep)
        return False

    def get_task(self, task_id: str) -> Task:
        task = self.uow.tasks.get(task_id)
        if not task:
            raise NotFoundError("Task", task_id)
        return task

    def list_tasks(self, alternative_id: str) -> List[Task]:
        self.get_alternative(alternative_id)
        return self.uow.tasks.get_by_alternative(alternative_id)

    def update_task_state(self, task_id: str, state: str) -> Task:
        task = self.get_task(task_id)
        if state not in [s.value for s in TaskState]:
            raise ValidationError(f"Invalid state: {state}", "state")

        if state == TaskState.COMPLETED.value:
            incomplete_deps = [
                d for d in task.dependencies
                if self.uow.tasks.get(d) and self.uow.tasks.get(d).state != TaskState.COMPLETED.value
            ]
            if incomplete_deps:
                raise BusinessRuleError(
                    f"Cannot complete task with incomplete dependencies: {incomplete_deps}"
                )

        old_revision = task.revision
        old_state = task.state
        task.state = state
        task.updated_at = now_iso()
        task.revision += 1
        if state == TaskState.BLOCKED.value and not task.blocked_reason:
            task.blocked_reason = "Blocked without explicit reason"
        self.uow.tasks.save(task)
        self._record_event(
            EntityType.TASK.value, task.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"State changed: {old_state} -> {state}",
            revision_before=old_revision, revision_after=task.revision
        )
        return task

    def block_task(self, task_id: str, reason: str) -> Task:
        task = self.get_task(task_id)
        if not reason or not reason.strip():
            raise ValidationError("Blocked reason is required", "blocked_reason")

        old_revision = task.revision
        task.state = TaskState.BLOCKED.value
        task.blocked_reason = reason.strip()
        task.updated_at = now_iso()
        task.revision += 1
        self.uow.tasks.save(task)
        self._record_event(
            EntityType.TASK.value, task.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"Blocked: {reason.strip()}",
            revision_before=old_revision, revision_after=task.revision
        )
        return task

    # --- Experiment operations ---

    def create_experiment(
        self,
        alternative_id: str,
        hypothesis_id: str,
        question: str,
        procedure: str,
        preconditions: Optional[List[str]] = None,
        approval_criterion: str = ""
    ) -> Experiment:
        self.get_alternative(alternative_id)
        self.get_hypothesis(hypothesis_id)

        if not question or not question.strip():
            raise ValidationError("Question is required", "question")
        if not procedure or not procedure.strip():
            raise ValidationError("Procedure is required", "procedure")

        experiment = Experiment.create(
            alternative_id=alternative_id,
            hypothesis_id=hypothesis_id,
            question=question.strip(),
            procedure=procedure.strip(),
            preconditions=preconditions,
            approval_criterion=approval_criterion.strip()
        )
        self.uow.experiments.save(experiment)
        self._record_event(
            EntityType.EXPERIMENT.value, experiment.id, ActionType.CREATED.value,
            EventOrigin.USER.value, f"Experiment created: {question[:50]}..."
        )
        return experiment

    def get_experiment(self, experiment_id: str) -> Experiment:
        exp = self.uow.experiments.get(experiment_id)
        if not exp:
            raise NotFoundError("Experiment", experiment_id)
        return exp

    def list_experiments(self, alternative_id: str) -> List[Experiment]:
        self.get_alternative(alternative_id)
        return self.uow.experiments.get_by_alternative(alternative_id)

    def list_experiments_by_hypothesis(self, hypothesis_id: str) -> List[Experiment]:
        self.get_hypothesis(hypothesis_id)
        return self.uow.experiments.get_by_hypothesis(hypothesis_id)

    def record_experiment_result(
        self,
        experiment_id: str,
        result: str,
        evidence_ids: List[str],
        result_origin: str,
        executed_by: str
    ) -> Experiment:
        experiment = self.get_experiment(experiment_id)

        if result_origin not in [o.value for o in ResultOrigin]:
            raise ValidationError(f"Invalid result origin: {result_origin}", "result_origin")

        for eid in evidence_ids:
            if not self.uow.evidence.get(eid):
                raise NotFoundError("Evidence", eid)

        experiment.record_result(result, evidence_ids, result_origin, executed_by)
        self.uow.experiments.save(experiment)
        self._record_event(
            EntityType.EXPERIMENT.value, experiment.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, f"Result recorded (origin: {result_origin})"
        )
        return experiment

    def approve_experiment(self, experiment_id: str) -> Experiment:
        experiment = self.get_experiment(experiment_id)
        experiment.approve()
        self.uow.experiments.save(experiment)
        self._record_event(
            EntityType.EXPERIMENT.value, experiment.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, "Experiment approved"
        )
        return experiment

    def reject_experiment(self, experiment_id: str) -> Experiment:
        experiment = self.get_experiment(experiment_id)
        experiment.reject()
        self.uow.experiments.save(experiment)
        self._record_event(
            EntityType.EXPERIMENT.value, experiment.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, "Experiment rejected"
        )
        return experiment

    def mark_experiment_inconclusive(self, experiment_id: str) -> Experiment:
        experiment = self.get_experiment(experiment_id)
        experiment.mark_inconclusive()
        self.uow.experiments.save(experiment)
        self._record_event(
            EntityType.EXPERIMENT.value, experiment.id, ActionType.STATE_CHANGED.value,
            EventOrigin.USER.value, "Experiment marked inconclusive"
        )
        return experiment

    # --- Evidence operations ---

    def create_evidence(
        self,
        type: str,
        content: str,
        origin: str,
        verification_method: Optional[str] = None,
        experiment_id: Optional[str] = None
    ) -> Evidence:
        if type not in [t.value for t in EvidenceType]:
            raise ValidationError(f"Invalid evidence type: {type}", "type")
        if not content:
            raise ValidationError("Content is required", "content")
        if not origin:
            raise ValidationError("Origin is required", "origin")

        if experiment_id:
            self.get_experiment(experiment_id)

        evidence = Evidence.create(
            type=type,
            content=content,
            origin=origin,
            verification_method=verification_method,
            experiment_id=experiment_id
        )
        self.uow.evidence.save(evidence)
        self._record_event(
            EntityType.EVIDENCE.value, evidence.id, ActionType.CREATED.value,
            EventOrigin.USER.value, f"Evidence created ({type})"
        )
        return evidence

    def get_evidence(self, evidence_id: str) -> Evidence:
        ev = self.uow.evidence.get(evidence_id)
        if not ev:
            raise NotFoundError("Evidence", evidence_id)
        return ev

    def list_evidence(self, experiment_id: Optional[str] = None) -> List[Evidence]:
        if experiment_id:
            self.get_experiment(experiment_id)
            return self.uow.evidence.get_by_experiment(experiment_id)
        return self.uow.evidence.list_all()

    # --- Decision operations ---

    def get_decision(self, decision_id: str) -> Decision:
        dec = self.uow.decisions.get(decision_id)
        if not dec:
            raise NotFoundError("Decision", decision_id)
        return dec

    def list_decisions(self, mission_id: str) -> List[Decision]:
        self.get_mission(mission_id)
        return self.uow.decisions.get_by_mission(mission_id)

    def get_latest_decision(self, mission_id: str) -> Optional[Decision]:
        self.get_mission(mission_id)
        return self.uow.decisions.get_latest(mission_id)

    # --- Retrospect point ---

    def generate_retrospect_point(self, mission_id: str) -> RetrospectPoint:
        mission = self.get_mission(mission_id)
        alternatives = self.list_alternatives(mission_id)
        chosen = self.get_chosen_alternative(mission_id)
        decisions = self.list_decisions(mission_id)
        latest_decision = self.get_latest_decision(mission_id)

        completed_tasks = []
        pending_items = []
        blocking_items = []
        unverified_hypotheses = []

        for alt in alternatives:
            tasks = self.list_tasks(alt.id)
            for task in tasks:
                if task.state == TaskState.COMPLETED.value:
                    completed_tasks.append(f"[{alt.title}] {task.title}")
                elif task.state == TaskState.BLOCKED.value:
                    blocking_items.append(f"[{alt.title}] {task.title}: {task.blocked_reason}")
                else:
                    pending_items.append(f"[{alt.title}] {task.title}")

            hypotheses = self.list_hypotheses(alt.id)
            for hyp in hypotheses:
                if hyp.verification_state == VerificationState.UNVERIFIED.value:
                    unverified_hypotheses.append(f"[{alt.title}] {hyp.text[:80]}...")

        last_decision_text = None
        if latest_decision:
            chosen_alt = self.uow.alternatives.get(latest_decision.chosen_alternative_id)
            last_decision_text = f"Chose '{chosen_alt.title if chosen_alt else 'unknown'}': {latest_decision.justification[:200]}"

        return RetrospectPoint(
            objective=mission.objective,
            current_path=chosen.title if chosen else "No alternative chosen",
            last_decision=last_decision_text,
            completed_tasks=completed_tasks,
            pending_items=pending_items,
            blocking_items=blocking_items,
            unverified_hypotheses=unverified_hypotheses,
            next_action=mission.next_action,
            generated_at=now_iso()
        )

    # --- Capsule export/import ---

    def export_capsule(self, mission_ids: Optional[List[str]] = None) -> CapsuleManifest:
        if mission_ids is None:
            missions = self.uow.missions.list_all()
        else:
            missions = [self.get_mission(mid) for mid in mission_ids]

        all_alternatives = []
        all_hypotheses = []
        all_tasks = []
        all_experiments = []
        all_evidence = []
        all_decisions = []
        all_events = []

        mission_ids_set = {m.id for m in missions}

        for mission in missions:
            alternatives = self.list_alternatives(mission.id)
            all_alternatives.extend(alternatives)

            for alt in alternatives:
                hypotheses = self.list_hypotheses(alt.id)
                all_hypotheses.extend(hypotheses)

                tasks = self.list_tasks(alt.id)
                all_tasks.extend(tasks)

                experiments = self.list_experiments(alt.id)
                all_experiments.extend(experiments)

                for exp in experiments:
                    evidence = self.list_evidence(exp.id)
                    all_evidence.extend(evidence)

            decisions = self.list_decisions(mission.id)
            all_decisions.extend(decisions)

            for alt in alternatives:
                events = self.uow.events.get_events_by_entity(EntityType.ALTERNATIVE.value, alt.id)
                all_events.extend(events)
            for hyp in [h for h in all_hypotheses if h.mission_id == mission.id]:
                events = self.uow.events.get_events_by_entity(EntityType.HYPOTHESIS.value, hyp.id)
                all_events.extend(events)
            for task in [t for t in all_tasks if t.mission_id == mission.id]:
                events = self.uow.events.get_events_by_entity(EntityType.TASK.value, task.id)
                all_events.extend(events)
            for exp in [e for e in all_experiments if any(e.alternative_id == a.id for a in alternatives)]:
                events = self.uow.events.get_events_by_entity(EntityType.EXPERIMENT.value, exp.id)
                all_events.extend(events)
            for ev in [e for e in all_evidence if any(e.experiment_id == x.id for x in all_experiments)]:
                events = self.uow.events.get_events_by_entity(EntityType.EVIDENCE.value, ev.id)
                all_events.extend(events)
            for dec in decisions:
                events = self.uow.events.get_events_by_entity(EntityType.DECISION.value, dec.id)
                all_events.extend(events)

        mission_events = self.uow.events.get_events_by_entity(EntityType.MISSION.value, mission.id)
        all_events.extend(mission_events)

        retrospect = self.generate_retrospect_point(mission.id) if len(missions) == 1 else None

        manifest = CapsuleManifest(
            format_version="1.0.0",
            exported_at=now_iso(),
            counts={
                "missions": len(missions),
                "alternatives": len(all_alternatives),
                "hypotheses": len(all_hypotheses),
                "tasks": len(all_tasks),
                "experiments": len(all_experiments),
                "evidence": len(all_evidence),
                "decisions": len(all_decisions),
                "events": len(all_events)
            },
            entities={
                "missions": [m.to_dict() for m in missions],
                "alternatives": [a.to_dict() for a in all_alternatives],
                "hypotheses": [h.to_dict() for h in all_hypotheses],
                "tasks": [t.to_dict() for t in all_tasks],
                "experiments": [e.to_dict() for e in all_experiments],
                "evidence": [e.to_dict() for e in all_evidence],
                "decisions": [d.to_dict() for d in all_decisions],
                "events": [e.to_dict() for e in all_events]
            },
            retrospect_point=retrospect.to_dict() if retrospect else None,
            artifact_references=[],
            external_references=[]
        )

        self._record_event(
            EntityType.MISSION.value, "capsule", ActionType.EXPORTED.value,
            EventOrigin.SYSTEM.value, f"Capsule exported with {len(missions)} mission(s)"
        )

        return manifest

    def import_capsule(self, manifest: CapsuleManifest, allow_replace: bool = False) -> Dict[str, int]:
        if manifest.format_version != "1.0.0":
            raise ValidationError(f"Unsupported format version: {manifest.format_version}")

        expected_checksum = manifest.compute_checksum()
        actual_counts = manifest.counts

        entity_counts = {
            "missions": len(manifest.entities.get("missions", [])),
            "alternatives": len(manifest.entities.get("alternatives", [])),
            "hypotheses": len(manifest.entities.get("hypotheses", [])),
            "tasks": len(manifest.entities.get("tasks", [])),
            "experiments": len(manifest.entities.get("experiments", [])),
            "evidence": len(manifest.entities.get("evidence", [])),
            "decisions": len(manifest.entities.get("decisions", [])),
            "events": len(manifest.entities.get("events", []))
        }

        for key, expected in actual_counts.items():
            if entity_counts.get(key, 0) != expected:
                raise ValidationError(f"Count mismatch for {key}: expected {expected}, got {entity_counts.get(key, 0)}")

        existing_mission_ids = {m.id for m in self.uow.missions.list_all()}
        incoming_mission_ids = {m['id'] for m in manifest.entities.get("missions", [])}
        collisions = existing_mission_ids & incoming_mission_ids

        if collisions and not allow_replace:
            raise ConflictError(f"Mission ID collision(s): {collisions}. Use allow_replace=True to replace.")

        imported = {k: 0 for k in entity_counts}

        for mission_data in manifest.entities.get("missions", []):
            mission_id = mission_data['id']
            if mission_id in existing_mission_ids:
                if not allow_replace:
                    continue
                self.uow.missions.delete(mission_id)
            mission = Mission(**mission_data)
            self.uow.missions.save(mission)
            imported["missions"] += 1

        for alt_data in manifest.entities.get("alternatives", []):
            alt_id = alt_data['id']
            existing = self.uow.alternatives.get(alt_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.alternatives.delete(alt_id)
            alt = Alternative(**alt_data)
            self.uow.alternatives.save(alt)
            imported["alternatives"] += 1

        for hyp_data in manifest.entities.get("hypotheses", []):
            hyp_id = hyp_data['id']
            existing = self.uow.hypotheses.get(hyp_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.hypotheses.delete(hyp_id)
            hyp = Hypothesis(**hyp_data)
            self.uow.hypotheses.save(hyp)
            imported["hypotheses"] += 1

        for task_data in manifest.entities.get("tasks", []):
            task_id = task_data['id']
            existing = self.uow.tasks.get(task_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.tasks.delete(task_id)
            task = Task(**task_data)
            self.uow.tasks.save(task)
            imported["tasks"] += 1

        for exp_data in manifest.entities.get("experiments", []):
            exp_id = exp_data['id']
            existing = self.uow.experiments.get(exp_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.experiments.delete(exp_id)
            exp = Experiment(**exp_data)
            self.uow.experiments.save(exp)
            imported["experiments"] += 1

        for ev_data in manifest.entities.get("evidence", []):
            ev_id = ev_data['id']
            existing = self.uow.evidence.get(ev_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.evidence.delete(ev_id)
            ev = Evidence(**ev_data)
            self.uow.evidence.save(ev)
            imported["evidence"] += 1

        for dec_data in manifest.entities.get("decisions", []):
            dec_id = dec_data['id']
            existing = self.uow.decisions.get(dec_id)
            if existing and not allow_replace:
                continue
            if existing:
                self.uow.decisions.delete(dec_id)
            dec = Decision(**dec_data)
            self.uow.decisions.save(dec)
            imported["decisions"] += 1

        for ev_data in manifest.entities.get("events", []):
            ev_id = ev_data['id']
            existing = self.uow.events.get(ev_id)
            if existing and not allow_replace:
                continue
            ev = Event(**ev_data)
            self.uow.events.save(ev)
            imported["events"] += 1

        self._record_event(
            EntityType.MISSION.value, "capsule", ActionType.IMPORTED.value,
            EventOrigin.IMPORT.value, f"Capsule imported: {imported}"
        )

        return imported

    def validate_capsule(self, manifest: CapsuleManifest) -> Tuple[bool, List[str]]:
        errors = []

        if manifest.format_version != "1.0.0":
            errors.append(f"Unsupported format version: {manifest.format_version}")

        expected_checksum = manifest.compute_checksum()
        entity_counts = {
            "missions": len(manifest.entities.get("missions", [])),
            "alternatives": len(manifest.entities.get("alternatives", [])),
            "hypotheses": len(manifest.entities.get("hypotheses", [])),
            "tasks": len(manifest.entities.get("tasks", [])),
            "experiments": len(manifest.entities.get("experiments", [])),
            "evidence": len(manifest.entities.get("evidence", [])),
            "decisions": len(manifest.entities.get("decisions", [])),
            "events": len(manifest.entities.get("events", []))
        }

        for key, expected in manifest.counts.items():
            if entity_counts.get(key, 0) != expected:
                errors.append(f"Count mismatch for {key}: expected {expected}, got {entity_counts.get(key, 0)}")

        mission_ids = {m['id'] for m in manifest.entities.get("missions", [])}
        alt_by_mission: Dict[str, Set[str]] = {}
        for alt in manifest.entities.get("alternatives", []):
            mid = alt.get('mission_id')
            if mid not in mission_ids:
                errors.append(f"Alternative {alt['id']} references unknown mission {mid}")
            alt_by_mission.setdefault(mid, set()).add(alt['id'])

        for hyp in manifest.entities.get("hypotheses", []):
            if hyp.get('alternative_id') not in {a['id'] for a in manifest.entities.get("alternatives", [])}:
                errors.append(f"Hypothesis {hyp['id']} references unknown alternative")

        for task in manifest.entities.get("tasks", []):
            if task.get('alternative_id') not in {a['id'] for a in manifest.entities.get("alternatives", [])}:
                errors.append(f"Task {task['id']} references unknown alternative")
            for dep in task.get('dependencies', []):
                if dep not in {t['id'] for t in manifest.entities.get("tasks", [])}:
                    errors.append(f"Task {task['id']} depends on unknown task {dep}")

        for exp in manifest.entities.get("experiments", []):
            if exp.get('alternative_id') not in {a['id'] for a in manifest.entities.get("alternatives", [])}:
                errors.append(f"Experiment {exp['id']} references unknown alternative")
            if exp.get('hypothesis_id') not in {h['id'] for h in manifest.entities.get("hypotheses", [])}:
                errors.append(f"Experiment {exp['id']} references unknown hypothesis")

        for ev in manifest.entities.get("evidence", []):
            if ev.get('experiment_id') and ev['experiment_id'] not in {e['id'] for e in manifest.entities.get("experiments", [])}:
                errors.append(f"Evidence {ev['id']} references unknown experiment")

        for dec in manifest.entities.get("decisions", []):
            if dec.get('mission_id') not in mission_ids:
                errors.append(f"Decision {dec['id']} references unknown mission")
            for aid in dec.get('alternatives_considered', []):
                if aid not in {a['id'] for a in manifest.entities.get("alternatives", [])}:
                    errors.append(f"Decision {dec['id']} references unknown alternative {aid}")
            if dec.get('chosen_alternative_id') not in {a['id'] for a in manifest.entities.get("alternatives", [])}:
                errors.append(f"Decision {dec['id']} chosen alternative unknown")

        return len(errors) == 0, errors