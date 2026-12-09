"""Evaluation bench -> results/metrics.json.

Blocks, never mixed:
- ``official_cases``: the 4 organizer cases (visible development labels);
- ``perturbations``: hand-written perturbations of CLM-SYN-001;
- ``dev``: generated split used for tuning and error analysis;
- ``test``: generated split for the final numbers, with perturbation types that never
  appear in dev (held out). Nothing is tuned on it;
- ``hand_labelled``: cases written by the team, scored against the adjudicated labels
  of ``data/hand-labelled/labels/final.csv`` once they exist.

Usage: ``python -m vericlaim.eval.evaluate [--skip-generate]``
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import statistics
import tempfile
from pathlib import Path

from .. import config, intake, pipeline
from . import bench, data_quality, error_analysis, generator, handlabel, plots, render, zone_check
from .perturbations import PERTURBATIONS

RESULTS = config.RESULTS_DIR
EVAL_DIR = RESULTS / "eval"
SPLIT_NAMES = ("dev", "test")
log = logging.getLogger(__name__)


def _p95(values: list[float]) -> float:
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))], 2) if s else 0.0


def evaluate_official() -> list[dict]:
    expected = {
        e["claim_id"]: e
        for e in json.loads((config.SYNTHETIC_DIR / "expected-results.json").read_text(encoding="utf-8"))
    }
    rows = []
    for cid, raw in intake.load_synthetic_claims().items():
        res = pipeline.process(raw)
        pipeline.save(res)
        d, exp = res["decision"], expected[cid]
        cites = set(d.citations)
        rows.append(
            {
                "claim_id": cid,
                "expected_decision": exp["coverage_decision"],
                "decision": d.decision,
                "expected_route": exp["route"],
                "route": d.route,
                "expected_fraud_risk": exp["fraud_risk"],
                "fraud_risk": d.fraud_risk,
                "fraud_score": d.fraud_score,
                "required_citations": exp["required_citations"],
                "missing_citations": sorted(set(exp["required_citations"]) - cites),
                "decision_ok": d.decision == exp["coverage_decision"],
                "route_ok": d.route == exp["route"],
                "fraud_risk_ok": d.fraud_risk == exp["fraud_risk"],
                "citations_ok": set(exp["required_citations"]) <= cites,
                "eligible_amount_eur": d.eligible_amount_eur,
                "state": getattr(d.state, "value", d.state),
                "rule": d.rule,
                "latency_ms": res["trace"].total_ms,
                "invalid_citations": d.citation_report.rejected_attempts if d.citation_report else 0,
            }
        )
    return rows


def evaluate_perturbations() -> list[dict]:
    rows = []
    base = intake.load_synthetic_claims()["CLM-SYN-001"]
    for name, fn in PERTURBATIONS.items():
        with tempfile.TemporaryDirectory() as tmp:
            rec, exp = fn(base, Path(tmp))
            res = pipeline.process(rec)
        d = res["decision"]
        states = {e.state.value for e in d.errors}
        ok = d.route == exp["route"] and d.decision == exp["decision"]
        if "citations" in exp:
            ok &= set(exp["citations"]) <= set(d.citations)
        if "error_state" in exp:
            ok &= exp["error_state"] in states
        rows.append(
            {
                "perturbation": name,
                "route": d.route,
                "decision": d.decision,
                "error_states": sorted(states),
                "expected": exp,
                "ok": ok,
                "latency_ms": res["trace"].total_ms,
            }
        )
    return rows


def evaluate_splits(regenerate: bool = True) -> dict[str, dict]:
    """Generate (seeded) and evaluate the dev and test splits.

    Returns:
        Split name -> metrics. Per-case rows and manifests go to ``results/eval/``.
    """
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for split in SPLIT_NAMES:
        split_dir = config.GENERATED_DIR / split
        if regenerate or not (split_dir / "labels.json").is_file():
            generator.generate_split(split, split_dir)
        rows = bench.evaluate_split(split_dir)
        shutil.copy(split_dir / "manifest.json", EVAL_DIR / f"{split}-manifest.json")
        (EVAL_DIR / f"{split}-cases.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        out[split] = bench.split_metrics(rows)
    return out


def _write_example_decision() -> None:
    example = json.loads((RESULTS / "decisions" / "CLM-SYN-001.json").read_text(encoding="utf-8"))
    keep = [
        "claim_id",
        "decision",
        "route",
        "fraud_score",
        "fraud_signals",
        "eligible_amount_eur",
        "citations",
        "confidence",
        "needs_human_review",
        "explanation",
    ]
    (RESULTS / "example-decision.json").write_text(
        json.dumps({k: example[k] for k in keep}, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _print_summary(official: list[dict], perturbed: list[dict], splits: dict[str, dict]) -> None:
    print(f"{'case':<14}{'decision':<14}{'route':<14}{'fraud':<10}ok")
    for r in official:
        ok = r["decision_ok"] and r["route_ok"] and r["fraud_risk_ok"] and r["citations_ok"]
        print(
            f"{r['claim_id']:<14}{r['decision']:<14}{r['route']:<14}{r['fraud_risk']:<10}"
            f"{'PASS' if ok else 'FAIL'}"
        )
    print()
    for r in perturbed:
        print(
            f"{r['perturbation']:<28}{r['route']:<14}{','.join(r['error_states']) or '-':<22}"
            f"{'PASS' if r['ok'] else 'FAIL'}"
        )
    print()
    keys = [
        "n",
        "outcome_accuracy",
        "automatic_precision",
        "human_review_rate",
        "required_citation_recall",
        "invalid_citation_rate",
        "fraud_score_auc",
        "held_out_outcome_accuracy",
    ]
    print(f"{'metric':<28}" + "".join(f"{s:>10}" for s in splits))
    for k in keys:
        print(f"{k:<28}" + "".join(f"{str(m[k]):>10}" for m in splits.values()))
    for s, m in splits.items():
        print(f"{s}: fraud review {m['fraud_review_detection']}, errors by stage {m['errors_by_stage']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the VeriClaim evaluation bench.")
    parser.add_argument("--skip-generate", action="store_true", help="reuse data/generated/ if present")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    RESULTS.mkdir(exist_ok=True)
    official = evaluate_official()
    perturbed = evaluate_perturbations()
    splits = evaluate_splits(regenerate=not args.skip_generate)
    hand = handlabel.evaluate_final()
    zone = zone_check.measure(config.GENERATED_DIR / "dev")
    (RESULTS / "eval" / "zone-dev.json").write_text(
        json.dumps(zone, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    n = len(official)
    lat = [r["latency_ms"] for r in official]
    metrics = {
        "official_cases": {
            "n": n,
            "decision_accuracy": sum(r["decision_ok"] for r in official) / n,
            "route_accuracy": sum(r["route_ok"] for r in official) / n,
            "fraud_risk_accuracy": sum(r["fraud_risk_ok"] for r in official) / n,
            "required_citation_recall": sum(r["citations_ok"] for r in official) / n,
            "human_review_rate": sum(r["route"] != "automatic" for r in official) / n,
            "invalid_citation_rate": sum(r["invalid_citations"] > 0 for r in official) / n,
            "latency_ms_mean": round(statistics.mean(lat), 2),
            "latency_ms_p95": _p95(lat),
            "estimated_cost_eur_per_claim": 0.0,
        },
        "perturbations": {
            "n": len(perturbed),
            "pass_rate": sum(r["ok"] for r in perturbed) / len(perturbed),
        },
        **splits,
        **({"hand_labelled": {k: v for k, v in hand.items() if k != "cases"}} if hand else {}),
        "zone_check_dev": {
            "honest_cases": {k: v for k, v in zone["honest_cases"].items() if k != "claim_ids"},
            "variants": {
                f: {k: v for k, v in s.items() if k != "misses"} for f, s in zone["variants"].items()
            },
            "note": zone["note"],
        },
        "protocol": {
            "generator": generator.GENERATOR_VERSION,
            "seed": config.SEED,
            "splits": {s: {k: v for k, v in spec.items()} for s, spec in generator.SPLITS.items()},
            "held_out_perturbations": list(generator.HELD_OUT_PERTURBATIONS),
            "labels": "derived from the latent scenario with the contract rules, never from the pipeline",
        },
        "note": "official_cases are visible development labels. dev is used for tuning and error "
        "analysis; test is reported as final and is never used for tuning. Synthetic splits share "
        "our own rendering conventions: they measure the decision logic and robustness to input "
        "perturbations, not real-world perception (see VehiDE metrics for images).",
    }
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (RESULTS / "official-cases.json").write_text(json.dumps(official, indent=2), encoding="utf-8")
    (RESULTS / "perturbations.json").write_text(json.dumps(perturbed, indent=2), encoding="utf-8")
    if hand:
        (EVAL_DIR / "hand-labelled-cases.json").write_text(
            json.dumps(hand["cases"], indent=2), encoding="utf-8"
        )
    _write_example_decision()
    figures = plots.make_all()
    data_quality.main()
    error_analysis.main([])
    render.render_all()
    _print_summary(official, perturbed, splits)
    if figures:
        print()
        print(f"{len(figures)} figure(s) in {plots.PLOTS_DIR.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
