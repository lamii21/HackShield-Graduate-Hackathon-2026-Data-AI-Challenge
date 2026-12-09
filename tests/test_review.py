"""Review portal: queue, reviewer outcome recorded in the trace, input rules."""

from datetime import datetime, timezone

import pytest

from vericlaim import review

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def traces(results):
    return {cid: r["trace"] for cid, r in results.items()}


def test_queue_holds_only_claims_routed_to_a_human(traces):
    q = review.queue(traces)
    assert [t.claim_id for t in q] == ["CLM-SYN-003", "CLM-SYN-002"]  # fraud review first


def test_review_is_recorded_in_decision_and_trace(traces, tmp_path):
    t = review.record(
        traces["CLM-SYN-002"], "gestionnaire-1", "request_documents", "undetermined", "devis ?", NOW
    )
    assert t.decision.review.action == "request_documents"
    stage = t.stages[-1]
    assert stage.stage == "human_review" and stage.details["proposed_route"] == "human_review"
    assert stage.details["reviewer"] == "gestionnaire-1"
    assert traces["CLM-SYN-002"].decision.review is None  # original trace untouched
    path = review.save(t, tmp_path)
    loaded = review.load_traces(tmp_path)
    assert path.is_file() and loaded["CLM-SYN-002"].decision.review.comment == "devis ?"
    assert review.queue(loaded) == []


def test_override_requires_a_comment(traces):
    with pytest.raises(review.ReviewError, match="comment"):
        review.record(traces["CLM-SYN-003"], "g", "override", "covered", "", NOW)
    t = review.record(traces["CLM-SYN-003"], "g", "override", "covered", "facture du garage verifiee", NOW)
    assert t.decision.review.final_decision == "covered"
    assert t.decision.decision == "undetermined"  # the system's proposal stays visible


def test_confirm_keeps_the_proposal(traces):
    with pytest.raises(review.ReviewError, match="override"):
        review.record(traces["CLM-SYN-002"], "g", "confirm", "covered", "", NOW)


def test_automatic_decisions_are_not_reviewable(traces):
    with pytest.raises(review.ReviewError, match="not waiting"):
        review.record(traces["CLM-SYN-001"], "g", "confirm", "covered", "", NOW)


def test_reviewer_must_be_identified(traces):
    with pytest.raises(review.ReviewError, match="identified"):
        review.record(traces["CLM-SYN-002"], " ", "request_documents", "undetermined", "", NOW)
