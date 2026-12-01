"""
AI Adapter interface for Charles NEXO.
Version 1.0.0 - Preparation release.
This is a preparatory interface; real implementation will use NVIDIA Nemotron.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from uuid import UUID


@dataclass
class AlternativeProposal:
    title: str
    proposal: str
    assumptions: List[str]
    risks: List[str]
    expected_benefits: List[str]


@dataclass
class ExperimentSuggestion:
    question: str
    procedure: str
    preconditions: List[str]
    approval_criterion: str


@dataclass
class HypothesisSuggestion:
    text: str
    classification: str  # hypothesis, estimate, observation
    validation_condition: str


@dataclass
class ComparisonResult:
    alternative_id: str
    differences: List[str]
    tradeoffs: List[str]


@dataclass
class RetrospectSummary:
    summary: str
    key_insights: List[str]
    next_steps: List[str]


class AIAdapter(ABC):
    """Abstract interface for AI operations. Real implementation uses NVIDIA Nemotron."""

    @abstractmethod
    def propose_alternatives(
        self,
        mission_objective: str,
        mission_constraints: List[str],
        existing_alternatives: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> List[AlternativeProposal]:
        """Generate alternative proposals for a mission."""
        pass

    @abstractmethod
    def identify_assumptions(
        self,
        alternative_proposal: str,
        context: Optional[Dict[str, Any]] = None
    ) -> List[str]:
        """Identify implicit assumptions in a proposal."""
        pass

    @abstractmethod
    def suggest_experiments(
        self,
        alternative_proposal: str,
        hypotheses: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> List[ExperimentSuggestion]:
        """Suggest experiments to test hypotheses."""
        pass

    @abstractmethod
    def compare_alternatives(
        self,
        alternatives: List[Dict[str, Any]],
        criteria: Optional[List[str]] = None
    ) -> List[ComparisonResult]:
        """Compare alternatives and highlight tradeoffs."""
        pass

    @abstractmethod
    def generate_retrospect(
        self,
        mission_data: Dict[str, Any],
        alternatives_data: List[Dict[str, Any]],
        decisions_data: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> RetrospectSummary:
        """Generate a human-readable retrospect summary."""
        pass

    @abstractmethod
    def suggest_decision_review(
        self,
        decision_context: str,
        alternatives_considered: List[Dict[str, Any]],
        new_information: Optional[str] = None
    ) -> Dict[str, Any]:
        """Suggest whether a decision should be revisited."""
        pass


class MockAIAdapter(AIAdapter):
    """
    Mock adapter for testing and preparation.
    Clearly identified as non-production.
    """

    def __init__(self):
        self.call_log: List[Dict[str, Any]] = []

    def _log_call(self, method: str, **kwargs):
        self.call_log.append({"method": method, "args": kwargs})

    def propose_alternatives(
        self,
        mission_objective: str,
        mission_constraints: List[str],
        existing_alternatives: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> List[AlternativeProposal]:
        self._log_call("propose_alternatives", objective=mission_objective)
        return [
            AlternativeProposal(
                title="Alternative A: Direct Approach",
                proposal="Implement the most straightforward solution addressing the core objective directly.",
                assumptions=["Team has required expertise", "Dependencies are available"],
                risks=["May miss edge cases", "Technical debt if requirements change"],
                expected_benefits=["Fastest to implement", "Clear scope"]
            ),
            AlternativeProposal(
                title="Alternative B: Modular Framework",
                proposal="Build a flexible framework that can accommodate future variations.",
                assumptions=["Requirements will evolve", "Team can maintain abstraction layers"],
                risks=["Over-engineering", "Longer initial delivery"],
                expected_benefits=["Extensible", "Reduces future rework"]
            )
        ]

    def identify_assumptions(
        self,
        alternative_proposal: str,
        context: Optional[Dict[str, Any]] = None
    ) -> List[str]:
        self._log_call("identify_assumptions", proposal_len=len(alternative_proposal))
        return [
            "Stakeholders agree on success criteria",
            "Technical stack supports the approach",
            "Timeline allows for validation cycles"
        ]

    def suggest_experiments(
        self,
        alternative_proposal: str,
        hypotheses: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> List[ExperimentSuggestion]:
        self._log_call("suggest_experiments", hypothesis_count=len(hypotheses))
        suggestions = []
        for hyp in hypotheses:
            suggestions.append(ExperimentSuggestion(
                question=f"Does {hyp.get('text', 'the hypothesis')} hold under load?",
                procedure="Run benchmark test with 10x expected load for 1 hour",
                preconditions=["Test environment provisioned", "Monitoring configured"],
                approval_criterion="Latency < 200ms at 95th percentile"
            ))
        return suggestions

    def compare_alternatives(
        self,
        alternatives: List[Dict[str, Any]],
        criteria: Optional[List[str]] = None
    ) -> List[ComparisonResult]:
        self._log_call("compare_alternatives", count=len(alternatives))
        results = []
        for alt in alternatives:
            results.append(ComparisonResult(
                alternative_id=alt.get('id', ''),
                differences=[f"Approach: {alt.get('title', 'Unknown')}"],
                tradeoffs=["Speed vs flexibility", "Simplicity vs extensibility"]
            ))
        return results

    def generate_retrospect(
        self,
        mission_data: Dict[str, Any],
        alternatives_data: List[Dict[str, Any]],
        decisions_data: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> RetrospectSummary:
        self._log_call("generate_retrospect", mission=mission_data.get('title'))
        return RetrospectSummary(
            summary=f"Mission '{mission_data.get('title', 'Unknown')}' explored {len(alternatives_data)} alternatives.",
            key_insights=[
                "Multiple viable paths identified",
                "Key risks documented for chosen path",
                "Experiments defined for critical hypotheses"
            ],
            next_steps=[
                "Execute approved experiments",
                "Review decision at next milestone",
                "Update stakeholders on progress"
            ]
        )

    def suggest_decision_review(
        self,
        decision_context: str,
        alternatives_considered: List[Dict[str, Any]],
        new_information: Optional[str] = None
    ) -> Dict[str, Any]:
        self._log_call("suggest_decision_review", new_info=bool(new_information))
        return {
            "should_review": bool(new_information),
            "reason": "New information available" if new_information else "No new information",
            "suggested_actions": ["Review assumptions", "Re-run key experiments"] if new_information else []
        }


def create_ai_adapter(config: Optional[Dict[str, Any]] = None) -> AIAdapter:
    """
    Factory function to create AI adapter.
    In production, this will return a NemotronClientAdapter.
    In preparation/testing, returns MockAIAdapter.
    """
    if config and config.get("use_mock", True):
        return MockAIAdapter()
    raise NotImplementedError("NemotronClientAdapter not yet implemented - preparation phase")