"""Human in the loop: review queue and reviewer decisions recorded in the claim trace.

Claims routed to ``human_review`` or ``fraud_review`` wait in a queue. A reviewer
confirms the proposal, overrides it (a comment is mandatory) or requests documents.
The outcome is written into the decision (``Decision.review``) and appended to the
trace as a ``human_review`` stage, so the final record shows what the system proposed,
what the human decided and why. Reviewed traces are saved under ``results/reviews/``
(gitignored), never over the pipeline's own traces.

A fraud review never ends in an automatic "fraud" label: the reviewer's final decision
is still ``covered``, ``not_covered`` or ``undetermined`` (C-04).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .schemas import ClaimTrace, CoverageDecision, HumanReview, StageTrace

REVIEW_ROUTES = {"human_review", "fraud_review"}


class ReviewError(ValueError):
    """The reviewer's input is inconsistent with the action chosen."""


def needs_review(trace: ClaimTrace) -> bool:
    """Whether the claim is waiting for a reviewer."""
    d = trace.decision
    return d is not None and d.route in REVIEW_ROUTES and d.review is None


def load_traces(*dirs: Path) -> dict[str, ClaimTrace]:
    """Read every ``<claim_id>.json`` trace; later directories override earlier ones.

    Args:
        *dirs: Trace directories, e.g. ``results/traces`` then ``results/reviews``.

    Returns:
        Traces by claim id. Unreadable files are skipped.
    """
    out: dict[str, ClaimTrace] = {}
    for d in dirs:
        for p in sorted(Path(d).glob("*.json")) if Path(d).is_dir() else []:
            try:
                t = ClaimTrace.model_validate(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                continue
            out[t.claim_id] = t
    return out


def queue(traces: dict[str, ClaimTrace]) -> list[ClaimTrace]:
    """Claims waiting for a reviewer, fraud reviews first, then by claim id."""
    waiting = [t for t in traces.values() if needs_review(t)]
    return sorted(waiting, key=lambda t: (t.decision.route != "fraud_review", t.claim_id))


def record(
    trace: ClaimTrace,
    reviewer: str,
    action: str,
    final_decision: CoverageDecision,
    comment: str = "",
    now: datetime | None = None,
) -> ClaimTrace:
    """Record a reviewer's outcome in a copy of the trace.

    Args:
        trace: Trace of a claim waiting for review.
        reviewer: Reviewer name or id.
        action: ``confirm``, ``override`` or ``request_documents``.
        final_decision: Decision after review.
        comment: Mandatory for an override.
        now: Review time (UTC now when None), injectable for tests.

    Returns:
        A new trace whose decision carries the review and which ends with a ``human_review`` stage.

    Raises:
        ReviewError: If the claim is not waiting for review or the input is inconsistent.
    """
    if not needs_review(trace):
        raise ReviewError(f"{trace.claim_id} is not waiting for a review.")
    if not reviewer.strip():
        raise ReviewError("The reviewer must be identified.")
    proposed = trace.decision.decision
    if action == "confirm" and final_decision != proposed:
        raise ReviewError(f"'confirm' keeps the proposal ({proposed}); use 'override' to change it.")
    if action == "override" and not comment.strip():
        raise ReviewError("An override needs a comment explaining why.")
    if action == "request_documents" and final_decision != "undetermined":
        raise ReviewError("While documents are requested the decision stays 'undetermined'.")

    review = HumanReview(
        reviewer=reviewer.strip(),
        action=action,
        final_decision=final_decision,
        comment=comment.strip(),
        reviewed_at=now or datetime.now(timezone.utc),
    )
    out = trace.model_copy(deep=True)
    out.decision.review = review
    out.stages.append(
        StageTrace(
            stage="human_review",
            status="ok",
            input_refs=["decision"],
            details={
                "proposed_decision": proposed,
                "proposed_route": trace.decision.route,
                "rule": trace.decision.rule,
                **review.model_dump(mode="json"),
            },
        )
    )
    return out


def save(trace: ClaimTrace, out_dir: Path = config.REVIEWS_DIR) -> Path:
    """Write a reviewed trace to ``out_dir/<claim_id>.json`` and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{trace.claim_id}.json"
    path.write_text(trace.model_dump_json(indent=2), encoding="utf-8")
    return path
