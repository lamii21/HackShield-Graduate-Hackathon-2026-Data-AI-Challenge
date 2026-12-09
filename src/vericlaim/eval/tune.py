"""Threshold tuning on the dev split only -> results/tuning.json.

Sweeps the fraud parameters that a human would otherwise set by hand and scores each
setting with a cost fixed before looking at any result:

- a wrong automatic decision costs 5 (money paid or refused without any human check);
- a missed fraud review costs 3 (a material contradiction goes unnoticed);
- any other routing error costs 1 (an unnecessary review: workload, delay).

Ties are broken in favour of the documented prior (the value in ``config.py``), so a
flat cost curve never moves a threshold. The 4 official cases must keep passing.
The script recommends; it never edits ``config.py``. The test split is never read.

Usage: ``python -m vericlaim.eval.tune``
"""

from __future__ import annotations

import functools
import json
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .. import config, intake, pipeline
from ..agents import image_agent
from . import bench, generator

log = logging.getLogger(__name__)

COSTS = {"wrong_automatic": 5, "missed_fraud_review": 3, "other_route_error": 1}
RATIO_GRID = [1.2, 1.25, 1.3, 1.35, 1.4, 1.45, 1.5, 1.6, 1.8, 2.0]
LOW_GRID = [0.2, 0.3, 0.4]
HIGH_GRID = [0.5, 0.6, 0.7]


@contextmanager
def patched(**values: float):
    """Temporarily override config values (read at call time by the pipeline)."""
    old = {k: getattr(config, k) for k in values}
    for k, v in values.items():
        setattr(config, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(config, k, v)


def case_cost(row: dict[str, Any]) -> int:
    """Cost of one evaluated case under ``COSTS`` (0 when the outcome is right)."""
    if row["outcome_ok"]:
        return 0
    if row["route"] == "automatic":
        return COSTS["wrong_automatic"]
    if row["expected_route"] == "fraud_review":
        return COSTS["missed_fraud_review"]
    return COSTS["other_route_error"]


def run_setting(
    raws: dict, labels: dict, official: dict, expected_official: dict, **values
) -> dict[str, Any]:
    """Evaluate one parameter setting on dev and on the 4 official cases."""
    with patched(**values):
        rows = [bench.evaluate_case(raws[cid], labels[cid]) for cid in sorted(raws)]
        official_ok = all(
            (d := pipeline.process(raw)["decision"]).decision == expected_official[cid]["coverage_decision"]
            and d.route == expected_official[cid]["route"]
            and d.fraud_risk == expected_official[cid]["fraud_risk"]
            for cid, raw in official.items()
        )
    fraud = bench.binary(
        [r["expected_route"] == "fraud_review" for r in rows], [r["route"] == "fraud_review" for r in rows]
    )
    return {
        "params": values,
        "cost": sum(case_cost(r) for r in rows),
        "outcome_accuracy": bench._rate(sum(r["outcome_ok"] for r in rows), len(rows)),
        "wrong_automatic": sum(r["route"] == "automatic" and not r["outcome_ok"] for r in rows),
        "fraud_review": fraud,
        "official_cases_pass": official_ok,
    }


def best(results: list[dict[str, Any]], prior: dict[str, float]) -> dict[str, Any]:
    """Lowest cost among settings that keep the official cases passing; ties -> closest to prior."""
    valid = [r for r in results if r["official_cases_pass"]] or results
    return min(
        valid, key=lambda r: (r["cost"], sum(abs(r["params"][k] - prior[k]) for k in prior), str(r["params"]))
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    dev_dir = config.GENERATED_DIR / "dev"
    if not (dev_dir / "labels.json").is_file():
        generator.generate_split("dev", dev_dir)
    raws, labels = bench.load_split(dev_dir)
    official = intake.load_synthetic_claims()
    expected_official = {
        e["claim_id"]: e
        for e in json.loads((config.SYNTHETIC_DIR / "expected-results.json").read_text(encoding="utf-8"))
    }
    # Images do not depend on the swept parameters: rasterise each one once.
    image_agent.load_rgb = functools.lru_cache(maxsize=None)(image_agent.load_rgb)

    prior_ratio = {"AMOUNT_MISMATCH_RATIO": config.AMOUNT_MISMATCH_RATIO}
    ratio_sweep = [
        run_setting(raws, labels, official, expected_official, AMOUNT_MISMATCH_RATIO=v) for v in RATIO_GRID
    ]
    ratio = best(ratio_sweep, prior_ratio)["params"]["AMOUNT_MISMATCH_RATIO"]
    log.info("amount ratio sweep done, best %.2f", ratio)

    prior_thr = {"FRAUD_LOW_MAX": config.FRAUD_LOW_MAX, "FRAUD_HIGH_MIN": config.FRAUD_HIGH_MIN}
    thr_sweep = [
        run_setting(
            raws,
            labels,
            official,
            expected_official,
            AMOUNT_MISMATCH_RATIO=ratio,
            FRAUD_LOW_MAX=lo,
            FRAUD_HIGH_MIN=hi,
        )
        for lo in LOW_GRID
        for hi in HIGH_GRID
    ]
    chosen = best(thr_sweep, prior_thr)
    current = {**prior_ratio, **prior_thr}
    out = {
        "split": "dev",
        "n": len(raws),
        "costs": COSTS,
        "current": current,
        "recommended": chosen["params"],
        "changes": {k: (current[k], v) for k, v in chosen["params"].items() if v != current[k]},
        "amount_ratio_sweep": ratio_sweep,
        "risk_threshold_sweep": thr_sweep,
        "note": "Tuned on dev only. Ties keep the documented prior. The test split was not read.",
    }
    path = Path(config.RESULTS_DIR) / "tuning.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    for r in ratio_sweep + thr_sweep:
        log.info(
            "%s cost=%s acc=%s wrong_auto=%s official=%s",
            r["params"],
            r["cost"],
            r["outcome_accuracy"],
            r["wrong_automatic"],
            r["official_cases_pass"],
        )
    log.info("current %s -> recommended %s", current, chosen["params"])


if __name__ == "__main__":
    main()
