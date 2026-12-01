"""
Repository interfaces and in-memory implementation for Charles NEXO.
Version 1.0.0 - Preparation release.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Type, TypeVar
from uuid import UUID

from .domain import (
    Mission, Alternative, Hypothesis, Task, Experiment,
    Evidence, Decision, Event, RetrospectPoint,
    ArtifactReference, ExternalReference, CapsuleManifest,
    MissionState, AlternativeState, TaskState, ExperimentState,
    EntityType, ActionType, DomainError, NotFoundError, ConflictError,
    BusinessRuleError, new_id, now_iso
)

T = TypeVar('T')


class Repository(ABC):
    @abstractmethod
    def save(self, entity: T) -> T:
        pass

    @abstractmethod
    def get(self, entity_id: str) -> Optional[T]:
        pass

    @abstractmethod
    def delete(self, entity_id: str) -> bool:
        pass

    @abstractmethod
    def list_all(self) -> List[T]:
        pass


class MissionRepository(Repository):
    def __init__(self):
        self._missions: Dict[str, Mission] = {}
        self._lock = threading.RLock()

    def save(self, mission: Mission) -> Mission:
        with self._lock:
            self._missions[mission.id] = mission
        return mission

    def get(self, entity_id: str) -> Optional[Mission]:
        with self._lock:
            return self._missions.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            if entity_id in self._missions:
                del self._missions[entity_id]
                return True
            return False

    def list_all(self) -> List[Mission]:
        with self._lock:
            return list(self._missions.values())

    def get_by_state(self, state: str) -> List[Mission]:
        with self._lock:
            return [m for m in self._missions.values() if m.state == state]


class AlternativeRepository(Repository):
    def __init__(self):
        self._alternatives: Dict[str, Alternative] = {}
        self._by_mission: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, alternative: Alternative) -> Alternative:
        with self._lock:
            self._alternatives[alternative.id] = alternative
            if alternative.mission_id not in self._by_mission:
                self._by_mission[alternative.mission_id] = set()
            self._by_mission[alternative.mission_id].add(alternative.id)
        return alternative

    def get(self, entity_id: str) -> Optional[Alternative]:
        with self._lock:
            return self._alternatives.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            alt = self._alternatives.get(entity_id)
            if alt:
                del self._alternatives[entity_id]
                if alt.mission_id in self._by_mission:
                    self._by_mission[alt.mission_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Alternative]:
        with self._lock:
            return list(self._alternatives.values())

    def get_by_mission(self, mission_id: str) -> List[Alternative]:
        with self._lock:
            ids = self._by_mission.get(mission_id, set())
            return [self._alternatives[i] for i in ids if i in self._alternatives]

    def get_chosen(self, mission_id: str) -> Optional[Alternative]:
        with self._lock:
            for alt in self.get_by_mission(mission_id):
                if alt.state == AlternativeState.CHOSEN.value:
                    return alt
            return None


class HypothesisRepository(Repository):
    def __init__(self):
        self._hypotheses: Dict[str, Hypothesis] = {}
        self._by_alternative: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, hypothesis: Hypothesis) -> Hypothesis:
        with self._lock:
            self._hypotheses[hypothesis.id] = hypothesis
            if hypothesis.alternative_id not in self._by_alternative:
                self._by_alternative[hypothesis.alternative_id] = set()
            self._by_alternative[hypothesis.alternative_id].add(hypothesis.id)
        return hypothesis

    def get(self, entity_id: str) -> Optional[Hypothesis]:
        with self._lock:
            return self._hypotheses.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            hyp = self._hypotheses.get(entity_id)
            if hyp:
                del self._hypotheses[entity_id]
                if hyp.alternative_id in self._by_alternative:
                    self._by_alternative[hyp.alternative_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Hypothesis]:
        with self._lock:
            return list(self._hypotheses.values())

    def get_by_alternative(self, alternative_id: str) -> List[Hypothesis]:
        with self._lock:
            ids = self._by_alternative.get(alternative_id, set())
            return [self._hypotheses[i] for i in ids if i in self._hypotheses]


class TaskRepository(Repository):
    def __init__(self):
        self._tasks: Dict[str, Task] = {}
        self._by_alternative: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, task: Task) -> Task:
        with self._lock:
            self._tasks[task.id] = task
            if task.alternative_id not in self._by_alternative:
                self._by_alternative[task.alternative_id] = set()
            self._by_alternative[task.alternative_id].add(task.id)
        return task

    def get(self, entity_id: str) -> Optional[Task]:
        with self._lock:
            return self._tasks.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(entity_id)
            if task:
                del self._tasks[entity_id]
                if task.alternative_id in self._by_alternative:
                    self._by_alternative[task.alternative_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Task]:
        with self._lock:
            return list(self._tasks.values())

    def get_by_alternative(self, alternative_id: str) -> List[Task]:
        with self._lock:
            ids = self._by_alternative.get(alternative_id, set())
            return [self._tasks[i] for i in ids if i in self._tasks]


class ExperimentRepository(Repository):
    def __init__(self):
        self._experiments: Dict[str, Experiment] = {}
        self._by_alternative: Dict[str, Set[str]] = {}
        self._by_hypothesis: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, experiment: Experiment) -> Experiment:
        with self._lock:
            self._experiments[experiment.id] = experiment
            if experiment.alternative_id not in self._by_alternative:
                self._by_alternative[experiment.alternative_id] = set()
            self._by_alternative[experiment.alternative_id].add(experiment.id)
            if experiment.hypothesis_id not in self._by_hypothesis:
                self._by_hypothesis[experiment.hypothesis_id] = set()
            self._by_hypothesis[experiment.hypothesis_id].add(experiment.id)
        return experiment

    def get(self, entity_id: str) -> Optional[Experiment]:
        with self._lock:
            return self._experiments.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            exp = self._experiments.get(entity_id)
            if exp:
                del self._experiments[entity_id]
                if exp.alternative_id in self._by_alternative:
                    self._by_alternative[exp.alternative_id].discard(entity_id)
                if exp.hypothesis_id in self._by_hypothesis:
                    self._by_hypothesis[exp.hypothesis_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Experiment]:
        with self._lock:
            return list(self._experiments.values())

    def get_by_alternative(self, alternative_id: str) -> List[Experiment]:
        with self._lock:
            ids = self._by_alternative.get(alternative_id, set())
            return [self._experiments[i] for i in ids if i in self._experiments]

    def get_by_hypothesis(self, hypothesis_id: str) -> List[Experiment]:
        with self._lock:
            ids = self._by_hypothesis.get(hypothesis_id, set())
            return [self._experiments[i] for i in ids if i in self._experiments]


class EvidenceRepository(Repository):
    def __init__(self):
        self._evidence: Dict[str, Evidence] = {}
        self._by_experiment: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, evidence: Evidence) -> Evidence:
        with self._lock:
            self._evidence[evidence.id] = evidence
            if evidence.experiment_id:
                if evidence.experiment_id not in self._by_experiment:
                    self._by_experiment[evidence.experiment_id] = set()
                self._by_experiment[evidence.experiment_id].add(evidence.id)
        return evidence

    def get(self, entity_id: str) -> Optional[Evidence]:
        with self._lock:
            return self._evidence.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            ev = self._evidence.get(entity_id)
            if ev:
                del self._evidence[entity_id]
                if ev.experiment_id and ev.experiment_id in self._by_experiment:
                    self._by_experiment[ev.experiment_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Evidence]:
        with self._lock:
            return list(self._evidence.values())

    def get_by_experiment(self, experiment_id: str) -> List[Evidence]:
        with self._lock:
            ids = self._by_experiment.get(experiment_id, set())
            return [self._evidence[i] for i in ids if i in self._evidence]


class DecisionRepository(Repository):
    def __init__(self):
        self._decisions: Dict[str, Decision] = {}
        self._by_mission: Dict[str, Set[str]] = {}
        self._lock = threading.RLock()

    def save(self, decision: Decision) -> Decision:
        with self._lock:
            self._decisions[decision.id] = decision
            if decision.mission_id not in self._by_mission:
                self._by_mission[decision.mission_id] = set()
            self._by_mission[decision.mission_id].add(decision.id)
        return decision

    def get(self, entity_id: str) -> Optional[Decision]:
        with self._lock:
            return self._decisions.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            dec = self._decisions.get(entity_id)
            if dec:
                del self._decisions[entity_id]
                if dec.mission_id in self._by_mission:
                    self._by_mission[dec.mission_id].discard(entity_id)
                return True
            return False

    def list_all(self) -> List[Decision]:
        with self._lock:
            return list(self._decisions.values())

    def get_by_mission(self, mission_id: str) -> List[Decision]:
        with self._lock:
            ids = self._by_mission.get(mission_id, set())
            return [self._decisions[i] for i in ids if i in self._decisions]

    def get_latest(self, mission_id: str) -> Optional[Decision]:
        decisions = self.get_by_mission(mission_id)
        if not decisions:
            return None
        return max(decisions, key=lambda d: d.decided_at)


class EventRepository(Repository):
    def __init__(self):
        self._events: Dict[str, Event] = {}
        self._by_entity: Dict[str, List[str]] = {}
        self._lock = threading.RLock()

    def save(self, event: Event) -> Event:
        with self._lock:
            self._events[event.id] = event
            key = f"{event.entity_type}:{event.entity_id}"
            if key not in self._by_entity:
                self._by_entity[key] = []
            self._by_entity[key].append(event.id)
        return event

    def get(self, entity_id: str) -> Optional[Event]:
        with self._lock:
            return self._events.get(entity_id)

    def delete(self, entity_id: str) -> bool:
        with self._lock:
            if entity_id in self._events:
                del self._events[entity_id]
                return True
            return False

    def list_all(self) -> List[Event]:
        with self._lock:
            return sorted(self._events.values(), key=lambda e: e.timestamp)

    def get_by_entity(self, entity_type: str, entity_id: str) -> List[Event]:
        with self._lock:
            key = f"{entity_type}:{entity_id}"
            ids = self._by_entity.get(key, [])
            return [self._events[i] for i in ids if i in self._events]

    # Alias for compatibility
    get_events_by_entity = get_by_entity


class InMemoryUnitOfWork:
    def __init__(self):
        self.missions = MissionRepository()
        self.alternatives = AlternativeRepository()
        self.hypotheses = HypothesisRepository()
        self.tasks = TaskRepository()
        self.experiments = ExperimentRepository()
        self.evidence = EvidenceRepository()
        self.decisions = DecisionRepository()
        self.events = EventRepository()
        self._committed = False

    def commit(self):
        self._committed = True

    def rollback(self):
        pass


class SQLiteUnitOfWork:
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS missions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        objective TEXT NOT NULL,
        scope_included TEXT NOT NULL,
        scope_excluded TEXT NOT NULL,
        constraints TEXT NOT NULL,
        success_criteria TEXT NOT NULL,
        state TEXT NOT NULL,
        chosen_alternative_id TEXT,
        next_action TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revision INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS alternatives (
        id TEXT PRIMARY KEY,
        mission_id TEXT NOT NULL,
        parent_alternative_id TEXT,
        title TEXT NOT NULL,
        proposal TEXT NOT NULL,
        assumptions TEXT NOT NULL,
        risks TEXT NOT NULL,
        expected_benefits TEXT NOT NULL,
        state TEXT NOT NULL,
        discard_reason TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revision INTEGER NOT NULL,
        FOREIGN KEY (mission_id) REFERENCES missions(id)
    );

    CREATE INDEX IF NOT EXISTS idx_alternatives_mission ON alternatives(mission_id);

    CREATE TABLE IF NOT EXISTS hypotheses (
        id TEXT PRIMARY KEY,
        mission_id TEXT NOT NULL,
        alternative_id TEXT NOT NULL,
        text TEXT NOT NULL,
        classification TEXT NOT NULL,
        origin TEXT NOT NULL,
        evidence_ids TEXT NOT NULL,
        validation_condition TEXT NOT NULL,
        verification_state TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revision INTEGER NOT NULL,
        FOREIGN KEY (mission_id) REFERENCES missions(id),
        FOREIGN KEY (alternative_id) REFERENCES alternatives(id)
    );

    CREATE INDEX IF NOT EXISTS idx_hypotheses_alternative ON hypotheses(alternative_id);

    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        mission_id TEXT NOT NULL,
        alternative_id TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        priority INTEGER NOT NULL,
        state TEXT NOT NULL,
        dependencies TEXT NOT NULL,
        completion_criterion TEXT NOT NULL,
        blocked_reason TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revision INTEGER NOT NULL,
        FOREIGN KEY (mission_id) REFERENCES missions(id),
        FOREIGN KEY (alternative_id) REFERENCES alternatives(id)
    );

    CREATE INDEX IF NOT EXISTS idx_tasks_alternative ON tasks(alternative_id);

    CREATE TABLE IF NOT EXISTS experiments (
        id TEXT PRIMARY KEY,
        alternative_id TEXT NOT NULL,
        hypothesis_id TEXT NOT NULL,
        question TEXT NOT NULL,
        procedure TEXT NOT NULL,
        preconditions TEXT NOT NULL,
        approval_criterion TEXT NOT NULL,
        state TEXT NOT NULL,
        result TEXT,
        evidence_ids TEXT NOT NULL,
        result_origin TEXT NOT NULL,
        executed_by TEXT,
        executed_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        revision INTEGER NOT NULL,
        FOREIGN KEY (alternative_id) REFERENCES alternatives(id),
        FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(id)
    );

    CREATE INDEX IF NOT EXISTS idx_experiments_alternative ON experiments(alternative_id);
    CREATE INDEX IF NOT EXISTS idx_experiments_hypothesis ON experiments(hypothesis_id);

    CREATE TABLE IF NOT EXISTS evidence (
        id TEXT PRIMARY KEY,
        type TEXT NOT NULL,
        content TEXT NOT NULL,
        origin TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        verification_method TEXT,
        experiment_id TEXT,
        checksum TEXT NOT NULL,
        FOREIGN KEY (experiment_id) REFERENCES experiments(id)
    );

    CREATE INDEX IF NOT EXISTS idx_evidence_experiment ON evidence(experiment_id);

    CREATE TABLE IF NOT EXISTS decisions (
        id TEXT PRIMARY KEY,
        mission_id TEXT NOT NULL,
        context TEXT NOT NULL,
        alternatives_considered TEXT NOT NULL,
        chosen_alternative_id TEXT NOT NULL,
        justification TEXT NOT NULL,
        evidence_ids TEXT NOT NULL,
        revisit_conditions TEXT NOT NULL,
        decided_at TEXT NOT NULL,
        revision INTEGER NOT NULL,
        FOREIGN KEY (mission_id) REFERENCES missions(id)
    );

    CREATE INDEX IF NOT EXISTS idx_decisions_mission ON decisions(mission_id);

    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        action_type TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        origin TEXT NOT NULL,
        summary TEXT NOT NULL,
        revision_before INTEGER,
        revision_after INTEGER
    );

    CREATE INDEX IF NOT EXISTS idx_events_entity ON events(entity_type, entity_id);
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._local = threading.local()

    @contextmanager
    def _get_conn(self):
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield self._local.conn
        except Exception:
            self._local.conn.rollback()
            raise

    def initialize(self):
        with self._get_conn() as conn:
            conn.executescript(self.SCHEMA)
            conn.commit()

    def _execute(self, query: str, params: Tuple = ()) -> sqlite3.Cursor:
        with self._get_conn() as conn:
            return conn.execute(query, params)

    def _fetchone(self, query: str, params: Tuple = ()) -> Optional[sqlite3.Row]:
        return self._execute(query, params).fetchone()

    def _fetchall(self, query: str, params: Tuple = ()) -> List[sqlite3.Row]:
        return self._execute(query, params).fetchall()

    def commit(self):
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.commit()

    def rollback(self):
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.rollback()

    def close(self):
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.close()
            self._local.conn = None

    def _row_to_mission(self, row: sqlite3.Row) -> Mission:
        return Mission(
            id=row['id'],
            title=row['title'],
            objective=row['objective'],
            scope_included=json.loads(row['scope_included']),
            scope_excluded=json.loads(row['scope_excluded']),
            constraints=json.loads(row['constraints']),
            success_criteria=json.loads(row['success_criteria']),
            state=row['state'],
            chosen_alternative_id=row['chosen_alternative_id'],
            next_action=row['next_action'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            revision=row['revision']
        )

    def _row_to_alternative(self, row: sqlite3.Row) -> Alternative:
        return Alternative(
            id=row['id'],
            mission_id=row['mission_id'],
            parent_alternative_id=row['parent_alternative_id'],
            title=row['title'],
            proposal=row['proposal'],
            assumptions=json.loads(row['assumptions']),
            risks=json.loads(row['risks']),
            expected_benefits=json.loads(row['expected_benefits']),
            state=row['state'],
            discard_reason=row['discard_reason'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            revision=row['revision']
        )

    def _row_to_hypothesis(self, row: sqlite3.Row) -> Hypothesis:
        return Hypothesis(
            id=row['id'],
            mission_id=row['mission_id'],
            alternative_id=row['alternative_id'],
            text=row['text'],
            classification=row['classification'],
            origin=row['origin'],
            evidence_ids=json.loads(row['evidence_ids']),
            validation_condition=row['validation_condition'],
            verification_state=row['verification_state'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            revision=row['revision']
        )

    def _row_to_task(self, row: sqlite3.Row) -> Task:
        return Task(
            id=row['id'],
            mission_id=row['mission_id'],
            alternative_id=row['alternative_id'],
            title=row['title'],
            description=row['description'],
            priority=row['priority'],
            state=row['state'],
            dependencies=json.loads(row['dependencies']),
            completion_criterion=row['completion_criterion'],
            blocked_reason=row['blocked_reason'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            revision=row['revision']
        )

    def _row_to_experiment(self, row: sqlite3.Row) -> Experiment:
        return Experiment(
            id=row['id'],
            alternative_id=row['alternative_id'],
            hypothesis_id=row['hypothesis_id'],
            question=row['question'],
            procedure=row['procedure'],
            preconditions=json.loads(row['preconditions']),
            approval_criterion=row['approval_criterion'],
            state=row['state'],
            result=row['result'],
            evidence_ids=json.loads(row['evidence_ids']),
            result_origin=row['result_origin'],
            executed_by=row['executed_by'],
            executed_at=row['executed_at'],
            created_at=row['created_at'],
            updated_at=row['updated_at'],
            revision=row['revision']
        )

    def _row_to_evidence(self, row: sqlite3.Row) -> Evidence:
        return Evidence(
            id=row['id'],
            type=row['type'],
            content=row['content'],
            origin=row['origin'],
            recorded_at=row['recorded_at'],
            verification_method=row['verification_method'],
            experiment_id=row['experiment_id'],
            checksum=row['checksum']
        )

    def _row_to_decision(self, row: sqlite3.Row) -> Decision:
        return Decision(
            id=row['id'],
            mission_id=row['mission_id'],
            context=row['context'],
            alternatives_considered=json.loads(row['alternatives_considered']),
            chosen_alternative_id=row['chosen_alternative_id'],
            justification=row['justification'],
            evidence_ids=json.loads(row['evidence_ids']),
            revisit_conditions=json.loads(row['revisit_conditions']),
            decided_at=row['decided_at'],
            revision=row['revision']
        )

    def _row_to_event(self, row: sqlite3.Row) -> Event:
        return Event(
            id=row['id'],
            entity_type=row['entity_type'],
            entity_id=row['entity_id'],
            action_type=row['action_type'],
            timestamp=row['timestamp'],
            origin=row['origin'],
            summary=row['summary'],
            revision_before=row['revision_before'],
            revision_after=row['revision_after']
        )

    def save_mission(self, mission: Mission) -> Mission:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO missions
                (id, title, objective, scope_included, scope_excluded, constraints,
                 success_criteria, state, chosen_alternative_id, next_action,
                 created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                mission.id, mission.title, mission.objective,
                json.dumps(mission.scope_included), json.dumps(mission.scope_excluded),
                json.dumps(mission.constraints), json.dumps(mission.success_criteria),
                mission.state, mission.chosen_alternative_id, mission.next_action,
                mission.created_at, mission.updated_at, mission.revision
            ))
        return mission

    def get_mission(self, entity_id: str) -> Optional[Mission]:
        row = self._fetchone("SELECT * FROM missions WHERE id = ?", (entity_id,))
        return self._row_to_mission(row) if row else None

    def delete_mission(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM missions WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_missions(self) -> List[Mission]:
        rows = self._fetchall("SELECT * FROM missions")
        return [self._row_to_mission(r) for r in rows]

    def save_alternative(self, alternative: Alternative) -> Alternative:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO alternatives
                (id, mission_id, parent_alternative_id, title, proposal, assumptions,
                 risks, expected_benefits, state, discard_reason, created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                alternative.id, alternative.mission_id, alternative.parent_alternative_id,
                alternative.title, alternative.proposal,
                json.dumps(alternative.assumptions), json.dumps(alternative.risks),
                json.dumps(alternative.expected_benefits), alternative.state,
                alternative.discard_reason, alternative.created_at, alternative.updated_at,
                alternative.revision
            ))
        return alternative

    def get_alternative(self, entity_id: str) -> Optional[Alternative]:
        row = self._fetchone("SELECT * FROM alternatives WHERE id = ?", (entity_id,))
        return self._row_to_alternative(row) if row else None

    def delete_alternative(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM alternatives WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_alternatives(self) -> List[Alternative]:
        rows = self._fetchall("SELECT * FROM alternatives")
        return [self._row_to_alternative(r) for r in rows]

    def get_alternatives_by_mission(self, mission_id: str) -> List[Alternative]:
        rows = self._fetchall("SELECT * FROM alternatives WHERE mission_id = ?", (mission_id,))
        return [self._row_to_alternative(r) for r in rows]

    def get_chosen_alternative(self, mission_id: str) -> Optional[Alternative]:
        row = self._fetchone(
            "SELECT * FROM alternatives WHERE mission_id = ? AND state = ?",
            (mission_id, AlternativeState.CHOSEN.value)
        )
        return self._row_to_alternative(row) if row else None

    def save_hypothesis(self, hypothesis: Hypothesis) -> Hypothesis:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO hypotheses
                (id, mission_id, alternative_id, text, classification, origin,
                 evidence_ids, validation_condition, verification_state,
                 created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                hypothesis.id, hypothesis.mission_id, hypothesis.alternative_id,
                hypothesis.text, hypothesis.classification, hypothesis.origin,
                json.dumps(hypothesis.evidence_ids), hypothesis.validation_condition,
                hypothesis.verification_state, hypothesis.created_at,
                hypothesis.updated_at, hypothesis.revision
            ))
        return hypothesis

    def get_hypothesis(self, entity_id: str) -> Optional[Hypothesis]:
        row = self._fetchone("SELECT * FROM hypotheses WHERE id = ?", (entity_id,))
        return self._row_to_hypothesis(row) if row else None

    def delete_hypothesis(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM hypotheses WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_hypotheses(self) -> List[Hypothesis]:
        rows = self._fetchall("SELECT * FROM hypotheses")
        return [self._row_to_hypothesis(r) for r in rows]

    def get_hypotheses_by_alternative(self, alternative_id: str) -> List[Hypothesis]:
        rows = self._fetchall("SELECT * FROM hypotheses WHERE alternative_id = ?", (alternative_id,))
        return [self._row_to_hypothesis(r) for r in rows]

    def save_task(self, task: Task) -> Task:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO tasks
                (id, mission_id, alternative_id, title, description, priority,
                 state, dependencies, completion_criterion, blocked_reason,
                 created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                task.id, task.mission_id, task.alternative_id, task.title,
                task.description, task.priority, task.state,
                json.dumps(task.dependencies), task.completion_criterion,
                task.blocked_reason, task.created_at, task.updated_at, task.revision
            ))
        return task

    def get_task(self, entity_id: str) -> Optional[Task]:
        row = self._fetchone("SELECT * FROM tasks WHERE id = ?", (entity_id,))
        return self._row_to_task(row) if row else None

    def delete_task(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_tasks(self) -> List[Task]:
        rows = self._fetchall("SELECT * FROM tasks")
        return [self._row_to_task(r) for r in rows]

    def get_tasks_by_alternative(self, alternative_id: str) -> List[Task]:
        rows = self._fetchall("SELECT * FROM tasks WHERE alternative_id = ?", (alternative_id,))
        return [self._row_to_task(r) for r in rows]

    def save_experiment(self, experiment: Experiment) -> Experiment:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO experiments
                (id, alternative_id, hypothesis_id, question, procedure, preconditions,
                 approval_criterion, state, result, evidence_ids, result_origin,
                 executed_by, executed_at, created_at, updated_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                experiment.id, experiment.alternative_id, experiment.hypothesis_id,
                experiment.question, experiment.procedure,
                json.dumps(experiment.preconditions), experiment.approval_criterion,
                experiment.state, experiment.result, json.dumps(experiment.evidence_ids),
                experiment.result_origin, experiment.executed_by, experiment.executed_at,
                experiment.created_at, experiment.updated_at, experiment.revision
            ))
        return experiment

    def get_experiment(self, entity_id: str) -> Optional[Experiment]:
        row = self._fetchone("SELECT * FROM experiments WHERE id = ?", (entity_id,))
        return self._row_to_experiment(row) if row else None

    def delete_experiment(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM experiments WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_experiments(self) -> List[Experiment]:
        rows = self._fetchall("SELECT * FROM experiments")
        return [self._row_to_experiment(r) for r in rows]

    def get_experiments_by_alternative(self, alternative_id: str) -> List[Experiment]:
        rows = self._fetchall("SELECT * FROM experiments WHERE alternative_id = ?", (alternative_id,))
        return [self._row_to_experiment(r) for r in rows]

    def get_experiments_by_hypothesis(self, hypothesis_id: str) -> List[Experiment]:
        rows = self._fetchall("SELECT * FROM experiments WHERE hypothesis_id = ?", (hypothesis_id,))
        return [self._row_to_experiment(r) for r in rows]

    def save_evidence(self, evidence: Evidence) -> Evidence:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO evidence
                (id, type, content, origin, recorded_at, verification_method,
                 experiment_id, checksum)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                evidence.id, evidence.type, evidence.content, evidence.origin,
                evidence.recorded_at, evidence.verification_method,
                evidence.experiment_id, evidence.checksum
            ))
        return evidence

    def get_evidence(self, entity_id: str) -> Optional[Evidence]:
        row = self._fetchone("SELECT * FROM evidence WHERE id = ?", (entity_id,))
        return self._row_to_evidence(row) if row else None

    def delete_evidence(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM evidence WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_evidence(self) -> List[Evidence]:
        rows = self._fetchall("SELECT * FROM evidence")
        return [self._row_to_evidence(r) for r in rows]

    def get_evidence_by_experiment(self, experiment_id: str) -> List[Evidence]:
        rows = self._fetchall("SELECT * FROM evidence WHERE experiment_id = ?", (experiment_id,))
        return [self._row_to_evidence(r) for r in rows]

    def save_decision(self, decision: Decision) -> Decision:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO decisions
                (id, mission_id, context, alternatives_considered, chosen_alternative_id,
                 justification, evidence_ids, revisit_conditions, decided_at, revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                decision.id, decision.mission_id, decision.context,
                json.dumps(decision.alternatives_considered), decision.chosen_alternative_id,
                decision.justification, json.dumps(decision.evidence_ids),
                json.dumps(decision.revisit_conditions), decision.decided_at, decision.revision
            ))
        return decision

    def get_decision(self, entity_id: str) -> Optional[Decision]:
        row = self._fetchone("SELECT * FROM decisions WHERE id = ?", (entity_id,))
        return self._row_to_decision(row) if row else None

    def delete_decision(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM decisions WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_decisions(self) -> List[Decision]:
        rows = self._fetchall("SELECT * FROM decisions")
        return [self._row_to_decision(r) for r in rows]

    def get_decisions_by_mission(self, mission_id: str) -> List[Decision]:
        rows = self._fetchall("SELECT * FROM decisions WHERE mission_id = ?", (mission_id,))
        return [self._row_to_decision(r) for r in rows]

    def get_latest_decision(self, mission_id: str) -> Optional[Decision]:
        row = self._fetchone(
            "SELECT * FROM decisions WHERE mission_id = ? ORDER BY decided_at DESC LIMIT 1",
            (mission_id,)
        )
        return self._row_to_decision(row) if row else None

    def save_event(self, event: Event) -> Event:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO events
                (id, entity_type, entity_id, action_type, timestamp, origin,
                 summary, revision_before, revision_after)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.id, event.entity_type, event.entity_id, event.action_type,
                event.timestamp, event.origin, event.summary,
                event.revision_before, event.revision_after
            ))
        return event

    def get_event(self, entity_id: str) -> Optional[Event]:
        row = self._fetchone("SELECT * FROM events WHERE id = ?", (entity_id,))
        return self._row_to_event(row) if row else None

    def delete_event(self, entity_id: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM events WHERE id = ?", (entity_id,))
            return cursor.rowcount > 0

    def list_events(self) -> List[Event]:
        rows = self._fetchall("SELECT * FROM events ORDER BY timestamp")
        return [self._row_to_event(r) for r in rows]

    def get_events_by_entity(self, entity_type: str, entity_id: str) -> List[Event]:
        rows = self._fetchall(
            "SELECT * FROM events WHERE entity_type = ? AND entity_id = ? ORDER BY timestamp",
            (entity_type, entity_id)
        )
        return [self._row_to_event(r) for r in rows]


class _SQLiteRepositoryWrapper:
    """Wrapper to give SQLiteUnitOfWork the same interface as InMemoryUnitOfWork."""

    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    @property
    def missions(self):
        return _SQLiteMissionRepo(self._uow)

    @property
    def alternatives(self):
        return _SQLiteAlternativeRepo(self._uow)

    @property
    def hypotheses(self):
        return _SQLiteHypothesisRepo(self._uow)

    @property
    def tasks(self):
        return _SQLiteTaskRepo(self._uow)

    @property
    def experiments(self):
        return _SQLiteExperimentRepo(self._uow)

    @property
    def evidence(self):
        return _SQLiteEvidenceRepo(self._uow)

    @property
    def decisions(self):
        return _SQLiteDecisionRepo(self._uow)

    @property
    def events(self):
        return _SQLiteEventRepo(self._uow)


class _SQLiteMissionRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, mission):
        return self._uow.save_mission(mission)

    def get(self, entity_id: str):
        return self._uow.get_mission(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_mission(entity_id)

    def list_all(self):
        return self._uow.list_missions()

    def get_by_state(self, state: str):
        return [m for m in self.list_all() if m.state == state]


class _SQLiteAlternativeRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, alternative):
        return self._uow.save_alternative(alternative)

    def get(self, entity_id: str):
        return self._uow.get_alternative(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_alternative(entity_id)

    def list_all(self):
        return self._uow.list_alternatives()

    def get_by_mission(self, mission_id: str):
        return self._uow.get_alternatives_by_mission(mission_id)

    def get_chosen(self, mission_id: str):
        return self._uow.get_chosen_alternative(mission_id)


class _SQLiteHypothesisRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, hypothesis):
        return self._uow.save_hypothesis(hypothesis)

    def get(self, entity_id: str):
        return self._uow.get_hypothesis(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_hypothesis(entity_id)

    def list_all(self):
        return self._uow.list_hypotheses()

    def get_by_alternative(self, alternative_id: str):
        return self._uow.get_hypotheses_by_alternative(alternative_id)


class _SQLiteTaskRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, task):
        return self._uow.save_task(task)

    def get(self, entity_id: str):
        return self._uow.get_task(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_task(entity_id)

    def list_all(self):
        return self._uow.list_tasks()

    def get_by_alternative(self, alternative_id: str):
        return self._uow.get_tasks_by_alternative(alternative_id)


class _SQLiteExperimentRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, experiment):
        return self._uow.save_experiment(experiment)

    def get(self, entity_id: str):
        return self._uow.get_experiment(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_experiment(entity_id)

    def list_all(self):
        return self._uow.list_experiments()

    def get_by_alternative(self, alternative_id: str):
        return self._uow.get_experiments_by_alternative(alternative_id)

    def get_by_hypothesis(self, hypothesis_id: str):
        return self._uow.get_experiments_by_hypothesis(hypothesis_id)


class _SQLiteEvidenceRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, evidence):
        return self._uow.save_evidence(evidence)

    def get(self, entity_id: str):
        return self._uow.get_evidence(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_evidence(entity_id)

    def list_all(self):
        return self._uow.list_evidence()

    def get_by_experiment(self, experiment_id: str):
        return self._uow.get_evidence_by_experiment(experiment_id)


class _SQLiteDecisionRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, decision):
        return self._uow.save_decision(decision)

    def get(self, entity_id: str):
        return self._uow.get_decision(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_decision(entity_id)

    def list_all(self):
        return self._uow.list_decisions()

    def get_by_mission(self, mission_id: str):
        return self._uow.get_decisions_by_mission(mission_id)

    def get_latest(self, mission_id: str):
        return self._uow.get_latest_decision(mission_id)


class _SQLiteEventRepo:
    def __init__(self, uow: SQLiteUnitOfWork):
        self._uow = uow

    def save(self, event):
        return self._uow.save_event(event)

    def get(self, entity_id: str):
        return self._uow.get_event(entity_id)

    def delete(self, entity_id: str) -> bool:
        return self._uow.delete_event(entity_id)

    def list_all(self):
        return self._uow.list_events()

    def get_by_entity(self, entity_type: str, entity_id: str):
        return self._uow.get_events_by_entity(entity_type, entity_id)

    # Alias for compatibility
    get_events_by_entity = get_by_entity


# Add _repos property to SQLiteUnitOfWork
@property
def _sqlite_repos(self):
    if not hasattr(self, '_repo_wrapper'):
        self._repo_wrapper = _SQLiteRepositoryWrapper(self)
    return self._repo_wrapper

SQLiteUnitOfWork._repos = _sqlite_repos

# Monkey-patch the properties with proper closure
def _make_repo_property(attr_name):
    def getter(self):
        return self._repos.__getattribute__(attr_name)
    return property(getter)

for attr in ['missions', 'alternatives', 'hypotheses', 'tasks', 'experiments',
             'evidence', 'decisions', 'events']:
    setattr(SQLiteUnitOfWork, attr, _make_repo_property(attr))