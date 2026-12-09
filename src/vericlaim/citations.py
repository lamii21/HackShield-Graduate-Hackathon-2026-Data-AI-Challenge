"""Citation validator: every citation of every arbiter statement is checked on three levels.

- Level 1 (existence): a cited ``ev-...`` id exists in the EvidenceStore.
- Level 2 (contract): a cited clause id exists in the contract.
- Level 3 (support): the cited evidence supports the sentence, i.e. at least one of its
  attribute values (amount, date, zone, coverage...) appears in the sentence text. An
  evidence without any usable value cannot support anything and fails level 3.

The check is lexical on purpose: deterministic, explainable and fast. It does not prove
that the sentence is true, only that it is anchored in the evidence it cites. A decision
with any failed check is rejected by ``arbiter.arbitrate`` (retry, then human-review
fallback) and every rejection stays in the decision and the trace.
"""

from __future__ import annotations

from typing import Any

from .schemas import (
    CitationCheck,
    CitationReport,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    PipelineError,
)


def _scalars(value: Any) -> list[str]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, float):
        return [f"{value:g}"]
    if isinstance(value, (int, str)):
        return [str(value)]
    if isinstance(value, list):
        return [s for v in value for s in _scalars(v)]
    return []  # nested dicts (e.g. extraction metadata) never count as support


def support_values(evidence: Evidence) -> list[str]:
    """Attribute values that can support a statement (the ``field`` tag is not a value).

    Args:
        evidence: One evidence of the store.

    Returns:
        Scalar attribute values rendered as text (floats with ``:g``).
    """
    return [v for key, attr in evidence.attributes.items() if key != "field" for v in _scalars(attr)]


def check_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[CitationCheck]:
    """Check every citation of every statement.

    Args:
        decision: Arbiter output to check.
        store: The EvidenceStore the arbiter received.
        clause_ids: Ids of every clause of the contract.

    Returns:
        One ``CitationCheck`` per (statement, citation); ``level_failed`` is None when it passes.
    """
    checks: list[CitationCheck] = []
    for i, s in enumerate(decision.statements):
        for c in s.citations:
            checks.append(_check_one(i, s.text, c, store, clause_ids))
    return checks


def _check_one(i: int, text: str, c: str, store: EvidenceStore, clause_ids: set[str]) -> CitationCheck:
    if not c.startswith("ev-"):
        if c in clause_ids:
            return CitationCheck(statement_index=i, citation=c)
        return CitationCheck(
            statement_index=i, citation=c, level_failed=2, message=f"L2: clause '{c}' not in contract."
        )
    ev = store.get(c)
    if ev is None:
        return CitationCheck(
            statement_index=i, citation=c, level_failed=1, message=f"L1: evidence '{c}' not in EvidenceStore."
        )
    values = support_values(ev)
    if not values:
        return CitationCheck(
            statement_index=i,
            citation=c,
            level_failed=3,
            message=f"L3: '{c}' has no value that can support text.",
        )
    if not any(v in text for v in values):
        return CitationCheck(
            statement_index=i, citation=c, level_failed=3, message=f"L3: '{c}' does not support: {text[:80]}"
        )
    return CitationCheck(statement_index=i, citation=c)


def to_errors(checks: list[CitationCheck]) -> list[PipelineError]:
    """Failed checks as ``citation_invalid`` pipeline errors."""
    return [
        PipelineError(stage="citation_validator", state=ErrorState.CITATION_INVALID, message=c.message)
        for c in checks
        if c.level_failed is not None
    ]


def validate_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[PipelineError]:
    """Failed citation checks as ``citation_invalid`` pipeline errors (empty when all pass)."""
    return to_errors(check_citations(decision, store, clause_ids))


def summarize(reports: list[CitationReport]) -> dict[str, float | int]:
    """Aggregate citation metrics over many decisions (for the eval dashboard and the report).

    Args:
        reports: ``Decision.citation_report`` of each decision (None entries are skipped).

    Returns:
        Number of citations, share passing all levels, failures per level, rejected attempts.
    """
    checks = [c for r in reports if r for c in r.checks]
    n = len(checks)
    return {
        "citations": n,
        "valid_rate": round(sum(c.level_failed is None for c in checks) / n, 4) if n else 0.0,
        "failed_l1": sum(c.level_failed == 1 for c in checks),
        "failed_l2": sum(c.level_failed == 2 for c in checks),
        "failed_l3": sum(c.level_failed == 3 for c in checks),
        "rejected_attempts": sum(r.rejected_attempts for r in reports if r),
    }
