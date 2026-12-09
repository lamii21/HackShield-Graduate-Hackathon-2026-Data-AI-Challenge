"""Error analysis: categories are computed from the evaluated cases; examples carry their trace."""

import pytest

from vericlaim import config
from vericlaim.eval import error_analysis as ea


def _row(cid, exp_route, route, ok):
    return {"claim_id": cid, "expected_route": exp_route, "route": route, "outcome_ok": ok}


ROWS = [
    _row("C1", "automatic", "automatic", True),
    _row("C2", "automatic", "automatic", True),
    _row("C3", "automatic", "automatic", True),
    _row("C4", "fraud_review", "automatic", False),
    _row("C5", "human_review", "fraud_review", False),
    _row("C6", "automatic", "human_review", False),
]


def test_categories():
    cats = {k: [r["claim_id"] for r in v] for k, v in ea.categorise(ROWS).items()}
    assert cats["correct"] == ["C1", "C2"]  # capped per expected route
    assert cats["wrong_automatic"] == ["C4"]
    assert cats["fraud_false_negative"] == ["C4"]
    assert cats["fraud_false_positive"] == ["C5"]
    assert cats["safe_failure"] == ["C5", "C6"]


@pytest.mark.skipif(
    not (config.GENERATED_DIR / "test" / "labels.json").is_file()
    or not (ea.EVAL_DIR / "test-cases.json").is_file(),
    reason="run `make eval` first",
)
def test_every_example_replays_to_the_same_decision_and_has_a_trace(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "TRACES_DIR", tmp_path)
    report = ea.build("test")
    examples = [e for group in report["examples"].values() for e in group]
    assert examples
    for e in examples:
        assert e["replay_matches"], e["claim_id"]
        assert (tmp_path / f"{e['claim_id']}.json").is_file()
    assert "{{" not in ea.to_markdown(report)
