"""The 4 cases required by EVALUATOR_GUIDE.md / RESULTS_EXPECTATIONS.md."""

import json

import pytest

from vericlaim import config

EXPECTED = {
    e["claim_id"]: e
    for e in json.loads((config.SYNTHETIC_DIR / "expected-results.json").read_text(encoding="utf-8"))
}


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_expected_outcome(results, claim_id):
    d = results[claim_id]["decision"]
    exp = EXPECTED[claim_id]
    assert d.decision == exp["coverage_decision"]
    assert d.route == exp["route"]
    assert d.fraud_risk == exp["fraud_risk"]
    assert set(exp["required_citations"]) <= set(d.citations)


def test_case_001_deductible_applied(results):
    assert results["CLM-SYN-001"]["decision"].eligible_amount_eur == 1550


def test_case_003_is_never_an_accusation(results):
    d = results["CLM-SYN-003"]["decision"]
    assert "preuve de fraude" in d.explanation  # "un signal n'est pas une preuve de fraude"
    assert "fraud" not in (d.letter or "").lower()


def test_every_decision_has_citations(results):
    for r in results.values():
        assert r["decision"].citations, r["decision"].claim_id
