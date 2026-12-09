"""Router: the routing rules, in one place.

Two layers, both plain code:

1. ``ROUTING_TABLE``: each arbiter rule maps to exactly one (decision, route) pair. The
   arbiter picks the rule; this table, not the arbiter's prose, fixes the outcome.
2. ``finalize``: the safety rule applied after the arbiter. A decision is never automatic
   when an upstream stage reported a failure: the proposal is kept for a human. Any
   non-automatic route without a more severe error gets the ``needs_human_review`` state.

Precedence of the arbiter rules (first match wins): R1 no policy, R2 exclusion /
uncovered peril, R3 outside the policy period, R4 missing evidence, R5 fraud review,
R6 human review, R7 covered. R0 rules are pipeline failures (invalid input, rejected
EvidenceStore, citations rejected twice).
"""

from __future__ import annotations

from dataclasses import dataclass

from .schemas import CoverageDecision, Decision, ErrorState, PipelineError, Route, dominant_state

ROUTING_TABLE: dict[str, tuple[CoverageDecision, Route]] = {
    "R0-invalid-input": ("undetermined", "human_review"),
    "R0-evidence-store-rejected": ("undetermined", "human_review"),
    "R0-citation-fallback": ("undetermined", "human_review"),
    "R1-no-policy": ("undetermined", "human_review"),
    "R2-exclusion": ("not_covered", "automatic"),
    "R2-uncovered-peril": ("not_covered", "automatic"),
    "R3-outside-period": ("not_covered", "automatic"),
    "R4-missing-evidence": ("undetermined", "human_review"),
    "R5-fraud-review": ("undetermined", "fraud_review"),
    "R6-human-review": ("undetermined", "human_review"),
    "R7-covered": ("covered", "automatic"),
}


def outcome(rule: str) -> tuple[CoverageDecision, Route]:
    """Decision and route for an arbiter rule.

    Raises:
        KeyError: For an unknown rule (a programming error, caught by the tests).
    """
    return ROUTING_TABLE[rule]


@dataclass(frozen=True)
class RoutingResult:
    """What the router did, for the trace."""

    route_before: Route
    route: Route
    downgraded: bool
    state: str


def finalize(decision: Decision, upstream: list[PipelineError]) -> tuple[Decision, RoutingResult]:
    """Merge upstream errors, apply the safety rule and set the named state.

    Args:
        decision: The validated arbiter decision (or a failure decision).
        upstream: Errors reported by intake, specialists or the EvidenceStore.

    Returns:
        The updated decision and a summary of the routing step.
    """
    route_before = decision.route
    decision.errors = upstream + decision.errors
    downgraded = decision.route == "automatic" and bool(upstream)
    if downgraded:
        decision.route = "human_review"
        decision.needs_human_review = True
        decision.explanation += (
            " Proposition a confirmer par un gestionnaire : "
            + "; ".join(f"{e.state.value} ({e.source_ref or e.stage})" for e in upstream)
            + "."
        )
    state = dominant_state(decision.errors)
    if state == "ok" and decision.route != "automatic":
        state = ErrorState.NEEDS_HUMAN_REVIEW
    decision.state = state
    return decision, RoutingResult(
        route_before=route_before,
        route=decision.route,
        downgraded=downgraded,
        state=getattr(state, "value", state),
    )
