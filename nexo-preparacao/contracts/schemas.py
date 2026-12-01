"""
JSON Schema definitions for Charles NEXO domain entities.
Version 1.0.0 - Preparation release.
"""
from __future__ import annotations

SCHEMA_VERSION = "1.0.0"

MISSION_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Mission",
    "required": [
        "id", "title", "objective", "scope_included", "scope_excluded",
        "constraints", "success_criteria", "state", "created_at", "updated_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "objective": {"type": "string", "minLength": 1, "maxLength": 5000},
        "scope_included": {"type": "array", "items": {"type": "string"}, "maxItems": 50},
        "scope_excluded": {"type": "array", "items": {"type": "string"}, "maxItems": 50},
        "constraints": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
        "success_criteria": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
        "state": {"type": "string", "enum": ["active", "paused", "completed", "archived"]},
        "chosen_alternative_id": {"type": ["string", "null"], "format": "uuid"},
        "next_action": {"type": ["string", "null"], "maxLength": 500},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

ALTERNATIVE_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Alternative",
    "required": [
        "id", "mission_id", "title", "proposal", "assumptions", "risks",
        "expected_benefits", "state", "created_at", "updated_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "mission_id": {"type": "string", "format": "uuid"},
        "parent_alternative_id": {"type": ["string", "null"], "format": "uuid"},
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "proposal": {"type": "string", "minLength": 1, "maxLength": 10000},
        "assumptions": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
        "risks": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
        "expected_benefits": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
        "state": {"type": "string", "enum": ["exploring", "chosen", "discarded"]},
        "discard_reason": {"type": ["string", "null"], "maxLength": 1000},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

HYPOTHESIS_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Hypothesis",
    "required": [
        "id", "mission_id", "alternative_id", "text", "classification",
        "origin", "evidence_ids", "validation_condition", "verification_state",
        "created_at", "updated_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "mission_id": {"type": "string", "format": "uuid"},
        "alternative_id": {"type": "string", "format": "uuid"},
        "text": {"type": "string", "minLength": 1, "maxLength": 5000},
        "classification": {"type": "string", "enum": ["hypothesis", "estimate", "observation"]},
        "origin": {"type": "string", "enum": ["user", "model", "tool"]},
        "evidence_ids": {"type": "array", "items": {"type": "string", "format": "uuid"}},
        "validation_condition": {"type": "string", "maxLength": 2000},
        "verification_state": {"type": "string", "enum": ["unverified", "verified", "refuted"]},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

TASK_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Task",
    "required": [
        "id", "mission_id", "alternative_id", "title", "description",
        "priority", "state", "dependencies", "completion_criterion",
        "blocked_reason", "created_at", "updated_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "mission_id": {"type": "string", "format": "uuid"},
        "alternative_id": {"type": "string", "format": "uuid"},
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "description": {"type": "string", "maxLength": 5000},
        "priority": {"type": "integer", "minimum": 1, "maximum": 5},
        "state": {"type": "string", "enum": ["pending", "in_progress", "blocked", "completed"]},
        "dependencies": {"type": "array", "items": {"type": "string", "format": "uuid"}},
        "completion_criterion": {"type": "string", "maxLength": 1000},
        "blocked_reason": {"type": ["string", "null"], "maxLength": 500},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

EXPERIMENT_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Experiment",
    "required": [
        "id", "alternative_id", "hypothesis_id", "question", "procedure",
        "preconditions", "approval_criterion", "state", "result",
        "evidence_ids", "result_origin", "executed_by", "created_at",
        "updated_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "alternative_id": {"type": "string", "format": "uuid"},
        "hypothesis_id": {"type": "string", "format": "uuid"},
        "question": {"type": "string", "minLength": 1, "maxLength": 2000},
        "procedure": {"type": "string", "maxLength": 10000},
        "preconditions": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
        "approval_criterion": {"type": "string", "maxLength": 2000},
        "state": {"type": "string", "enum": ["not_executed", "in_progress", "approved", "rejected", "inconclusive"]},
        "result": {"type": ["string", "null"], "maxLength": 10000},
        "evidence_ids": {"type": "array", "items": {"type": "string", "format": "uuid"}},
        "result_origin": {"type": "string", "enum": ["manual", "tool_verified", "model_suggested"]},
        "executed_by": {"type": ["string", "null"], "maxLength": 200},
        "executed_at": {"type": ["string", "null"], "format": "date-time"},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

EVIDENCE_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Evidence",
    "required": [
        "id", "type", "content", "origin", "recorded_at", "verification_method",
        "experiment_id"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "type": {"type": "string", "enum": ["text", "external_ref", "artifact"]},
        "content": {"type": "string", "maxLength": 50000},
        "origin": {"type": "string", "maxLength": 500},
        "recorded_at": {"type": "string", "format": "date-time"},
        "verification_method": {"type": ["string", "null"], "maxLength": 500},
        "experiment_id": {"type": ["string", "null"], "format": "uuid"},
        "checksum": {"type": ["string", "null"], "pattern": "^sha256:[a-f0-9]{64}$"}
    }
}

DECISION_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Decision",
    "required": [
        "id", "mission_id", "context", "alternatives_considered",
        "chosen_alternative_id", "justification", "evidence_ids",
        "revisit_conditions", "decided_at", "revision"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "mission_id": {"type": "string", "format": "uuid"},
        "context": {"type": "string", "maxLength": 5000},
        "alternatives_considered": {"type": "array", "items": {"type": "string", "format": "uuid"}},
        "chosen_alternative_id": {"type": "string", "format": "uuid"},
        "justification": {"type": "string", "minLength": 1, "maxLength": 10000},
        "evidence_ids": {"type": "array", "items": {"type": "string", "format": "uuid"}},
        "revisit_conditions": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
        "decided_at": {"type": "string", "format": "date-time"},
        "revision": {"type": "integer", "minimum": 1}
    }
}

EVENT_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Event",
    "required": [
        "id", "entity_type", "entity_id", "action_type", "timestamp",
        "origin", "summary", "revision_before", "revision_after"
    ],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "entity_type": {"type": "string", "enum": ["mission", "alternative", "hypothesis", "task", "experiment", "evidence", "decision"]},
        "entity_id": {"type": "string", "format": "uuid"},
        "action_type": {"type": "string", "enum": ["created", "updated", "state_changed", "chosen", "discarded", "branched", "decision_recorded", "retrospect_generated", "exported", "imported"]},
        "timestamp": {"type": "string", "format": "date-time"},
        "origin": {"type": "string", "enum": ["user", "system", "model", "import"]},
        "summary": {"type": "string", "maxLength": 1000},
        "revision_before": {"type": ["integer", "null"], "minimum": 1},
        "revision_after": {"type": ["integer", "null"], "minimum": 1}
    }
}

CAPSULE_MANIFEST_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "CapsuleManifest",
    "required": [
        "format_version", "exported_at", "counts", "entities"
    ],
    "additionalProperties": False,
    "properties": {
        "format_version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
        "exported_at": {"type": "string", "format": "date-time"},
        "counts": {
            "type": "object",
            "required": ["missions", "alternatives", "hypotheses", "tasks", "experiments", "evidence", "decisions", "events"],
            "additionalProperties": False,
            "properties": {
                "missions": {"type": "integer", "minimum": 0},
                "alternatives": {"type": "integer", "minimum": 0},
                "hypotheses": {"type": "integer", "minimum": 0},
                "tasks": {"type": "integer", "minimum": 0},
                "experiments": {"type": "integer", "minimum": 0},
                "evidence": {"type": "integer", "minimum": 0},
                "decisions": {"type": "integer", "minimum": 0},
                "events": {"type": "integer", "minimum": 0}
            }
        },
        "entities": {
            "type": "object",
            "required": ["missions", "alternatives", "hypotheses", "tasks", "experiments", "evidence", "decisions", "events"],
            "additionalProperties": False,
            "properties": {
                "missions": {"type": "array", "items": {"type": "object"}},
                "alternatives": {"type": "array", "items": {"type": "object"}},
                "hypotheses": {"type": "array", "items": {"type": "object"}},
                "tasks": {"type": "array", "items": {"type": "object"}},
                "experiments": {"type": "array", "items": {"type": "object"}},
                "evidence": {"type": "array", "items": {"type": "object"}},
                "decisions": {"type": "array", "items": {"type": "object"}},
                "events": {"type": "array", "items": {"type": "object"}}
            }
        },
        "retrospect_point": {"type": ["object", "null"]},
        "artifact_references": {"type": "array", "items": {"type": "object"}},
        "external_references": {"type": "array", "items": {"type": "object"}}
    }
}

ALL_SCHEMAS = {
    "mission": MISSION_SCHEMA,
    "alternative": ALTERNATIVE_SCHEMA,
    "hypothesis": HYPOTHESIS_SCHEMA,
    "task": TASK_SCHEMA,
    "experiment": EXPERIMENT_SCHEMA,
    "evidence": EVIDENCE_SCHEMA,
    "decision": DECISION_SCHEMA,
    "event": EVENT_SCHEMA,
    "capsule_manifest": CAPSULE_MANIFEST_SCHEMA,
}

ENTITY_TYPES = list(ALL_SCHEMAS.keys())