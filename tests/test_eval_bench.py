"""Evaluation bench: seeded generator, contract-derived labels, split hygiene, stage attribution."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from vericlaim import intake, pipeline
from vericlaim.eval import bench, generator
from vericlaim.eval.generator import Case, Estimate, Photo, label


@pytest.fixture(scope="module")
def small_splits(tmp_path_factory):
    root = tmp_path_factory.mktemp("generated")
    return {s: (root / s, generator.generate_split(s, root / s, n=40)) for s in ("dev", "test")}


def _case(**overrides) -> Case:
    base = dict(
        claim_id="CLM-T",
        policy_id="POL-T",
        scenario="covered_clean",
        incident_type="collision",
        incident_date=date(2026, 6, 10),
        description="Choc lateral.",
        declared_severity="unspecified",
        declared_amount=1000,
        declared_at=date(2026, 6, 11),
        product="auto-standard",
        deductible=300,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        estimate=Estimate(amount=1000, date=date(2026, 6, 12), zone="portiere avant gauche"),
        photos=[Photo(name="photo-side.svg", view="side", zone="portiere avant gauche", damage="moderate")],
    )
    base.update(overrides)
    return Case(**base)


def test_generator_is_deterministic(tmp_path):
    a = generator.generate_split("dev", tmp_path / "a", n=15)
    b = generator.generate_split("dev", tmp_path / "b", n=15)
    assert a["sha256"] == b["sha256"]
    c = generator.generate_split("dev", tmp_path / "c", n=15, seed=7)
    assert c["sha256"] != a["sha256"]


def test_held_out_perturbations_never_in_dev(small_splits):
    dev_dir, dev = small_splits["dev"]
    test_dir, test = small_splits["test"]
    assert not set(dev["perturbations"]) & set(generator.HELD_OUT_PERTURBATIONS)
    assert set(test["perturbations"]) & set(generator.HELD_OUT_PERTURBATIONS)
    dev_ids = {c["claim_id"] for c in json.loads((dev_dir / "claims.json").read_text(encoding="utf-8"))}
    test_ids = {c["claim_id"] for c in json.loads((test_dir / "claims.json").read_text(encoding="utf-8"))}
    assert not dev_ids & test_ids


def test_labels_follow_contract_precedence():
    assert label(_case())["decision"] == "covered"
    assert label(_case())["eligible_amount_eur"] == 700.0
    # Exclusion wins over missing evidence (C-02 before C-03).
    excl = label(_case(incident_type="mechanical_failure", estimate=None, photos=[]))
    assert (excl["decision"], excl["route"], excl["required_citations"]) == (
        "not_covered",
        "automatic",
        ["C-02"],
    )
    # Missing evidence: human review, fraud risk unknown, C-03.
    miss = label(_case(estimate=None))
    assert (miss["route"], miss["fraud_risk"], miss["required_citations"]) == (
        "human_review",
        "unknown",
        ["C-03"],
    )
    # Material contradiction: fraud review, never a "fraud" decision.
    fraud = label(_case(estimate_before_incident=True, scenario="fraud_estimate_before_incident"))
    assert (fraud["decision"], fraud["route"]) == ("undetermined", "fraud_review")
    assert fraud["required_citations"] == ["C-01", "C-04"]
    # Outside the policy period: not covered under C-01.
    out = label(_case(effective_from=date(2025, 1, 1), effective_to=date(2025, 12, 31)))
    assert (out["decision"], out["required_citations"]) == ("not_covered", ["C-01"])


def test_incomplete_file_is_never_automatic():
    listed = label(_case(missing_file_listed=True))
    assert (listed["decision"], listed["route"], listed["states"]) == (
        "covered",
        "human_review",
        ["invalid_input"],
    )
    corrupt = label(
        _case(incident_type="mechanical_failure", estimate=Estimate(1, date(2026, 6, 1), "x", readable=False))
    )
    assert (corrupt["decision"], corrupt["route"]) == ("not_covered", "human_review")


def test_generator_does_not_import_the_pipeline():
    banned = ("vericlaim.pipeline", "vericlaim.arbiter", "vericlaim.fraud", "vericlaim.consistency")
    code = (
        f"import sys; import vericlaim.eval.generator; bad = [m for m in {banned!r} if m in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    src = Path(__file__).resolve().parents[1] / "src"
    proc = subprocess.run(
        [sys.executable, "-c", code], env={"PYTHONPATH": str(src)}, capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_pipeline_runs_without_labels(small_splits, tmp_path):
    dev_dir, _ = small_splits["dev"]
    raws = intake.load_synthetic_claims(dev_dir / "claims.json", dev_dir / "policies.json")
    labels_text = (dev_dir / "labels.json").read_text(encoding="utf-8")
    (dev_dir / "labels.json").unlink()
    try:
        for raw in list(raws.values())[:5]:
            assert pipeline.process(raw)["decision"].route in bench.ROUTES
    finally:
        (dev_dir / "labels.json").write_text(labels_text, encoding="utf-8")


def test_svg_truth_lives_only_in_title_desc_text(small_splits):
    dev_dir, _ = small_splits["dev"]
    for svg in list(dev_dir.glob("files/*/*.svg"))[:20]:
        stripped = generator._strip_text(svg.read_text(encoding="utf-8"))
        assert "dommage" not in stripped and "Zone a analyser" not in stripped


def test_bench_metrics_on_small_split(small_splits):
    test_dir, _ = small_splits["test"]
    rows = bench.evaluate_split(test_dir)
    m = bench.split_metrics(rows)
    assert m["n"] == 40
    assert m["invalid_citation_rate"] == 0.0
    assert m["decisions_without_valid_citation"] == 0
    assert sum(m["errors_by_stage"].values()) == sum(not r["outcome_ok"] for r in rows)
    assert all(r["error_stage"] in bench.STAGES for r in rows if not r["outcome_ok"])
    # RESULTS_EXPECTATIONS: exact match per extracted field, citation existence and support rates.
    fields = m["field_exact_match"]
    assert {"form.incident_date", "document.estimate_amount", "image.severity"} <= set(fields)
    assert all(0.0 <= f["exact_match"] <= 1.0 and f["n"] > 0 for f in fields.values())
    assert m["citations"]["cited"] > 0 and m["citations"]["exist_rate"] == 1.0
    assert m["citations"]["support_rate"] == 1.0  # delivered decisions only; rejections counted apart
    assert "arbiter" in m["stage_latency_ms_mean"]
    # Review rate = what the scenario mix imposes + the pipeline's unneeded reviews (+ missed reviews).
    expected_auto = [r for r in rows if r["expected_route"] == "automatic"]
    assert m["expected_automatic_n"] == len(expected_auto)
    assert m["expected_review_n"] == m["n"] - len(expected_auto)
    assert m["unneeded_review_n"] == sum(r["route"] != "automatic" for r in expected_auto)


def test_first_wrong_stage_order():
    assert bench.first_wrong_stage({"image_agent": ["x"], "fraud_consistency": ["y"]}) == "image_agent"
    assert bench.first_wrong_stage({"intake": [], "document_agent": ["x"]}) == "document_agent"
    assert bench.first_wrong_stage({}) == "arbiter"


def test_auc_and_binary_metrics():
    assert bench.auc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert bench.auc([0.5], [0.5]) == 0.5
    m = bench.binary([True, True, False, False], [True, False, True, False])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == 0.5


def test_figures_are_drawn_from_saved_results(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    from vericlaim.eval import plots

    monkeypatch.setattr(plots, "PLOTS_DIR", tmp_path)
    written = plots.make_all()
    assert {p.name for p in written} >= {"errors_by_stage.png", "route_confusion_test.png"}
    assert all(p.stat().st_size > 10_000 for p in written)
