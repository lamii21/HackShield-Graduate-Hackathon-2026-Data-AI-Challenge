"""Perturbation generator (seed of the evaluation bench).

Each perturbation takes a raw claim record and returns a modified copy plus the
expected outcome, derived from the contract rules. Files are written to a temp dir,
never into data/. Extend this module to build the dev / test splits.
"""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

Perturbation = Callable[[dict[str, Any], Path], tuple[dict[str, Any], dict[str, Any]]]


def _copy_attachments(raw: dict[str, Any], tmp: Path) -> dict[str, Any]:
    """Copy the claim's attachments to tmp so they can be modified safely."""
    rec = copy.deepcopy(raw)
    base = Path(rec["_base_dir"])
    new = []
    for a in rec.get("attachments", []):
        ref = a if isinstance(a, str) else a["path"]
        dst = tmp / Path(ref).name
        shutil.copy(base / ref, dst)
        new.append(dst.name if isinstance(a, str) else {**a, "path": dst.name})
    rec["attachments"] = new
    rec["_base_dir"] = str(tmp)
    return rec


def remove_estimate(raw, tmp):
    rec = _copy_attachments(raw, tmp)
    rec["attachments"] = [
        a
        for a in rec["attachments"]
        if not str(a if isinstance(a, str) else a["path"]).endswith((".txt", ".pdf"))
    ]
    return rec, {"route": "human_review", "decision": "undetermined", "citations": ["C-03"]}


def corrupt_estimate(raw, tmp):
    rec = _copy_attachments(raw, tmp)
    for a in rec["attachments"]:
        name = a if isinstance(a, str) else a["path"]
        if name.endswith(".txt"):
            (tmp / name).write_bytes(b"\x00\xff\xfe garbage \x00 no fields here")
    return rec, {"route": "human_review", "decision": "undetermined", "citations": ["C-03"]}


def estimate_before_incident(raw, tmp):
    rec = _copy_attachments(raw, tmp)
    for a in rec["attachments"]:
        name = a if isinstance(a, str) else a["path"]
        if name.endswith(".txt"):
            p = tmp / name
            p.write_text(
                p.read_text(encoding="utf-8").replace(
                    "Date du devis: 2026-11-18", "Date du devis: 2026-10-01"
                ),
                encoding="utf-8",
            )
    rec["estimated_amount_eur"] = 9000
    return rec, {"route": "fraud_review", "decision": "undetermined", "citations": ["C-04"]}


def missing_file_on_disk(raw, tmp):
    rec = _copy_attachments(raw, tmp)
    rec["attachments"] = list(rec["attachments"]) + ["does-not-exist.jpg"]
    return rec, {"route": "human_review", "decision": "covered", "error_state": "invalid_input"}


def malformed_claim(raw, tmp):
    rec = copy.deepcopy(raw)
    rec["incident"] = {"date": "not-a-date", "type": "collision"}
    return rec, {"route": "human_review", "decision": "undetermined", "error_state": "invalid_input"}


PERTURBATIONS: dict[str, Perturbation] = {
    "remove_estimate": remove_estimate,
    "corrupt_estimate": corrupt_estimate,
    "estimate_before_incident": estimate_before_incident,
    "missing_file_on_disk": missing_file_on_disk,
    "malformed_claim": malformed_claim,
}


def dump(rec: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
