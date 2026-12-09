"""Degraded cases: missing document, unreadable file, contradictions, invalid input."""

import pytest

from vericlaim import pipeline
from vericlaim.eval.perturbations import PERTURBATIONS


@pytest.mark.parametrize("name", sorted(PERTURBATIONS))
def test_perturbation_behaviour(synthetic, tmp_path, name):
    rec, exp = PERTURBATIONS[name](synthetic["CLM-SYN-001"], tmp_path)
    res = pipeline.process(rec)
    d = res["decision"]
    assert d.route == exp["route"]
    assert d.decision == exp["decision"]
    if "citations" in exp:
        assert set(exp["citations"]) <= set(d.citations)
    if "error_state" in exp:
        assert exp["error_state"] in {e.state.value for e in d.errors}
    # The pipeline always produces an observable trace, even on failure.
    assert res["trace"]["stages"]
