"""Command line entry point.

Examples:
    python -m vericlaim --claim CLM-SYN-001
    python -m vericlaim --all
    python -m vericlaim --sample
"""

from __future__ import annotations

import argparse

from . import intake, pipeline


def _print(result) -> None:
    d = result["decision"]
    print(
        f"{d.claim_id:<14} decision={d.decision:<12} route={d.route:<13} "
        f"fraud={d.fraud_score:<6g} ({d.fraud_risk:<7}) amount={d.eligible_amount_eur} "
        f"citations={d.citations}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="vericlaim", description="VeriClaim pipeline")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--claim", help="claim_id from data/synthetic-dataset/claims.json")
    g.add_argument("--all", action="store_true", help="process every synthetic claim")
    g.add_argument("--sample", action="store_true", help="process data/sample-claim/claim.json")
    args = parser.parse_args()

    if args.sample:
        records = [intake.load_sample_claim()]
    else:
        claims = intake.load_synthetic_claims()
        records = list(claims.values()) if args.all else [claims[args.claim]]
    for raw in records:
        result = pipeline.process(raw)
        pipeline.save(result)
        _print(result)


if __name__ == "__main__":
    main()
