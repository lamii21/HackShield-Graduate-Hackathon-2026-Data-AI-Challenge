"""Final test split, drawn once at code freeze with a new seed (D-16).

The current test split was looked at while the bench was built, so its numbers are optimistic.
This command draws a fresh one, evaluates the frozen code on it, and writes:

- ``results/eval/final-manifest.json`` and ``results/eval/final-cases.json``;
- ``results/metrics-final.json`` (seed, frozen commit, held-out types, metrics);
- ``results/error_examples-final.md`` (error examples with traces).

It refuses to run:

- before ``config.FREEZE_NOT_BEFORE``;
- while a held-out estimate perturbation of ``freeze_slots`` is not written;
- with the dev or test seed;
- with uncommitted changes in ``src/`` (the evaluated code must be a commit).

Nothing in the code or the thresholds may change after this run; the result is reported as is.

Usage:
    make freeze SEED=<new seed>
    python -m vericlaim.eval.freeze --seed <new seed>
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import subprocess
from typing import Any

from .. import config
from . import bench, error_analysis, freeze_slots, generator

logger = logging.getLogger(__name__)
SPLIT = "final"
EVAL_DIR = config.RESULTS_DIR / "eval"
SAMPLE_FACTS: dict[str, Any] = {
    "ref": "DEV-SAMPLE-0001",
    "amount": 1850,
    "date": dt.date(2026, 1, 5),
    "zone": "pare-chocs avant",
    "parts": 832,
    "labour": 648,
    "paint": 370,
}


class FreezeRefused(RuntimeError):
    """A precondition of the final split is not met."""


def check_time(now: dt.datetime | None = None) -> None:
    """Refuse before the freeze time."""
    not_before = dt.datetime.fromisoformat(config.FREEZE_NOT_BEFORE)
    now = now or dt.datetime.now(dt.timezone.utc)
    if now < not_before:
        raise FreezeRefused(f"the final split is not drawn before {config.FREEZE_NOT_BEFORE}")


def check_seed(seed: int) -> None:
    """Refuse a seed already used by the dev or test split."""
    used = {config.SEED + spec["seed_offset"] for name, spec in generator.SPLITS.items() if name != SPLIT}
    if seed in used:
        raise FreezeRefused(f"seed {seed} is already used by the dev or test split: choose a new one")


def check_slots() -> list[str]:
    """Every held-out estimate perturbation is written and returns text lines; return their names."""
    for name, slot in freeze_slots.SLOTS.items():
        try:
            lines = slot(dict(SAMPLE_FACTS))
        except NotImplementedError as exc:
            raise FreezeRefused(f"{name} is not written yet (src/vericlaim/eval/freeze_slots.py)") from exc
        if not lines or not all(isinstance(line, str) for line in lines):
            raise FreezeRefused(f"{name} must return a non-empty list of text lines")
    return list(freeze_slots.SLOTS)


def frozen_commit() -> str:
    """HEAD commit, after checking that ``src/`` has no uncommitted change."""
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", "src"], cwd=config.ROOT, capture_output=True, text=True
    )
    if dirty.returncode != 0 or dirty.stdout.strip():
        raise FreezeRefused("src/ has uncommitted changes: commit the frozen code first")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.ROOT, capture_output=True, text=True)
    return head.stdout.strip()


def run(seed: int, n: int | None = None) -> dict[str, Any]:
    """Check every precondition, then generate, evaluate and write the final split results."""
    check_time()
    check_seed(seed)
    new_types = check_slots()
    commit = frozen_commit()
    split_dir = config.GENERATED_DIR / SPLIT
    manifest = generator.generate_split(SPLIT, split_dir, n, seed)
    manifest["frozen_commit"] = commit
    rows = bench.evaluate_split(split_dir)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / f"{SPLIT}-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (EVAL_DIR / f"{SPLIT}-cases.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    spec = generator.SPLITS[SPLIT]
    out = {
        "protocol": {
            "seed": seed,
            "frozen_commit": commit,
            "drawn_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n": manifest["n"],
            "held_out_types": list(spec["held_out"]),
            "held_out_types_new_at_freeze": new_types,
            "seen_rate": spec["seen_rate"],
            "held_out_rate": spec["held_out_rate"],
        },
        "final_test": bench.split_metrics(rows),
    }
    (config.RESULTS_DIR / "metrics-final.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    error_analysis.main(["--split", SPLIT])
    return out


def main(argv: list[str] | None = None) -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True, help="new seed, chosen at the freeze")
    parser.add_argument("--n", type=int, default=None, help="cases (default from generator.SPLITS)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        out = run(args.seed, args.n)
    except FreezeRefused as exc:
        raise SystemExit(f"freeze refused: {exc}") from exc
    logger.info("Final split: outcome accuracy %s", out["final_test"]["outcome_accuracy"])


if __name__ == "__main__":
    main()
