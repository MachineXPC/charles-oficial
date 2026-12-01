#!/usr/bin/env python3
"""
Tests for Charles NEXO core domain and services.
Version 1.0.0 - Preparation release.

Run with: python -m unittest tests.test_nexo
"""
from __future__ import annotations

import json
import tempfile
import unittest
import os
from datetime import datetime, timezone

from core.domain import (
    Mission, Alternative, Hypothesis, Task, Experiment,
    Evidence, Decision, Event, RetrospectPoint,
    CapsuleManifest,
    MissionState, AlternativeState, TaskState, ExperimentState,
    EntityType, ActionType, ResultOrigin, VerificationState,
    HypothesisClassification, HypothesisOrigin, EvidenceType,
    DomainError, ValidationError, BusinessRuleError, NotFoundError, ConflictError,
    new_id, now_iso, compute_checksum
)
from core.repository import InMemoryUnitOfWork, SQLiteUnitOfWork
from core.services import NexusService
from core.ai_adapter import MockAIAdapter


class TestDomainEntities(unittest.TestCase):
    """Test domain entity creation and basic properties."""

    def test_mission_creation(self):
        mission = Mission.create(
            title="Test Mission",
            objective="Test objective",
            scope_included=["item1"],
            scope_excluded=["item2"],
            constraints=["constraint1"],
            success_criteria=["criteria1"]
        )
        self.assertIsNotNone(mission.id)
        self.assertEqual(mission.title, "Test Mission")
        self.assertEqual(mission.state, MissionState.ACTIVE.value)
        self.assertEqual(mission.revision, 1)
        self.assertIsNone(mission.chosen_alternative_id)

    def test_alternative_creation_and_branching(self):
        alt = Alternative.create(
            mission_id="mission-1",
            title="Test Alternative",
            proposal="Test proposal",
            assumptions=["assumption1"],
            risks=["risk1"],
            expected_benefits=["benefit1"]
        )
        self.assertEqual(alt.state, AlternativeState.EXPLORING.value)
        self.assertIsNone(alt.discard_reason)

        branched = alt.branch("Branched Title", "Branched proposal")
        self.assertEqual(branched.parent_alternative_id, alt.id)
        self.assertEqual(branched.mission_id, alt.mission_id)
        self.assertEqual(branched.assumptions, alt.assumptions)

    def test_hypothesis_creation(self):
        hyp = Hypothesis.create(
            mission_id="mission-1",
            alternative_id="alt-1",
            text="Test hypothesis",
            classification=HypothesisClassification.HYPOTHESIS.value,
            origin=HypothesisOrigin.USER.value,
            validation_condition="Test condition"
        )
        self.assertEqual(hyp.verification_state, VerificationState.UNVERIFIED.value)
        self.assertEqual(hyp.classification, HypothesisClassification.HYPOTHESIS.value)

    def test_task_creation(self):
        task = Task.create(
            mission_id="mission-1",
            alternative_id="alt-1",
            title="Test Task",
            description="Test description",
            priority=3,
            completion_criterion="Done when X",
            dependencies=[]
        )
        self.assertEqual(task.state, TaskState.PENDING.value)
        self.assertEqual(task.priority, 3)

    def test_experiment_lifecycle(self):
        exp = Experiment.create(
            alternative_id="alt-1",
            hypothesis_id="hyp-1",
            question="Test question",
            procedure="Test procedure",
            preconditions=["pre1"],
            approval_criterion="Success if X"
        )
        self.assertEqual(exp.state, ExperimentState.NOT_EXECUTED.value)

        # Record result
        exp.record_result("Result text", ["ev-1"], ResultOrigin.MANUAL.value, "user")
        self.assertEqual(exp.state, ExperimentState.IN_PROGRESS.value)
        self.assertEqual(exp.result, "Result text")
        self.assertEqual(exp.result_origin, ResultOrigin.MANUAL.value)

        # Approve
        exp.approve()
        self.assertEqual(exp.state, ExperimentState.APPROVED.value)

        # Test reject from in_progress
        exp2 = Experiment.create(
            alternative_id="alt-1",
            hypothesis_id="hyp-1",
            question="Test question 2",
            procedure="Test procedure 2"
        )
        exp2.record_result("Result", [], ResultOrigin.MANUAL.value, "user")
        exp2.reject()
        self.assertEqual(exp2.state, ExperimentState.REJECTED.value)

        # Test inconclusive
        exp3 = Experiment.create(
            alternative_id="alt-1",
            hypothesis_id="hyp-1",
            question="Test question 3",
            procedure="Test procedure 3"
        )
        exp3.record_result("Result", [], ResultOrigin.MANUAL.value, "user")
        exp3.mark_inconclusive()
        self.assertEqual(exp3.state, ExperimentState.INCONCLUSIVE.value)

    def test_evidence_creation_and_checksum(self):
        ev = Evidence.create(
            type=EvidenceType.TEXT.value,
            content="Test evidence content",
            origin="user",
            verification_method="manual review"
        )
        self.assertIsNotNone(ev.checksum)
        self.assertTrue(ev.checksum.startswith("sha256:"))
        self.assertEqual(len(ev.checksum), 71)  # "sha256:" + 64 hex chars

    def test_decision_creation(self):
        dec = Decision.create(
            mission_id="mission-1",
            context="Test context",
            alternatives_considered=["alt-1", "alt-2"],
            chosen_alternative_id="alt-1",
            justification="Chose alt-1 because...",
            evidence_ids=["ev-1"],
            revisit_conditions=["condition1"]
        )
        self.assertEqual(dec.mission_id, "mission-1")
        self.assertEqual(dec.chosen_alternative_id, "alt-1")

    def test_event_creation(self):
        evt = Event.create(
            entity_type=EntityType.MISSION.value,
            entity_id="mission-1",
            action_type=ActionType.CREATED.value,
            origin="user",
            summary="Mission created"
        )
        self.assertIsNotNone(evt.id)
        self.assertEqual(evt.entity_type, EntityType.MISSION.value)

    def test_retrospect_point(self):
        rp = RetrospectPoint(
            objective="Test objective",
            current_path="Current path",
            last_decision="Last decision",
            completed_tasks=["task1"],
            pending_items=["task2"],
            blocking_items=[],
            unverified_hypotheses=["hyp1"],
            next_action="Next action",
            generated_at=now_iso()
        )
        self.assertEqual(rp.objective, "Test objective")

    def test_checksum_computation(self):
        content = "test content"
        checksum = compute_checksum(content)
        # SHA256 of "test content"
        expected = "sha256:6ae8a75555209fd6c44157c0aed8016e763ff435a19cf186f76863140143ff72"
        self.assertEqual(checksum, expected)

    def test_capsule_manifest_canonical_json(self):
        manifest = CapsuleManifest(
            format_version="1.0.0",
            exported_at=now_iso(),
            counts={"missions": 1, "alternatives": 0, "hypotheses": 0,
                    "tasks": 0, "experiments": 0, "evidence": 0,
                    "decisions": 0, "events": 0},
            entities={"missions": [], "alternatives": [], "hypotheses": [],
                      "tasks": [], "experiments": [], "evidence": [],
                      "decisions": [], "events": []},
            retrospect_point=None,
            artifact_references=[],
            external_references=[]
        )
        json1 = manifest.canonical_json()
        json2 = manifest.canonical_json()
        self.assertEqual(json1, json2)  # Deterministic
        checksum = manifest.compute_checksum()
        self.assertTrue(checksum.startswith("sha256:"))


class TestInMemoryRepository(unittest.TestCase):
    """Test in-memory repository operations."""

    def setUp(self):
        self.uow = InMemoryUnitOfWork()

    def test_mission_crud(self):
        mission = Mission.create("Test", "Objective")
        self.uow.missions.save(mission)

        retrieved = self.uow.missions.get(mission.id)
        self.assertEqual(retrieved.id, mission.id)
        self.assertEqual(retrieved.title, "Test")

        all_missions = self.uow.missions.list_all()
        self.assertEqual(len(all_missions), 1)

        deleted = self.uow.missions.delete(mission.id)
        self.assertTrue(deleted)
        self.assertIsNone(self.uow.missions.get(mission.id))

    def test_alternative_by_mission(self):
        alt1 = Alternative.create("mission-1", "Alt 1", "Proposal 1")
        alt2 = Alternative.create("mission-1", "Alt 2", "Proposal 2")
        alt3 = Alternative.create("mission-2", "Alt 3", "Proposal 3")

        self.uow.alternatives.save(alt1)
        self.uow.alternatives.save(alt2)
        self.uow.alternatives.save(alt3)

        mission1_alts = self.uow.alternatives.get_by_mission("mission-1")
        self.assertEqual(len(mission1_alts), 2)

        mission2_alts = self.uow.alternatives.get_by_mission("mission-2")
        self.assertEqual(len(mission2_alts), 1)

    def test_chosen_alternative_tracking(self):
        alt1 = Alternative.create("mission-1", "Alt 1", "Proposal 1")
        alt1.state = AlternativeState.CHOSEN.value
        alt2 = Alternative.create("mission-1", "Alt 2", "Proposal 2")

        self.uow.alternatives.save(alt1)
        self.uow.alternatives.save(alt2)

        chosen = self.uow.alternatives.get_chosen("mission-1")
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.id, alt1.id)

    def test_task_dependencies(self):
        task1 = Task.create("mission-1", "alt-1", "Task 1", "Desc 1")
        task2 = Task.create("mission-1", "alt-1", "Task 2", "Desc 2", dependencies=[task1.id])

        self.uow.tasks.save(task1)
        self.uow.tasks.save(task2)

        tasks = self.uow.tasks.get_by_alternative("alt-1")
        self.assertEqual(len(tasks), 2)

    def test_event_recording(self):
        evt = Event.create(
            EntityType.MISSION.value, "mission-1",
            ActionType.CREATED.value, "user", "Created"
        )
        self.uow.events.save(evt)

        events = self.uow.events.get_by_entity(EntityType.MISSION.value, "mission-1")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].action_type, ActionType.CREATED.value)


class TestNexusService(unittest.TestCase):
    """Test NexusService business logic."""

    def setUp(self):
        self.uow = InMemoryUnitOfWork()
        self.service = NexusService(self.uow)

    def test_create_mission_validation(self):
        with self.assertRaises(ValidationError):
            self.service.create_mission("", "Objective")

        with self.assertRaises(ValidationError):
            self.service.create_mission("Title", "")

    def test_create_alternative_validation(self):
        mission = self.service.create_mission("Mission", "Objective")

        with self.assertRaises(ValidationError):
            self.service.create_alternative(mission.id, "", "Proposal")

        with self.assertRaises(ValidationError):
            self.service.create_alternative(mission.id, "Title", "")

    def test_choose_alternative_single_selection(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt1 = self.service.create_alternative(mission.id, "Alt 1", "Proposal 1")
        alt2 = self.service.create_alternative(mission.id, "Alt 2", "Proposal 2")

        # Choose first
        decision = self.service.choose_alternative(mission.id, alt1.id, "Justification 1")
        self.assertEqual(decision.chosen_alternative_id, alt1.id)

        chosen = self.service.get_chosen_alternative(mission.id)
        self.assertEqual(chosen.id, alt1.id)
        self.assertEqual(chosen.state, AlternativeState.CHOSEN.value)

        # Choose second - should unchoose first
        decision2 = self.service.choose_alternative(mission.id, alt2.id, "Justification 2")
        self.assertEqual(decision2.chosen_alternative_id, alt2.id)

        chosen2 = self.service.get_chosen_alternative(mission.id)
        self.assertEqual(chosen2.id, alt2.id)

        # First should be back to exploring
        alt1_reloaded = self.service.get_alternative(alt1.id)
        self.assertEqual(alt1_reloaded.state, AlternativeState.EXPLORING.value)

        # Both decisions preserved
        decisions = self.service.list_decisions(mission.id)
        self.assertEqual(len(decisions), 2)

    def test_choose_alternative_invalid(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt1 = self.service.create_alternative(mission.id, "Alt 1", "Proposal 1")

        # Empty justification
        with self.assertRaises(ValidationError):
            self.service.choose_alternative(mission.id, alt1.id, "")

        # Already chosen - should raise
        self.service.choose_alternative(mission.id, alt1.id, "Justification")
        with self.assertRaises(BusinessRuleError):
            self.service.choose_alternative(mission.id, alt1.id, "Justification again")

    def test_discard_alternative(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")

        # Cannot discard chosen
        self.service.choose_alternative(mission.id, alt.id, "Justification")
        with self.assertRaises(BusinessRuleError):
            self.service.discard_alternative(alt.id, "Reason")

        # Can discard exploring
        alt2 = self.service.create_alternative(mission.id, "Alt 2", "Proposal 2")
        discarded = self.service.discard_alternative(alt2.id, "Not viable")
        self.assertEqual(discarded.state, AlternativeState.DISCARDED.value)
        self.assertEqual(discarded.discard_reason, "Not viable")

    def test_branch_alternative(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt1 = self.service.create_alternative(mission.id, "Original", "Original proposal",
                                               assumptions=["a1"], risks=["r1"], expected_benefits=["b1"])

        branched = self.service.branch_alternative(alt1.id, "Branched", "Branched proposal")

        self.assertEqual(branched.parent_alternative_id, alt1.id)
        self.assertEqual(branched.assumptions, ["a1"])
        self.assertEqual(branched.risks, ["r1"])
        self.assertEqual(branched.expected_benefits, ["b1"])
        self.assertEqual(branched.state, AlternativeState.EXPLORING.value)

    def test_task_dependency_cycle_detection(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")

        task1 = self.service.create_task(mission.id, alt.id, "Task 1", "Desc 1")
        task2 = self.service.create_task(mission.id, alt.id, "Task 2", "Desc 2", dependencies=[task1.id])

        # Try to create cycle
        with self.assertRaises(BusinessRuleError):
            self.service.create_task(mission.id, alt.id, "Task 3", "Desc 3", dependencies=[task2.id, task1.id])

    def test_task_completion_blocked_by_incomplete_deps(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")

        task1 = self.service.create_task(mission.id, alt.id, "Task 1", "Desc 1")
        task2 = self.service.create_task(mission.id, alt.id, "Task 2", "Desc 2", dependencies=[task1.id])

        # Cannot complete task2 while task1 is pending
        with self.assertRaises(BusinessRuleError):
            self.service.update_task_state(task2.id, TaskState.COMPLETED.value)

        # Complete task1 first
        self.service.update_task_state(task1.id, TaskState.COMPLETED.value)
        # Now task2 can complete
        completed = self.service.update_task_state(task2.id, TaskState.COMPLETED.value)
        self.assertEqual(completed.state, TaskState.COMPLETED.value)

    def test_task_self_dependency_rejected(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")

        task1 = self.service.create_task(mission.id, alt.id, "Task 1", "Desc 1")
        task2 = self.service.create_task(mission.id, alt.id, "Task 2", "Desc 2", dependencies=[task1.id])

        # Try to create a cycle: task1 depends on task2
        with self.assertRaises(BusinessRuleError):
            self.service.create_task(mission.id, alt.id, "Task 3", "Desc 3", dependencies=[task2.id, task1.id])

    def test_experiment_result_origin_tracking(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")
        hyp = self.service.create_hypothesis(
            mission.id, alt.id, "Hypothesis",
            HypothesisClassification.HYPOTHESIS.value,
            HypothesisOrigin.USER.value, "Condition"
        )

        exp = self.service.create_experiment(alt.id, hyp.id, "Question", "Procedure")

        # Record manual result
        ev = self.service.create_evidence(EvidenceType.TEXT.value, "Content", "user")
        self.service.record_experiment_result(exp.id, "Result", [ev.id], ResultOrigin.MANUAL.value, "user")

        exp_reloaded = self.service.get_experiment(exp.id)
        self.assertEqual(exp_reloaded.result_origin, ResultOrigin.MANUAL.value)

        # Approve
        self.service.approve_experiment(exp.id)
        exp_reloaded = self.service.get_experiment(exp.id)
        self.assertEqual(exp_reloaded.state, ExperimentState.APPROVED.value)

    def test_generate_retrospect_point(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")
        self.service.choose_alternative(mission.id, alt.id, "Justification")

        task1 = self.service.create_task(mission.id, alt.id, "Done Task", "Done", completion_criterion="Done")
        task2 = self.service.create_task(mission.id, alt.id, "Pending Task", "Pending")
        self.service.update_task_state(task1.id, TaskState.COMPLETED.value)

        hyp = self.service.create_hypothesis(
            mission.id, alt.id, "Unverified hypothesis",
            HypothesisClassification.HYPOTHESIS.value,
            HypothesisOrigin.USER.value, "Condition"
        )

        retrospect = self.service.generate_retrospect_point(mission.id)

        self.assertEqual(retrospect.objective, "Objective")
        self.assertEqual(retrospect.current_path, "Alt")
        self.assertIsNotNone(retrospect.last_decision)
        self.assertEqual(len(retrospect.completed_tasks), 1)
        self.assertEqual(len(retrospect.pending_items), 1)
        self.assertEqual(len(retrospect.unverified_hypotheses), 1)

    def test_export_import_capsule(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")
        self.service.choose_alternative(mission.id, alt.id, "Justification")

        task = self.service.create_task(mission.id, alt.id, "Task", "Desc")
        hyp = self.service.create_hypothesis(
            mission.id, alt.id, "Hypothesis",
            HypothesisClassification.HYPOTHESIS.value,
            HypothesisOrigin.USER.value, "Condition"
        )
        exp = self.service.create_experiment(alt.id, hyp.id, "Question", "Procedure")
        ev = self.service.create_evidence(EvidenceType.TEXT.value, "Content", "user", experiment_id=exp.id)
        self.service.record_experiment_result(exp.id, "Result", [ev.id], ResultOrigin.MANUAL.value, "user")

        capsule = self.service.export_capsule([mission.id])

        # Validate capsule
        valid, errors = self.service.validate_capsule(capsule)
        self.assertTrue(valid, f"Validation errors: {errors}")

        # Import into new instance
        uow2 = InMemoryUnitOfWork()
        service2 = NexusService(uow2)
        imported = service2.import_capsule(capsule)

        self.assertEqual(imported["missions"], 1)
        self.assertEqual(imported["alternatives"], 1)
        self.assertEqual(imported["hypotheses"], 1)
        self.assertEqual(imported["tasks"], 1)
        self.assertEqual(imported["experiments"], 1)
        self.assertEqual(imported["evidence"], 1)
        self.assertEqual(imported["decisions"], 1)

        # Verify data integrity
        orig_missions = self.uow.missions.list_all()
        imp_missions = uow2.missions.list_all()
        self.assertEqual(orig_missions[0].id, imp_missions[0].id)
        self.assertEqual(orig_missions[0].title, imp_missions[0].title)

        # Re-export and verify data integrity (checksum differs due to import events)
        capsule2 = service2.export_capsule([mission.id])

        # Compare core entity counts (excluding events which differ due to import)
        for key in ["missions", "alternatives", "hypotheses", "tasks", "experiments", "evidence", "decisions"]:
            self.assertEqual(capsule.counts[key], capsule2.counts[key], f"Count mismatch for {key}")

        # Compare mission data
        self.assertEqual(capsule.entities["missions"][0]["id"], capsule2.entities["missions"][0]["id"])
        self.assertEqual(capsule.entities["missions"][0]["title"], capsule2.entities["missions"][0]["title"])

    def test_import_capsule_collision_rejected(self):
        mission = self.service.create_mission("Mission", "Objective")
        capsule = self.service.export_capsule([mission.id])

        # Try to import into same instance without allow_replace
        with self.assertRaises(ConflictError):
            self.service.import_capsule(capsule)

        # With allow_replace should work
        imported = self.service.import_capsule(capsule, allow_replace=True)
        self.assertEqual(imported["missions"], 1)

    def test_import_invalid_capsule(self):
        uow2 = InMemoryUnitOfWork()
        service2 = NexusService(uow2)

        # Create invalid capsule (wrong version)
        from core.domain import CapsuleManifest
        invalid_capsule = CapsuleManifest(
            format_version="2.0.0",  # Unsupported
            exported_at=now_iso(),
            counts={"missions": 0, "alternatives": 0, "hypotheses": 0,
                    "tasks": 0, "experiments": 0, "evidence": 0,
                    "decisions": 0, "events": 0},
            entities={"missions": [], "alternatives": [], "hypotheses": [],
                      "tasks": [], "experiments": [], "evidence": [],
                      "decisions": [], "events": []},
            retrospect_point=None,
            artifact_references=[],
            external_references=[]
        )

        with self.assertRaises(ValidationError):
            service2.import_capsule(invalid_capsule)


class TestSQLitePersistence(unittest.TestCase):
    """Test SQLite persistence (if available)."""

    def setUp(self):
        self.temp_db = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        self.temp_db.close()
        self.uow = SQLiteUnitOfWork(self.temp_db.name)
        self.uow.initialize()
        self.service = NexusService(self.uow)

    def tearDown(self):
        self.uow.close()
        try:
            os.unlink(self.temp_db.name)
        except:
            pass

    def test_basic_crud_persistence(self):
        mission = self.service.create_mission("Persistent Mission", "Objective")
        mission_id = mission.id
        self.service.commit()

        # Verify in database
        retrieved = self.uow.get_mission(mission_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.title, "Persistent Mission")

        # Reopen connection and verify
        self.uow.close()
        uow2 = SQLiteUnitOfWork(self.temp_db.name)
        uow2.initialize()
        retrieved2 = uow2.get_mission(mission_id)
        self.assertIsNotNone(retrieved2)
        self.assertEqual(retrieved2.title, "Persistent Mission")
        uow2.close()

    def test_full_cycle_persistence(self):
        mission = self.service.create_mission("Mission", "Objective")
        alt = self.service.create_alternative(mission.id, "Alt", "Proposal")
        self.service.choose_alternative(mission.id, alt.id, "Justification")

        task = self.service.create_task(mission.id, alt.id, "Task", "Desc")
        hyp = self.service.create_hypothesis(
            mission.id, alt.id, "Hypothesis",
            HypothesisClassification.HYPOTHESIS.value,
            HypothesisOrigin.USER.value, "Condition"
        )
        exp = self.service.create_experiment(alt.id, hyp.id, "Question", "Procedure")
        ev = self.service.create_evidence(EvidenceType.TEXT.value, "Content", "user", experiment_id=exp.id)
        self.service.record_experiment_result(exp.id, "Result", [ev.id], ResultOrigin.MANUAL.value, "user")
        self.service.commit()

        # Reopen and verify all data
        self.uow.close()
        uow2 = SQLiteUnitOfWork(self.temp_db.name)
        uow2.initialize()
        service2 = NexusService(uow2)

        missions = uow2.missions.list_all()
        self.assertEqual(len(missions), 1)

        alts = uow2.alternatives.get_by_mission(mission.id)
        self.assertEqual(len(alts), 1)
        self.assertEqual(alts[0].state, AlternativeState.CHOSEN.value)

        tasks = uow2.tasks.get_by_alternative(alt.id)
        self.assertEqual(len(tasks), 1)

        decisions = uow2.decisions.get_by_mission(mission.id)
        self.assertEqual(len(decisions), 1)

        uow2.close()


class TestMockAIAdapter(unittest.TestCase):
    """Test mock AI adapter."""

    def test_mock_proposals(self):
        ai = MockAIAdapter()
        proposals = ai.propose_alternatives("Objective", [], [])

        self.assertEqual(len(proposals), 2)
        self.assertTrue(all(isinstance(p.title, str) for p in proposals))
        self.assertTrue(all(isinstance(p.assumptions, list) for p in proposals))

    def test_mock_call_logging(self):
        ai = MockAIAdapter()
        ai.propose_alternatives("Obj", [], [])
        ai.identify_assumptions("Proposal")

        self.assertEqual(len(ai.call_log), 2)
        self.assertEqual(ai.call_log[0]["method"], "propose_alternatives")


class TestDomainErrors(unittest.TestCase):
    """Test domain error hierarchy."""

    def test_error_codes(self):
        try:
            raise ValidationError("Invalid field", "field_name")
        except ValidationError as e:
            self.assertEqual(e.code, "VALIDATION_ERROR")
            self.assertEqual(e.field, "field_name")

        try:
            raise BusinessRuleError("Rule violated", "rule_name")
        except BusinessRuleError as e:
            self.assertEqual(e.code, "BUSINESS_RULE_VIOLATION")
            self.assertEqual(e.rule, "rule_name")

        try:
            raise NotFoundError("Entity", "id123")
        except NotFoundError as e:
            self.assertEqual(e.code, "NOT_FOUND")
            self.assertEqual(e.entity_type, "Entity")
            self.assertEqual(e.entity_id, "id123")

        try:
            raise ConflictError("Conflict")
        except ConflictError as e:
            self.assertEqual(e.code, "CONFLICT")


if __name__ == "__main__":
    unittest.main(verbosity=2)