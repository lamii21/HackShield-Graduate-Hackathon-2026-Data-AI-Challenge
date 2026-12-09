"""Citation validator: every citation of every arbiter statement is checked on three levels.

- Level 1 (existence): a cited ``ev-...`` id exists in the EvidenceStore.
- Level 2 (contract): a cited clause id exists in the contract **and** was retrieved for this
  claim; the arbiter only sees the retrieved clauses, so citing any other clause is an error.
- Level 3 (support): the cited evidence supports the sentence, i.e. the **precise value** of
  the evidence appears in the sentence as a whole token. The precise value is the attribute
  that the evidence is about (``PRECISE_KEYS``: the amount of an amount, the dates of a
  period, the coverage list of a policy...), not metadata such as a policy id, an estimate
  reference or the image backend. "1850" does not match "18500", "collision" does not match
  "collision_damage". An evidence without such a value cannot support anything and fails
  level 3.

The check is lexical on purpose: deterministic, explainable and fast. It does not prove
that the sentence is true, only that it is anchored in the evidence it cites. A decision
with any failed check is rejected by ``arbiter.arbitrate`` (retry, then human-review
fallback) and every rejection stays in the decision and the trace.
"""

from __future__ import annotations

import re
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
    if isinstance(value, str):
        # An empty or blank value would match any sentence (see ``mentions``): it supports nothing.
        return [value] if value.strip() else []
    if isinstance(value, int):
        return [str(value)]
    if isinstance(value, list):
        return [s for v in value for s in _scalars(v)]
    return []  # nested dicts (e.g. extraction metadata) never count as support


# Attributes holding the value an evidence is about, per ``field``. Anything else (policy id,
# estimate reference, extraction metadata, image backend, hashes used only for matching) is
# context and cannot anchor a sentence on its own.
PRECISE_KEYS: dict[str, tuple[str, ...]] = {
    "incident_date": ("incident_date",),
    "incident_type": ("incident_type",),
    "incident_description": ("declared_severity", "declared_zone", "declared_zones", "description"),
    "declared_amount": ("amount_eur",),
    "declared_at": ("declared_at", "report_delay_days"),
    "policy_coverage": ("coverage",),
    "policy_deductible": ("deductible_eur",),
    "policy_period": ("effective_from", "effective_to"),
    "estimate_amount": ("amount_eur",),
    "estimate_date": ("estimate_date",),
    "estimate_zone": ("zone",),
    "damage": ("severity", "declared_view"),
    "image_duplicate": ("pixel_sha", "matched_claim_id", "matched_incident_date"),
}


def precise_values(evidence: Evidence) -> list[str]:
    """Values that can anchor a sentence: the attributes listed in ``PRECISE_KEYS`` for the
    evidence's ``field``; for a field not listed there, every scalar value (``support_values``).

    Args:
        evidence: One evidence of the store.
    """
    keys = PRECISE_KEYS.get(str(evidence.attributes.get("field")))
    if keys is None:
        return support_values(evidence)
    return [v for k in keys for v in _scalars(evidence.attributes.get(k))]


def mentions(text: str, value: str) -> bool:
    """True when ``value`` appears in ``text`` as a whole token (not inside a longer word or number).

    An empty or whitespace-only ``value`` never matches.
    """
    if not value.strip():
        return False
    return re.search(rf"(?<!\w){re.escape(value)}(?!\w|[.,]\d)", text) is not None


def support_values(evidence: Evidence) -> list[str]:
    """Attribute values that can support a statement (the ``field`` tag is not a value).

    Args:
        evidence: One evidence of the store.

    Returns:
        Scalar attribute values rendered as text (floats with ``:g``).
    """
    return [v for key, attr in evidence.attributes.items() if key != "field" for v in _scalars(attr)]


def check_citations(
    decision: Decision, store: EvidenceStore, clause_ids: set[str], retrieved: set[str] | None = None
) -> list[CitationCheck]:
    """Check every citation of every statement.

    Args:
        decision: Arbiter output to check.
        store: The EvidenceStore the arbiter received.
        clause_ids: Ids of every clause of the contract.
        retrieved: Ids of the clauses retrieved for this claim (what the arbiter saw). None
            only checks that the clause exists in the contract.

    Returns:
        One ``CitationCheck`` per (statement, citation); ``level_failed`` is None when it passes.
    """
    checks: list[CitationCheck] = []
    for i, s in enumerate(decision.statements):
        for c in s.citations:
            checks.append(_check_one(i, s.text, c, store, clause_ids, retrieved))
    return checks


def _check_one(
    i: int, text: str, c: str, store: EvidenceStore, clause_ids: set[str], retrieved: set[str] | None
) -> CitationCheck:
    if not c.startswith("ev-"):
        if c not in clause_ids:
            return CitationCheck(
                statement_index=i, citation=c, level_failed=2, message=f"L2: clause '{c}' not in contract."
            )
        if retrieved is not None and c not in retrieved:
            return CitationCheck(
                statement_index=i,
                citation=c,
                level_failed=2,
                message=f"L2: clause '{c}' was not retrieved for this claim.",
            )
        return CitationCheck(statement_index=i, citation=c)
    ev = store.get(c)
    if ev is None:
        return CitationCheck(
            statement_index=i, citation=c, level_failed=1, message=f"L1: evidence '{c}' not in EvidenceStore."
        )
    values = precise_values(ev)
    if not values:
        return CitationCheck(
            statement_index=i,
            citation=c,
            level_failed=3,
            message=f"L3: '{c}' has no value that can support text.",
        )
    if not any(mentions(text, v) for v in values):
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


def validate_citations(
    decision: Decision, store: EvidenceStore, clause_ids: set[str], retrieved: set[str] | None = None
) -> list[PipelineError]:
    """Failed citation checks as ``citation_invalid`` pipeline errors (empty when all pass)."""
    return to_errors(check_citations(decision, store, clause_ids, retrieved))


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
