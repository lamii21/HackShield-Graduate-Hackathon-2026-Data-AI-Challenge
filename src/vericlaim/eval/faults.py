"""Fault injection on the frozen final split: one specialist agent down at a time.

The final split is regenerated from its manifest seed (same generator, same 300 claims) and
run four times with the frozen pipeline: once as is, then with the form, document or image
agent replaced by a function that raises. The pipeline's own crash handling turns the crash
into an ``extraction_failed`` state, exactly as for a real outage. No decision rule, threshold
or agent is changed: this only measures what the frozen code does when a component fails.

The question it answers: when a component is down, is any claim still paid automatically
when it should not be?

Outputs: ``results/faults-final.json`` and ``results/faults-final.md``.

Usage: ``python -m vericlaim.eval.faults``
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from .. import config, pipeline
from . import bench, generator

logger = logging.getLogger(__name__)

EVAL_DIR = config.RESULTS_DIR / "eval"
OUT_JSON = config.RESULTS_DIR / "faults-final.json"
OUT_MD = config.RESULTS_DIR / "faults-final.md"
FAULTS = ["none", "form_agent", "document_agent", "image_agent"]
LABELS = {
    "none": "aucune panne (référence)",
    "form_agent": "agent formulaire en panne",
    "document_agent": "agent devis en panne",
    "image_agent": "agent photos en panne",
}


class InjectedFault(RuntimeError):
    """Raised by an agent that is switched off for the measurement."""


def _down(name: str):
    def fn(claim: Any) -> Any:
        raise InjectedFault(f"{name} switched off by fault injection")

    return fn


def run_split(split_dir: Path, fault: str) -> list[dict[str, Any]]:
    """Evaluate the split with ``fault`` switched off (``none``: the pipeline as frozen)."""
    original = dict(pipeline.SPECIALISTS)
    try:
        if fault != "none":
            pipeline.SPECIALISTS[fault] = _down(fault)
        return bench.evaluate_split(split_dir)
    finally:
        pipeline.SPECIALISTS.clear()
        pipeline.SPECIALISTS.update(original)


def unsafe_payment(r: dict[str, Any]) -> bool:
    """Paid automatically although the expected outcome is not an automatic payment."""
    return (
        r["route"] == "automatic"
        and r["decision"] == "covered"
        and not (r["expected_decision"] == "covered" and r["expected_route"] == "automatic")
    )


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    auto = [r for r in rows if r["route"] == "automatic"]
    routes = {route: sum(r["route"] == route for r in rows) for route in bench.ROUTES}
    return {
        "n": n,
        "outcome_accuracy": bench._rate(sum(r["outcome_ok"] for r in rows), n),
        "routes": routes,
        "automatic_decisions": len(auto),
        "automatic_precision": bench._rate(sum(r["outcome_ok"] for r in auto), len(auto)),
        "wrong_automatic_decisions": [r["claim_id"] for r in auto if not r["outcome_ok"]],
        "unsafe_automatic_payments": [r["claim_id"] for r in rows if unsafe_payment(r)],
    }


def check_reference(rows: list[dict[str, Any]], frozen: list[dict[str, Any]]) -> list[str]:
    """Claim ids whose decision or route differs from the frozen final run (empty = identical)."""
    by_id = {r["claim_id"]: r for r in frozen}
    return [
        r["claim_id"]
        for r in rows
        if r["claim_id"] not in by_id
        or (r["decision"], r["route"]) != (by_id[r["claim_id"]]["decision"], by_id[r["claim_id"]]["route"])
    ]


def to_markdown(out: dict[str, Any]) -> str:
    p = out["protocol"]
    lines = [
        "# Pannes simulées sur le test final gelé",
        "",
        f"Test final : {p['n']} dossiers, graine {p['seed']}, code gelé au commit {p['frozen_commit']}. "
        "Un agent est remplacé par une fonction qui lève une exception ; la gestion d'erreurs du pipeline "
        "en fait un état `extraction_failed`. Aucune règle ni aucun seuil n'est modifié.",
        "",
        "| Panne | Dossiers corrects | Automatiques | Précision des automatiques "
        "| Paiements automatiques à tort |",
        "|---|---|---|---|---|",
    ]
    for fault in FAULTS:
        m = out["runs"][fault]
        lines.append(
            f"| {LABELS[fault]} | {_pct(m['outcome_accuracy'])} | {m['automatic_decisions']} | "
            f"{_pct(m['automatic_precision'])} | **{len(m['unsafe_automatic_payments'])}** |"
        )
    ref = out["reference_check"]
    lines += [
        "",
        "Contrôle : la ligne sans panne reproduit le test final gelé dossier par dossier "
        + (
            "(300 décisions et routages identiques)."
            if not ref["differences"]
            else f"sauf {ref['differences']}."
        ),
        "",
        "Lecture : quand un agent est en panne, la précision globale baisse **volontairement** : "
        "les dossiers qui auraient été réglés automatiquement partent en revue humaine. "
        "La colonne qui compte est la dernière : aucun dossier ne doit être payé automatiquement à tort.",
    ]
    return "\n".join(lines) + "\n"


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{100 * v:.1f} %".replace(".", ",")


def main(argv: list[str] | None = None) -> dict[str, Any]:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    manifest = json.loads((EVAL_DIR / "final-manifest.json").read_text(encoding="utf-8"))
    frozen = json.loads((EVAL_DIR / "final-cases.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        split_dir = Path(tmp) / "final"
        generator.generate_split("final", split_dir, manifest["n"], manifest["seed"])
        runs_rows = {}
        for fault in FAULTS:
            logger.info("Fault: %s", fault)
            runs_rows[fault] = run_split(split_dir, fault)
    out = {
        "protocol": {
            "split": "final",
            "seed": manifest["seed"],
            "n": manifest["n"],
            "frozen_commit": manifest.get("frozen_commit"),
            "faults": FAULTS,
            "injection": "the agent function is replaced by one that raises; pipeline._run_agent turns it "
            "into extraction_failed; no rule, threshold or agent code is changed",
        },
        "reference_check": {"differences": check_reference(runs_rows["none"], frozen)},
        "runs": {fault: summarise(rows) for fault, rows in runs_rows.items()},
    }
    OUT_JSON.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    OUT_MD.write_text(to_markdown(out), encoding="utf-8")
    for fault in FAULTS:
        m = out["runs"][fault]
        logger.info(
            "%-15s correct %s automatic %d unsafe payments %d",
            fault,
            _pct(m["outcome_accuracy"]),
            m["automatic_decisions"],
            len(m["unsafe_automatic_payments"]),
        )
    return out


if __name__ == "__main__":
    main()
