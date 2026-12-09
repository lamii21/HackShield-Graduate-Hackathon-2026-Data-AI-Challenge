"""95 % bootstrap confidence intervals for the headline metrics of a split.

Percentile bootstrap over cases: the per-case rows of a split
(``results/eval/<split>-cases.json``) are resampled with replacement, and every metric
is recomputed by ``bench.split_metrics``, so the intervals use exactly the definitions
of the reported numbers. Fixed seed; nothing is tuned from the result.

The interval reflects only the sampling of cases from our generator: it says how much
a number would move with another draw of the same size, not how the system would do on
real claims.

Usage: ``python -m vericlaim.eval.bootstrap --split test`` (or ``--split final`` after
the freeze) writes ``results/bootstrap-<split>.json``.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from .. import config
from . import bench

log = logging.getLogger(__name__)

EVAL_DIR = config.RESULTS_DIR / "eval"
N_RESAMPLES = 2000
CONFIDENCE = 0.95


def _fraud_review(key: str) -> Callable[[dict[str, Any]], float | None]:
    return lambda m: m["fraud_review_detection"][key]


# Metric name -> how to read it from bench.split_metrics.
METRICS: dict[str, Callable[[dict[str, Any]], float | None]] = {
    "outcome_accuracy": lambda m: m["outcome_accuracy"],
    "route_accuracy": lambda m: m["route_accuracy"],
    "automatic_precision": lambda m: m["automatic_precision"],
    "human_review_rate": lambda m: m["human_review_rate"],
    "required_citation_recall": lambda m: m["required_citation_recall"],
    "fraud_review_precision": _fraud_review("precision"),
    "fraud_review_recall": _fraud_review("recall"),
    "fraud_score_auc": lambda m: m["fraud_score_auc"],
}


# Proportions that can have zero errors: (errors, denominator) from bench.split_metrics.
# With zero errors the percentile interval collapses to [1, 1]; the rule of three gives a
# 95 % lower bound of 1 - 3/n instead.
ZERO_ERROR: dict[str, Callable[[dict[str, Any]], tuple[int, int]]] = {
    "automatic_precision": lambda m: (len(m["wrong_automatic_decisions"]), m["automatic_decisions"]),
    "fraud_review_precision": lambda m: (
        m["fraud_review_detection"]["fp"],
        m["fraud_review_detection"]["tp"] + m["fraud_review_detection"]["fp"],
    ),
}


def bootstrap(
    rows: list[dict[str, Any]],
    n_resamples: int = N_RESAMPLES,
    confidence: float = CONFIDENCE,
    seed: int = config.SEED,
    metrics: dict[str, Callable[[dict[str, Any]], float | None]] | None = None,
) -> dict[str, Any]:
    """Percentile bootstrap intervals for the metrics of one split.

    Args:
        rows: Per-case rows, as written by the evaluation (``bench.evaluate_split``).
        n_resamples: Number of resamples of the cases.
        confidence: Coverage of the interval (0.95 gives the 2.5 and 97.5 percentiles).
        seed: Random seed of the resampling.
        metrics: Metric name -> reader of ``bench.split_metrics``; defaults to ``METRICS``.

    Returns:
        ``{"n", "n_resamples", "confidence", "seed", "method", "metrics"}``; each metric has
        ``estimate`` (on all rows), ``low``, ``high`` and ``undefined_resamples`` (resamples
        where the metric does not exist, for example no fraud case drawn).

    Raises:
        ValueError: If there are no rows.
    """
    if not rows:
        raise ValueError("no rows to resample")
    metrics = metrics or METRICS
    rng = np.random.default_rng(seed)
    full = bench.split_metrics(rows)
    samples: dict[str, list[float]] = {k: [] for k in metrics}
    for _ in range(n_resamples):
        drawn = [rows[i] for i in rng.integers(0, len(rows), len(rows))]
        m = bench.split_metrics(drawn)
        for name, read in metrics.items():
            value = read(m)
            if value is not None:
                samples[name].append(value)
    tail = (1 - confidence) / 2 * 100
    out: dict[str, Any] = {}
    for name, read in metrics.items():
        values = samples[name]
        low, high = np.percentile(values, [tail, 100 - tail]) if values else (None, None)
        out[name] = {
            "estimate": read(full),
            "low": None if low is None else round(float(low), 4),
            "high": None if high is None else round(float(high), 4),
            "undefined_resamples": n_resamples - len(values),
        }
        if name in ZERO_ERROR and confidence == 0.95:
            errors, den = ZERO_ERROR[name](full)
            if errors == 0 and den > 0:
                out[name]["rule_of_three_low"] = round(max(0.0, 1 - 3 / den), 4)
                out[name]["denominator"] = den
    return {
        "n": len(rows),
        "n_resamples": n_resamples,
        "confidence": confidence,
        "seed": seed,
        "method": "percentile bootstrap over cases, metrics recomputed by bench.split_metrics",
        "metrics": out,
    }


def run(split: str, eval_dir: Path = EVAL_DIR, results_dir: Path = config.RESULTS_DIR, **kwargs: Any) -> Path:
    """Bootstrap one split from its per-case rows and write ``results/bootstrap-<split>.json``.

    Raises:
        FileNotFoundError: If the split has not been evaluated yet.
    """
    cases = eval_dir / f"{split}-cases.json"
    if not cases.is_file():
        raise FileNotFoundError(f"{cases} is missing: run the evaluation of split {split!r} first")
    report = {"split": split, **bootstrap(json.loads(cases.read_text(encoding="utf-8")), **kwargs)}
    out = results_dir / f"bootstrap-{split}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Bootstrap confidence intervals of a split's metrics.")
    parser.add_argument("--split", default="test", help="dev, test or final")
    parser.add_argument("--resamples", type=int, default=N_RESAMPLES)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = run(args.split, n_resamples=args.resamples)
    report = json.loads(out.read_text(encoding="utf-8"))
    for name, m in report["metrics"].items():
        log.info("%-26s %s  [%s ; %s]", name, m["estimate"], m["low"], m["high"])
    log.info("Wrote %s", out.relative_to(config.ROOT).as_posix())


if __name__ == "__main__":
    main()
