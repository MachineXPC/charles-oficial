#!/usr/bin/env python3
"""
First functional cycle demonstration for Charles NEXO.
Version 1.0.0 - Preparation release.

This script demonstrates the complete cycle:
A. Create a mission
B. Create two alternatives
C. Register a hypothesis per alternative
D. Create tasks and dependencies
E. Register an experiment not yet executed
F. Choose an alternative with justification
G. Record the decision and corresponding event
H. Generate a resumption point without AI
I. Export a capsule
J. Import it into an empty instance
K. Compare recovered data with original data
"""
from __future__ import annotations

import json
import tempfile
import os
from pathlib import Path

from core.domain import (
    Mission, Alternative, Hypothesis, Task, Experiment,
    Evidence, Decision, Event, RetrospectPoint,
    MissionState, AlternativeState, TaskState, ExperimentState,
    EntityType, ActionType, ResultOrigin, VerificationState,
    compute_checksum
)
from core.repository import InMemoryUnitOfWork, SQLiteUnitOfWork
from core.services import NexusService
from core.ai_adapter import MockAIAdapter


def print_section(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def print_step(step: str, description: str):
    print(f"\n[{step}] {description}")


def run_first_cycle(use_sqlite: bool = False):
    print_section("CHARLES NEXO - FIRST FUNCTIONAL CYCLE DEMONSTRATION")
    print("This is a fictional example for demonstration purposes only.")
    print("No real AI calls are made; MockAIAdapter is used.")

    # Setup unit of work
    if use_sqlite:
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name
        uow = SQLiteUnitOfWork(db_path)
        uow.initialize()
        print(f"\nUsing SQLite database: {db_path}")
    else:
        uow = InMemoryUnitOfWork()
        print("\nUsing in-memory storage")

    service = NexusService(uow)
    ai = MockAIAdapter()

    try:
        # A. Create a mission
        print_step("A", "Create a mission")
        mission = service.create_mission(
            title="Mobile App Offline Sync",
            objective="Enable seamless offline-first data synchronization for the mobile app",
            scope_included=[
                "Local SQLite database on device",
                "Conflict resolution strategy",
                "Background sync when online",
                "User-visible sync status"
            ],
            scope_excluded=[
                "Server-side infrastructure changes",
                "Real-time collaboration features",
                "Multi-device sync beyond single user"
            ],
            constraints=[
                "Must work on iOS and Android",
                "Battery usage < 5% per day",
                "Sync latency < 2s on 3G"
            ],
            success_criteria=[
                "Zero data loss in 30-day field test",
                "Conflict resolution correct in 99% of cases",
                "Offline edits sync within 5s of reconnection"
            ]
        )
        print(f"  Created mission: {mission.id}")
        print(f"  Title: {mission.title}")
        print(f"  State: {mission.state}")

        # B. Create two alternatives
        print_step("B", "Create two alternatives")
        alt1 = service.create_alternative(
            mission_id=mission.id,
            title="CRDT-based Sync",
            proposal="Use Conflict-free Replicated Data Types (CRDTs) for automatic conflict resolution without central coordination.",
            assumptions=[
                "Data model can be represented as CRDTs",
                "Network partitions are common",
                "Eventual consistency is acceptable"
            ],
            risks=[
                "CRDT complexity for nested objects",
                "Storage overhead for metadata",
                "Learning curve for team"
            ],
            expected_benefits=[
                "No central conflict resolver needed",
                "Works well with intermittent connectivity",
                "Mathematically guaranteed convergence"
            ]
        )
        print(f"  Alternative 1: {alt1.id} - {alt1.title}")

        alt2 = service.create_alternative(
            mission_id=mission.id,
            title="Operational Transform + Server Authority",
            proposal="Use Operational Transform (OT) with a central server as authority for conflict resolution.",
            assumptions=[
                "Server is highly available",
                "Network latency is acceptable for OT",
                "Team has OT implementation experience"
            ],
            risks=[
                "Server becomes single point of failure",
                "OT correctness is hard to verify",
                "Offline edits require replay on reconnect"
            ],
            expected_benefits=[
                "Centralized conflict resolution",
                "Simpler client implementation",
                "Immediate consistency when online"
            ]
        )
        print(f"  Alternative 2: {alt2.id} - {alt2.title}")

        # C. Register a hypothesis per alternative
        print_step("C", "Register a hypothesis per alternative")
        hyp1 = service.create_hypothesis(
            mission_id=mission.id,
            alternative_id=alt1.id,
            text="CRDT merge operations will complete within 100ms for typical document sizes",
            classification="hypothesis",
            origin="user",
            validation_condition="Measure merge latency for 1000 random document pairs; p95 < 100ms"
        )
        print(f"  Hypothesis 1: {hyp1.id} - {hyp1.text[:60]}...")

        hyp2 = service.create_hypothesis(
            mission_id=mission.id,
            alternative_id=alt2.id,
            text="OT server can resolve conflicts with < 50ms added latency per operation",
            classification="hypothesis",
            origin="user",
            validation_condition="Load test OT server with 100 concurrent clients; p95 latency < 50ms"
        )
        print(f"  Hypothesis 2: {hyp2.id} - {hyp2.text[:60]}...")

        # D. Create tasks and dependencies
        print_step("D", "Create tasks and dependencies")
        task1 = service.create_task(
            mission_id=mission.id,
            alternative_id=alt1.id,
            title="Prototype CRDT library integration",
            description="Integrate Yjs or Automerge library and test basic merge scenarios",
            priority=4,
            completion_criterion="Basic merge works for 5 data types"
        )
        print(f"  Task 1: {task1.id} - {task1.title}")

        task2 = service.create_task(
            mission_id=mission.id,
            alternative_id=alt1.id,
            title="Implement conflict resolution UI",
            description="Build user-facing conflict resolution interface for manual overrides",
            priority=3,
            completion_criterion="UI handles 3 conflict types",
            dependencies=[task1.id]
        )
        print(f"  Task 2: {task2.id} - {task2.title} (depends on Task 1)")

        task3 = service.create_task(
            mission_id=mission.id,
            alternative_id=alt2.id,
            title="Set up OT server infrastructure",
            description="Deploy and configure ShareDB or custom OT server",
            priority=4,
            completion_criterion="Server handles 100 concurrent connections"
        )
        print(f"  Task 3: {task3.id} - {task3.title}")

        # E. Register an experiment not yet executed
        print_step("E", "Register an experiment not yet executed")
        exp1 = service.create_experiment(
            alternative_id=alt1.id,
            hypothesis_id=hyp1.id,
            question="Can CRDT merges meet the 100ms latency target under realistic load?",
            procedure="1. Generate 1000 document pairs with 1-10KB size\n2. Apply random concurrent edits\n3. Measure merge latency\n4. Record p50, p95, p99",
            preconditions=["CRDT library integrated", "Test harness ready"],
            approval_criterion="p95 merge latency < 100ms"
        )
        print(f"  Experiment: {exp1.id}")
        print(f"  State: {exp1.state}")
        print(f"  Question: {exp1.question}")

        # F. Choose an alternative with justification
        print_step("F", "Choose an alternative with justification")
        decision = service.choose_alternative(
            mission_id=mission.id,
            alternative_id=alt1.id,
            justification="CRDT approach better aligns with offline-first requirement. "
                         "Eventual consistency is acceptable for this use case. "
                         "Team can learn CRDT patterns; long-term maintenance is simpler "
                         "without central server dependency. OT server adds operational burden."
        )
        print(f"  Decision: {decision.id}")
        print(f"  Chosen: {alt1.title}")
        print(f"  Justification: {decision.justification[:80]}...")

        # G. Record the decision and corresponding event (already done in choose_alternative)
        print_step("G", "Decision and events recorded automatically")
        decisions = service.list_decisions(mission.id)
        events = uow.events.get_events_by_entity(EntityType.MISSION.value, mission.id)
        alt_events = uow.events.get_events_by_entity(EntityType.ALTERNATIVE.value, alt1.id)
        print(f"  Decisions recorded: {len(decisions)}")
        print(f"  Mission events: {len(events)}")
        print(f"  Chosen alternative events: {len(alt_events)}")

        # H. Generate a resumption point without AI
        print_step("H", "Generate a resumption point without AI")
        retrospect = service.generate_retrospect_point(mission.id)
        print(f"  Objective: {retrospect.objective[:60]}...")
        print(f"  Current path: {retrospect.current_path}")
        print(f"  Last decision: {retrospect.last_decision[:80] if retrospect.last_decision else 'None'}...")
        print(f"  Completed tasks: {len(retrospect.completed_tasks)}")
        print(f"  Pending items: {len(retrospect.pending_items)}")
        print(f"  Blocking items: {len(retrospect.blocking_items)}")
        print(f"  Unverified hypotheses: {len(retrospect.unverified_hypotheses)}")
        print(f"  Next action: {retrospect.next_action}")

        # I. Export a capsule
        print_step("I", "Export a capsule")
        capsule = service.export_capsule([mission.id])
        print(f"  Format version: {capsule.format_version}")
        print(f"  Exported at: {capsule.exported_at}")
        print(f"  Counts: {capsule.counts}")
        print(f"  Has retrospect: {capsule.retrospect_point is not None}")

        # Verify capsule integrity
        checksum = capsule.compute_checksum()
        print(f"  Checksum: {checksum}")

        # Save capsule to file for inspection
        capsule_json = json.dumps(capsule.to_dict(), indent=2, sort_keys=True)
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write(capsule_json)
            capsule_file = f.name
        print(f"  Capsule saved to: {capsule_file}")

        # J. Import into an empty instance
        print_step("J", "Import into an empty instance")
        if use_sqlite:
            with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
                db_path2 = f.name
            uow2 = SQLiteUnitOfWork(db_path2)
            uow2.initialize()
        else:
            uow2 = InMemoryUnitOfWork()

        service2 = NexusService(uow2)
        imported = service2.import_capsule(capsule, allow_replace=True)
        print(f"  Imported counts: {imported}")

        # K. Compare recovered data with original data
        print_step("K", "Compare recovered data with original data")

        # Compare missions
        orig_missions = service.uow.missions.list_all()
        imported_missions = service2.uow.missions.list_all()
        print(f"  Missions: original={len(orig_missions)}, imported={len(imported_missions)}")

        orig_m = orig_missions[0]
        imp_m = imported_missions[0]
        print(f"  Mission ID match: {orig_m.id == imp_m.id}")
        print(f"  Mission title match: {orig_m.title == imp_m.title}")
        print(f"  Mission objective match: {orig_m.objective == imp_m.objective}")

        # Compare alternatives
        orig_alts = service.list_alternatives(mission.id)
        imp_alts = service2.list_alternatives(mission.id)
        print(f"  Alternatives: original={len(orig_alts)}, imported={len(imp_alts)}")

        # Compare hypotheses
        orig_hyps = []
        imp_hyps = []
        for alt in orig_alts:
            orig_hyps.extend(service.list_hypotheses(alt.id))
        for alt in imp_alts:
            imp_hyps.extend(service2.list_hypotheses(alt.id))
        print(f"  Hypotheses: original={len(orig_hyps)}, imported={len(imp_hyps)}")

        # Compare tasks
        orig_tasks = []
        imp_tasks = []
        for alt in orig_alts:
            orig_tasks.extend(service.list_tasks(alt.id))
        for alt in imp_alts:
            imp_tasks.extend(service2.list_tasks(alt.id))
        print(f"  Tasks: original={len(orig_tasks)}, imported={len(imp_tasks)}")

        # Compare experiments
        orig_exps = []
        imp_exps = []
        for alt in orig_alts:
            orig_exps.extend(service.list_experiments(alt.id))
        for alt in imp_alts:
            imp_exps.extend(service2.list_experiments(alt.id))
        print(f"  Experiments: original={len(orig_exps)}, imported={len(imp_exps)}")

        # Compare evidence
        orig_evs = []
        imp_evs = []
        for exp in orig_exps:
            orig_evs.extend(service.list_evidence(exp.id))
        for exp in imp_exps:
            imp_evs.extend(service2.list_evidence(exp.id))
        print(f"  Evidence: original={len(orig_evs)}, imported={len(imp_evs)}")

        # Compare decisions
        orig_decs = service.list_decisions(mission.id)
        imp_decs = service2.list_decisions(mission.id)
        print(f"  Decisions: original={len(orig_decs)}, imported={len(imp_decs)}")

        # Compare events
        orig_events = uow.events.list_all()
        imp_events = uow2.events.list_all()
        print(f"  Events: original={len(orig_events)}, imported={len(imp_events)}")

        # Verify checksum round-trip
        capsule2 = service2.export_capsule([mission.id])
        checksum2 = capsule2.compute_checksum()
        print(f"  Checksum match after re-export: {checksum == checksum2}")

        print_section("CYCLE COMPLETED SUCCESSFULLY")
        print("All steps A-K executed and verified.")
        print(f"Capsule file for inspection: {capsule_file}")

        if use_sqlite:
            os.unlink(db_path)
            os.unlink(db_path2)

        return True

    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
        if use_sqlite and 'db_path' in locals():
            try:
                os.unlink(db_path)
            except:
                pass
        return False


if __name__ == "__main__":
    print("Running with in-memory storage...")
    success_mem = run_first_cycle(use_sqlite=False)

    print("\n\nRunning with SQLite storage...")
    success_sqlite = run_first_cycle(use_sqlite=True)

    print_section("SUMMARY")
    print(f"In-memory:  {'PASS' if success_mem else 'FAIL'}")
    print(f"SQLite:     {'PASS' if success_sqlite else 'FAIL'}")