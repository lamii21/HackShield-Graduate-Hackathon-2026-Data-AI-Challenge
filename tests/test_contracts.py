"""Data contracts between stages: blind arbiter signature, schema-error handling, structured
fraud and consistency blocks, decision rule and state, traces and determinism."""

import typing

import pytest
from pydantic import ValidationError

from vericlaim import arbiter, contract, fraud, pipeline
from vericlaim.contract import default_retriever
from vericlaim.schemas import Decision, EvidenceStore, RetrievedClause, Statement

EXPECTED_RULE_STATE = {
    "CLM-SYN-001": ("R7-covered", "ok"),
    "CLM-SYN-002": ("R4-missing-evidence", "needs_human_review"),
    "CLM-SYN-003": ("R5-fraud-review", "needs_human_review"),
    "CLM-SYN-004": ("R2-exclusion", "ok"),
}


def test_arbiter_signature_is_blind():
    """Structural guarantee: the arbiter can only receive the EvidenceStore and retrieved clauses."""
    hints = typing.get_type_hints(arbiter.decide)
    assert hints == {"store": EvidenceStore, "clauses": list[RetrievedClause], "return": Decision}


def test_trace_shows_arbiter_read_no_raw_file(results):
    for cid, r in results.items():
        stage = next(s for s in r["trace"].stages if s.stage == "arbiter")
        assert stage.input_refs[0] == "evidence_store", cid
        assert all(ref.startswith("clause:C-") for ref in stage.input_refs[1:]), cid


def test_malformed_arbiter_output_is_rejected_then_falls_back(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()

    def malformed(s, clauses):  # building the Statement raises: "not-an-id" is not a valid citation
        return Decision(
            claim_id=s.claim_id,
            decision="covered",
            route="automatic",
            fraud_score=0.0,
            fraud_risk="low",
            confidence=0.9,
            needs_human_review=False,
            explanation="x",
            statements=[Statement(text="Couvert.", citations=["not-an-id"])],
        )

    decision, rejected, attempts = arbiter.arbitrate(
        store, contract.retrieve(store, retriever), retriever.ids(), generator=malformed
    )
    assert attempts == 2 and len(rejected) == 2
    assert all(e.message.startswith("schema:") for e in rejected)
    assert decision.rule == "R0-citation-fallback" and decision.state.value == "citation_invalid"
    assert decision.route == "human_review" and decision.needs_human_review


def test_arbiter_recovers_after_one_rejected_attempt(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()
    calls = {"n": 0}

    def flaky(s, clauses):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LookupError("simulated missing clause")
        return arbiter.decide(s, clauses)

    decision, rejected, attempts = arbiter.arbitrate(
        store, contract.retrieve(store, retriever), retriever.ids(), generator=flaky
    )
    assert attempts == 2 and len(rejected) == 1
    assert decision.rule == "R7-covered"
    assert decision.citation_report.rejected_attempts == 1
    assert decision.citation_report.valid_rate == 1.0


def test_statement_rejects_malformed_citation():
    with pytest.raises(ValidationError):
        Statement(text="x", citations=["EV-UPPER"])
    with pytest.raises(ValidationError):
        Statement(text="x", citations=[])


def test_fraud_block_text_and_details_agree(results):
    for cid, r in results.items():
        block, store = r["evidence_store"].fraud, r["evidence_store"]
        assert block.signals == [f"{s.code}: {s.reason}" for s in block.details], cid
        assert block.score == fraud.score(block.details), cid
        for s in block.details:
            assert set(s.evidence_ids) <= store.ids(), (cid, s.code)
            assert 0 <= s.contribution <= block.score, (cid, s.code)


def test_consistency_status_follows_structured_issues(results):
    for cid, r in results.items():
        c, store = r["evidence_store"].consistency, r["evidence_store"]
        material = any(i.severity == "material" for i in c.details)
        assert (c.status == "inconsistent") == material, cid
        assert (c.status == "consistent") == (not c.details), cid
        assert len(c.issues) == len(c.details), cid
        for i in c.details:
            assert set(i.evidence_ids) <= store.ids(), (cid, i.code)


def test_every_evidence_has_a_field_and_an_official_style_id(results):
    prefixes = ("ev-form-", "ev-policy-", "ev-pdf-", "ev-image-")
    for cid, r in results.items():
        for e in r["evidence_store"].evidences:
            assert e.attributes.get("field"), (cid, e.evidence_id)
            assert e.evidence_id.startswith(prefixes), (cid, e.evidence_id)


@pytest.mark.parametrize("claim_id", sorted(EXPECTED_RULE_STATE))
def test_decision_rule_and_named_state(results, claim_id):
    d = results[claim_id]["decision"]
    rule, state = EXPECTED_RULE_STATE[claim_id]
    assert d.rule == rule
    assert getattr(d.state, "value", d.state) == state
    assert d.citation_report is not None and d.citation_report.valid_rate == 1.0


def test_trace_records_every_stage(results):
    trace = results["CLM-SYN-001"]["trace"]
    assert [s.stage for s in trace.stages] == [
        "intake",
        "form_agent",
        "document_agent",
        "image_agent",
        "evidence_store",
        "fraud_aggregator",
        "consistency_auditor",
        "contract_reasoner",
        "arbiter",
        "routing",
        "letter_writer",
    ]
    assert trace.total_ms > 0 and trace.decision == results["CLM-SYN-001"]["decision"]
    assert trace.config["fraud_method"] == fraud.METHOD


def test_pipeline_is_deterministic(synthetic):
    """Same input, same decision and same EvidenceStore (timings and run ids excluded)."""
    first, second = pipeline.process(synthetic["CLM-SYN-003"]), pipeline.process(synthetic["CLM-SYN-003"])
    assert first["decision"].model_dump() == second["decision"].model_dump()
    assert first["evidence_store"].model_dump() == second["evidence_store"].model_dump()
