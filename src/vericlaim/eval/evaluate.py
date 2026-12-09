"""Evaluation bench: official cases + perturbations -> results/metrics.json.

Usage: python -m vericlaim.eval.evaluate
"""

from __future__ import annotations

import json
import statistics
import tempfile
from pathlib import Path

from .. import config, intake, pipeline
from .perturbations import PERTURBATIONS

RESULTS = config.RESULTS_DIR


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
                "latency_ms": res["trace"]["total_ms"],
                "invalid_citations": sum(
                    1
                    for s in res["trace"]["stages"]
                    if s.get("stage") == "arbiter"
                    for _ in s.get("rejected_citations", [])
                ),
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
                "latency_ms": res["trace"].get("total_ms"),
            }
        )
    return rows


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    official = evaluate_official()
    perturbed = evaluate_perturbations()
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
        "note": "4 official cases are development labels (visible). A separate hidden test "
        "split must be generated before reporting final metrics.",
    }
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (RESULTS / "official-cases.json").write_text(json.dumps(official, indent=2), encoding="utf-8")
    (RESULTS / "perturbations.json").write_text(json.dumps(perturbed, indent=2), encoding="utf-8")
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
    print(json.dumps(metrics["official_cases"], indent=2))


if __name__ == "__main__":
    main()
