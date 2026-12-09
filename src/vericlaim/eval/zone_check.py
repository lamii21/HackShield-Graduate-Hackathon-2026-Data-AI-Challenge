"""Dev-only measurement of the ``zone_mismatch`` signal (D-15).

1. False alarms: on every generated dev case, the declared description, the photo views and the
   estimate agree on the zone, so the signal must never fire.
2. Mechanism check on variants derived from dev cases (collision, damage visible on a photo):
   - ``wrong_photo``: the damaged photo is tagged with another view; description and estimate
     unchanged (a photo of the wrong side, the situation of hand-labelled case CLM-HL-L06);
   - ``declared_elsewhere``: the description names a zone of another view; photos and estimate
     unchanged (both contradict the declaration).
   Expected route: unchanged when the case was not an automatic "covered" decision (exclusions,
   missing evidence and fraud review take precedence); otherwise human review, never fraud review
   on this signal alone.

The variants are built by us, knowing the rule, so they check that the mechanism works end to
end; they are not an estimate of real-world performance. Nothing here touches the test split.

Usage:
    python -m vericlaim.eval.zone_check   # writes results/eval/zone-dev.json
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any

from .. import config, pipeline, zones
from . import bench, generator

logger = logging.getLogger(__name__)
OTHER_VIEW = {"front": "rear", "rear": "side", "side": "front"}


def _signal(result: dict[str, Any]):
    store = result["evidence_store"]  # None when intake rejected the claim
    return next((s for s in store.fraud.details if s.code == "zone_mismatch"), None) if store else None


def _expected_route(label: dict[str, Any]) -> str:
    exp = label["expected"]
    return "human_review" if (exp["route"], exp["decision"]) == ("automatic", "covered") else exp["route"]


def _eligible(raw: dict[str, Any], label: dict[str, Any]) -> dict[str, Any] | None:
    """The damaged, usable, view-tagged photo of a collision case, if any."""
    if label["truth"]["incident_type"] != "collision":
        return None
    for photo in label["truth"]["photos"]:
        if photo["usable"] and photo["damage"] != "none" and photo["zone"]:
            refs = [
                a for a in raw["attachments"] if isinstance(a, dict) and a["path"].endswith(photo["file"])
            ]
            if refs and refs[0].get("view"):
                return photo
    return None


def wrong_photo(raw: dict[str, Any], photo: dict[str, Any]) -> dict[str, Any]:
    """The same case with the damaged photo tagged as another view."""
    out = copy.deepcopy(raw)
    for a in out["attachments"]:
        if isinstance(a, dict) and a["path"].endswith(photo["file"]):
            a["view"] = OTHER_VIEW[photo["view"]]
    return out


def declared_elsewhere(raw: dict[str, Any], photo: dict[str, Any]) -> dict[str, Any] | None:
    """The same case whose description names a zone of another view (None if it names no zone)."""
    desc = raw["incident"]["description"]
    if photo["zone"] not in desc:
        return None
    other = OTHER_VIEW[photo["view"]]
    new_zone = next(z for z in generator.VIEWS[other]["zones"] if not zones.zones_in(z) & {photo["view"]})
    out = copy.deepcopy(raw)
    out["incident"]["description"] = desc.replace(photo["zone"], new_zone)
    return out


def measure(split_dir: Path) -> dict[str, Any]:
    """Run the false-alarm count and the two variant families on one generated split."""
    raws, labels = bench.load_split(split_dir)
    honest_fired = []
    families: dict[str, list[dict[str, Any]]] = {"wrong_photo": [], "declared_elsewhere": []}
    for cid, raw in raws.items():
        if _signal(pipeline.process(raw)) is not None:
            honest_fired.append(cid)
        photo = _eligible(raw, labels[cid])
        if photo is None:
            continue
        expected = _expected_route(labels[cid])
        for family, build in (("wrong_photo", wrong_photo), ("declared_elsewhere", declared_elsewhere)):
            variant = build(raw, photo)
            if variant is None:
                continue
            result = pipeline.process(variant)
            signal = _signal(result)
            families[family].append(
                {
                    "claim_id": cid,
                    "fired": signal is not None,
                    "expected_route": expected,
                    "route": result["decision"].route,
                    "reason": signal.reason if signal else None,
                }
            )

    def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(rows)
        return {
            "n": n,
            "fired": sum(r["fired"] for r in rows),
            "route_as_expected": sum(r["route"] == r["expected_route"] for r in rows),
            "fraud_review_on_this_signal_alone": sum(
                r["route"] == "fraud_review" and r["expected_route"] == "human_review" for r in rows
            ),
            "misses": [r for r in rows if not r["fired"] or r["route"] != r["expected_route"]][:10],
        }

    return {
        "split": split_dir.name,
        "note": "Variants are built knowing the rule: a check of the mechanism, not a performance estimate.",
        "honest_cases": {"n": len(raws), "signal_fired": len(honest_fired), "claim_ids": honest_fired},
        "variants": {family: summary(rows) for family, rows in families.items()},
    }


def main() -> None:
    """Measure on the dev split (generated if missing) and write ``results/eval/zone-dev.json``."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    dev = config.GENERATED_DIR / "dev"
    if not (dev / "claims.json").is_file():
        generator.generate_split("dev", dev)
    report = measure(dev)
    out = config.RESULTS_DIR / "eval" / "zone-dev.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    logger.info("honest dev cases: %s", {k: v for k, v in report["honest_cases"].items() if k != "claim_ids"})
    for family, s in report["variants"].items():
        logger.info("%s: %s", family, {k: v for k, v in s.items() if k != "misses"})


if __name__ == "__main__":
    main()
