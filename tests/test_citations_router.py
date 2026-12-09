"""3-level citation validator and routing rules."""

import inspect
import re

import pytest

from vericlaim import arbiter, citations, contract, pipeline, router
from vericlaim.contract import default_retriever
from vericlaim.schemas import Decision, ErrorState, Evidence, EvidenceStore, PipelineError, Statement


def _decision(statements, route="automatic"):
    return Decision(
        claim_id="CLM-T",
        decision="covered" if route == "automatic" else "undetermined",
        route=route,
        fraud_score=0.0,
        fraud_risk="low",
        confidence=0.9,
        needs_human_review=route != "automatic",
        explanation=" ".join(s.text for s in statements),
        statements=statements,
    )


STORE = EvidenceStore(
    claim_id="CLM-T",
    evidences=[
        Evidence(
            evidence_id="ev-pdf-amount",
            source_type="pdf",
            claim="Total 1850 EUR",
            confidence=0.9,
            attributes={"field": "estimate_amount", "amount_eur": 1850.0, "extraction": {"label": "Total"}},
        ),
        Evidence(
            evidence_id="ev-form-empty",
            source_type="form",
            claim="no value",
            confidence=0.9,
            attributes={"field": "note", "extraction": {"raw": "x"}},
        ),
    ],
)
CLAUSES = {"C-01", "C-05"}


@pytest.mark.parametrize(
    ("text", "cites", "level"),
    [
        ("Montant 1850 EUR.", ["ev-pdf-amount", "C-05"], None),
        ("Montant 1850 EUR.", ["ev-pdf-missing"], 1),
        ("Montant 1850 EUR.", ["C-99"], 2),
        ("Montant 2000 EUR.", ["ev-pdf-amount"], 3),
        ("Une phrase quelconque.", ["ev-form-empty"], 3),  # no value -> cannot support
    ],
)
def test_each_level_of_the_validator(text, cites, level):
    checks = citations.check_citations(_decision([Statement(text=text, citations=cites)]), STORE, CLAUSES)
    failed = [c.level_failed for c in checks if c.level_failed is not None]
    assert (failed[0] if failed else None) == level


def test_nested_metadata_is_not_support():
    assert citations.support_values(STORE.get("ev-pdf-amount")) == ["1850"]


def test_invalid_citations_are_zero_in_accepted_decisions(results):
    reports = [r["decision"].citation_report for r in results.values()]
    summary = citations.summarize(reports)
    assert summary["citations"] > 0 and summary["valid_rate"] == 1.0
    assert summary["failed_l1"] == summary["failed_l2"] == summary["failed_l3"] == 0


def test_rejection_stays_visible_in_decision_and_trace(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()

    def unsupported(s, clauses):
        return _decision(
            [Statement(text="Montant de 99999 EUR.", citations=["ev-pdf-repair-estimate-amount"])]
        )

    clauses = contract.retrieve(store, retriever)
    decision, rejected, attempts = arbiter.arbitrate(store, clauses, retriever.ids(), generator=unsupported)
    assert decision.rule == "R0-citation-fallback" and decision.state == ErrorState.CITATION_INVALID
    assert decision.citations == [] and decision.route == "human_review"
    assert len(rejected) == attempts == 2 and all("L3" in e.message for e in rejected)
    assert decision.errors == rejected


def test_every_arbiter_rule_has_a_route():
    src = inspect.getsource(arbiter) + inspect.getsource(pipeline)
    used = set(re.findall(r'"(R\d-[a-z-]+)"', src))
    assert used and used <= set(router.ROUTING_TABLE)


def test_routing_table_matches_the_contract_logic():
    assert router.outcome("R2-exclusion") == ("not_covered", "automatic")  # C-02
    assert router.outcome("R4-missing-evidence") == ("undetermined", "human_review")  # C-03
    assert router.outcome("R5-fraud-review") == ("undetermined", "fraud_review")  # C-04, never "fraud"
    assert router.outcome("R7-covered") == ("covered", "automatic")  # C-01 + C-05
    assert all(d != "covered" or r == "automatic" for d, r in router.ROUTING_TABLE.values())


def test_safety_rule_downgrades_automatic_decision_after_upstream_error():
    d = _decision([Statement(text="Montant 1850 EUR.", citations=["ev-pdf-amount"])])
    err = PipelineError(
        stage="image_agent", state=ErrorState.LOW_QUALITY, message="blurry", source_ref="a.jpg"
    )
    out, info = router.finalize(d, [err])
    assert info.downgraded and info.route_before == "automatic" and out.route == "human_review"
    assert out.needs_human_review and out.state == ErrorState.LOW_QUALITY
    assert "low_quality (a.jpg)" in out.explanation


def test_non_automatic_route_without_error_is_needs_human_review():
    d = _decision([Statement(text="x", citations=["C-01"])], route="fraud_review")
    out, info = router.finalize(d, [])
    assert not info.downgraded and out.route == "fraud_review"
    assert out.state == ErrorState.NEEDS_HUMAN_REVIEW


def test_clean_automatic_decision_stays_ok():
    out, info = router.finalize(_decision([Statement(text="x", citations=["C-01"])]), [])
    assert out.route == "automatic" and out.state == "ok" and info.state == "ok"


def test_zone_mismatch_is_a_minor_cross_modal_conflict():
    """D-15: the zone signal makes the claim ambiguous (human review), never inconsistent alone."""
    from vericlaim import consistency
    from vericlaim.schemas import FraudBlock, FraudSignal

    sig = FraudSignal(code="zone_mismatch", weight=0.3, reason="zone", evidence_ids=["ev-form-description"])
    store = EvidenceStore(claim_id="CLM-T", fraud=FraudBlock.from_signals([sig], 0.3, "noisy-or-v1"))
    block = consistency.audit(store)
    assert block.status == "ambiguous"
    assert [(i.code, i.severity) for i in block.details] == [("zone_mismatch", "minor")]


def test_fraud_review_sentence_states_cited_evidence_values(results):
    """R5 cites conflict evidence whose raw value is not in the conflict text (e.g. an estimate zone):
    the sentence must state that value, otherwise the validator rejects it and the claim falls back."""
    from vericlaim.schemas import ConsistencyBlock, ConsistencyIssue

    base = results["CLM-SYN-001"]["evidence_store"]
    zone = Evidence(
        evidence_id="ev-pdf-test-estimate-zone",
        source_type="pdf",
        claim="Zone du devis : hayon",
        confidence=0.9,
        attributes={"field": "estimate_zone", "zone": "hayon"},
    )
    store = base.model_copy(deep=True)
    store.evidences.append(zone)
    store.consistency = ConsistencyBlock(
        status="inconsistent",
        details=[
            ConsistencyIssue(
                code="zone_mismatch",
                severity="material",
                description="choc declare a l'avant, devis portant sur la zone rear",
                evidence_ids=[zone.evidence_id],
            )
        ],
    )
    retriever = default_retriever()
    decision, rejected, _ = arbiter.arbitrate(store, contract.retrieve(store, retriever), retriever.ids())
    assert decision.rule == "R5-fraud-review" and not rejected
    assert "ev-pdf-test-estimate-zone : hayon" in decision.statements[-1].text


PRECISE_STORE = EvidenceStore(
    claim_id="CLM-T",
    evidences=[
        Evidence(
            evidence_id="ev-pdf-amount",
            source_type="pdf",
            claim="Total 1850 EUR, devis DEV-001",
            confidence=0.9,
            attributes={"field": "estimate_amount", "amount_eur": 1850.0, "reference": "DEV-001"},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            claim="collision",
            confidence=1.0,
            attributes={"field": "incident_type", "incident_type": "collision"},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="form",
            claim="POL-1 covers collision_damage",
            confidence=1.0,
            attributes={"field": "policy_coverage", "policy_id": "POL-1", "coverage": ["collision_damage"]},
        ),
    ],
)


@pytest.mark.parametrize(
    ("text", "cite", "ok"),
    [
        ("Devis de 1850 EUR.", "ev-pdf-amount", True),
        ("Devis DEV-001 recu.", "ev-pdf-amount", False),  # reference is metadata, not the amount
        ("Devis de 18500 EUR.", "ev-pdf-amount", False),  # 1850 inside a longer number
        ("Devis de 1850,50 EUR.", "ev-pdf-amount", False),  # 1850 followed by decimals
        ("Garantie collision_damage.", "ev-form-incident-type", False),  # collision inside a word
        ("Sinistre collision.", "ev-form-incident-type", True),
        ("Police POL-1 active.", "ev-policy-coverage", False),  # policy id is not the coverage
        ("Police couvrant collision_damage.", "ev-policy-coverage", True),
    ],
)
def test_level_3_requires_the_precise_value_as_a_whole_token(text, cite, ok):
    checks = citations.check_citations(
        _decision([Statement(text=text, citations=[cite])]), PRECISE_STORE, set()
    )
    assert (checks[0].level_failed is None) is ok, checks[0].message


def test_level_2_rejects_a_contract_clause_that_was_not_retrieved():
    d = _decision([Statement(text="Franchise.", citations=["C-05"])])
    assert citations.check_citations(d, STORE, {"C-01", "C-05"})[0].level_failed is None
    check = citations.check_citations(d, STORE, {"C-01", "C-05"}, retrieved={"C-01"})[0]
    assert check.level_failed == 2 and "not retrieved" in check.message
    check = citations.check_citations(d, STORE, {"C-01"}, retrieved={"C-01"})[0]
    assert check.level_failed == 2 and "not in contract" in check.message


def test_arbiter_rejects_a_clause_it_was_not_given(results):
    """The arbiter only sees the retrieved clauses: citing another contract clause is rejected."""
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()
    given = [c for c in contract.retrieve(store, retriever) if c.clause.clause_id != "C-02"]

    def cites_unseen(s, clauses):
        d = arbiter.decide(s, clauses)
        d.statements[0].citations.append("C-02")
        return d

    decision, rejected, _ = arbiter.arbitrate(store, given, retriever.ids(), generator=cites_unseen)
    assert any("C-02" in e.message and "not retrieved" in e.message for e in rejected)
    assert decision.rule == "R0-citation-fallback"


def test_empty_or_blank_value_never_supports_a_sentence():
    assert citations.mentions("Une phrase quelconque.", "") is False
    assert citations.mentions("Une phrase quelconque.", "   ") is False
    blank = Evidence(
        evidence_id="ev-form-incident-type",
        source_type="form",
        claim="incident type left empty",
        confidence=0.9,
        attributes={"field": "incident_type", "incident_type": "", "declared_zones": [" ", "front"]},
    )
    assert citations.precise_values(blank) == []
    assert citations.support_values(blank) == ["front"]
    store = EvidenceStore(claim_id="CLM-T", evidences=[blank])
    checks = citations.check_citations(
        _decision([Statement(text="Le sinistre est déclaré.", citations=["ev-form-incident-type"])]),
        store,
        set(),
    )
    assert checks[0].level_failed == 3
