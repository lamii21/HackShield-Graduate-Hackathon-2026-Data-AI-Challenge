"""Fraud score: noisy-OR of prior weights, floored for material contradictions (D-19)."""

from vericlaim import config, fraud
from vericlaim.schemas import FraudSignal


def _sig(code: str, weight: float, material: bool) -> FraudSignal:
    return FraudSignal(code=code, weight=weight, reason="test", evidence_ids=["ev-test"], material=material)


def test_minor_signals_combine_by_noisy_or():
    assert fraud.score([_sig("a", 0.15, False), _sig("b", 0.10, False)]) == round(1 - 0.85 * 0.90, 4)
    assert fraud.risk_level(fraud.score([_sig("a", 0.15, False)])) == "low"


def test_a_material_contradiction_is_always_high_risk():
    one = fraud.score([_sig("amount_mismatch", 0.30, True)])
    assert one == config.FRAUD_HIGH_MIN and fraud.risk_level(one) == "high"
    many = fraud.score([_sig("a", 0.35, True), _sig("b", 0.35, True), _sig("c", 0.30, True)])
    assert many == round(1 - 0.65 * 0.65 * 0.70, 4)  # above the floor: ranking kept


def test_contributions_follow_the_floored_score():
    signals = fraud.with_contributions([_sig("m", 0.30, True), _sig("n", 0.10, False)])
    by_code = {s.code: s.contribution for s in signals}
    assert by_code["n"] == 0.0  # the floor already covers it
    assert by_code["m"] == round(config.FRAUD_HIGH_MIN - 0.10, 4)
