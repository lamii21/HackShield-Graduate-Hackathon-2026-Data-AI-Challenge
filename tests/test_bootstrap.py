"""Bootstrap confidence intervals: determinism, coverage of the estimate, undefined resamples."""

import json

import pytest

from vericlaim import config
from vericlaim.eval import bench, bootstrap


def _accuracy_only(rows):
    n = len(rows)
    positives = [r for r in rows if r["positive"]]
    return {
        "acc": sum(r["outcome_ok"] for r in rows) / n,
        "pos_acc": sum(r["outcome_ok"] for r in positives) / len(positives) if positives else None,
    }


READERS = {"acc": lambda m: m["acc"], "pos_acc": lambda m: m["pos_acc"]}


@pytest.fixture
def simple(monkeypatch):
    monkeypatch.setattr(bench, "split_metrics", _accuracy_only)


def test_interval_contains_the_estimate_and_is_reproducible(simple):
    rows = [{"outcome_ok": i % 4 != 0, "positive": i % 2 == 0} for i in range(80)]
    a = bootstrap.bootstrap(rows, n_resamples=300, seed=7, metrics=READERS)
    b = bootstrap.bootstrap(rows, n_resamples=300, seed=7, metrics=READERS)
    assert a == b
    acc = a["metrics"]["acc"]
    assert acc["estimate"] == 0.75
    assert acc["low"] < 0.75 < acc["high"]
    assert 0.6 < acc["low"] and acc["high"] < 0.9


def test_constant_metric_gives_a_zero_width_interval(simple):
    rows = [{"outcome_ok": True, "positive": True} for _ in range(30)]
    m = bootstrap.bootstrap(rows, n_resamples=50, metrics=READERS)["metrics"]["acc"]
    assert m["low"] == m["high"] == 1.0


def test_resamples_without_the_metric_are_counted_not_averaged(simple):
    rows = [{"outcome_ok": True, "positive": False} for _ in range(19)] + [
        {"outcome_ok": False, "positive": True}
    ]
    m = bootstrap.bootstrap(rows, n_resamples=400, seed=1, metrics=READERS)["metrics"]["pos_acc"]
    assert 0 < m["undefined_resamples"] < 400  # some resamples draw no positive case
    assert m["low"] == m["high"] == 0.0


def test_no_rows_is_an_error():
    with pytest.raises(ValueError):
        bootstrap.bootstrap([])


def test_run_on_real_case_rows(tmp_path):
    """Real per-case rows through bench.split_metrics: every headline metric gets an interval."""
    source = config.RESULTS_DIR / "eval" / "test-cases.json"
    if not source.is_file():
        pytest.skip("test split not evaluated")
    rows = json.loads(source.read_text(encoding="utf-8"))[:60]
    (tmp_path / "x-cases.json").write_text(json.dumps(rows), encoding="utf-8")
    out = bootstrap.run("x", eval_dir=tmp_path, results_dir=tmp_path, n_resamples=40)
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["split"] == "x" and report["n"] == 60
    assert set(report["metrics"]) == set(bootstrap.METRICS)
    acc = report["metrics"]["outcome_accuracy"]
    assert acc["low"] <= acc["estimate"] <= acc["high"]


def test_missing_split_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError, match="final"):
        bootstrap.run("final", eval_dir=tmp_path, results_dir=tmp_path)


def test_zero_errors_get_a_rule_of_three_bound(simple, monkeypatch):
    def metrics(rows):
        return {
            "automatic_precision": 1.0,
            "wrong_automatic_decisions": [],
            "automatic_decisions": len(rows),
            "fraud_review_detection": {"tp": 0, "fp": 0},
        }

    monkeypatch.setattr(bench, "split_metrics", metrics)
    rows = [{"x": i} for i in range(30)]
    m = bootstrap.bootstrap(
        rows, n_resamples=20, metrics={"automatic_precision": lambda m: m["automatic_precision"]}
    )
    assert m["metrics"]["automatic_precision"]["rule_of_three_low"] == 0.9  # 1 - 3/30
