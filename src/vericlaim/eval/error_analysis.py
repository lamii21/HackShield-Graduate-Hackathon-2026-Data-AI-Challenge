"""Error analysis: real examples from an evaluated split, each with its saved trace.

Categories, all read from ``results/eval/<split>-cases.json`` (written by ``make eval``):

- correct decisions: a few correctly decided cases per expected route (first claim ids);
- wrong automatic decisions: decided automatically, but the expected outcome differs;
- fraud-review false positives: sent to fraud review when the expected route is another;
- fraud-review false negatives: expected in fraud review, sent elsewhere;
- safe failures: wrongly decided, but sent to a human instead of an automatic decision.

Every example is replayed through the pipeline and its trace saved to
``results/traces/<claim_id>.json``; the trace id (``run_id``) is printed next to the example.
The replayed decision must match the evaluated one, otherwise the example is flagged.

This file describes errors; it is never used to change rules or thresholds (those are tuned on
the dev split only, see ``make tune``).

Usage:
    python -m vericlaim.eval.error_analysis [--split test]
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from typing import Any

from .. import config, pipeline
from . import bench

logger = logging.getLogger(__name__)
EVAL_DIR = config.RESULTS_DIR / "eval"
TRACES_DIR = config.RESULTS_DIR / "traces"
CORRECT_PER_ROUTE = 2

CATEGORIES: dict[str, tuple[str, str]] = {
    "correct": (
        "Décisions correctes",
        "Décision et routage conformes aux labels ; quelques dossiers par routage attendu.",
    ),
    "wrong_automatic": (
        "Décisions automatiques fausses",
        "Décidées sans intervention humaine alors que le résultat attendu est différent : "
        "l'erreur la plus coûteuse.",
    ),
    "fraud_false_positive": (
        "Revue fraude : faux positifs",
        "Envoyés en revue fraude alors que le routage attendu est un autre : un assuré de bonne foi "
        "est retardé et soupçonné.",
    ),
    "fraud_false_negative": (
        "Revue fraude : faux négatifs",
        "Attendus en revue fraude, envoyés ailleurs.",
    ),
    "safe_failure": (
        "Échecs sûrs (envoyés à une personne)",
        "Mal décidés, mais routés vers une revue humaine au lieu d'une décision automatique.",
    ),
}


def categorise(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Sort evaluated cases into the categories above (a case may be in several)."""
    rows = sorted(rows, key=lambda r: r["claim_id"])
    out: dict[str, list[dict[str, Any]]] = {k: [] for k in CATEGORIES}
    taken: Counter[str] = Counter()
    for r in rows:
        if r["outcome_ok"]:
            if taken[r["expected_route"]] < CORRECT_PER_ROUTE:
                out["correct"].append(r)
                taken[r["expected_route"]] += 1
            continue
        if r["route"] == "automatic":
            out["wrong_automatic"].append(r)
        if r["route"] == "fraud_review" and r["expected_route"] != "fraud_review":
            out["fraud_false_positive"].append(r)
        if r["expected_route"] == "fraud_review" and r["route"] != "fraud_review":
            out["fraud_false_negative"].append(r)
        if r["route"] in ("human_review", "fraud_review"):
            out["safe_failure"].append(r)
    return out


def replay(split: str, claim_ids: set[str]) -> dict[str, dict[str, Any]]:
    """Run the pipeline again on the examples, save their traces, return a summary per claim."""
    split_dir = config.GENERATED_DIR / split
    if not (split_dir / "labels.json").is_file():
        raise FileNotFoundError(f"{split_dir} is missing: run `make eval` first")
    raws, _ = bench.load_split(split_dir)
    out = {}
    for cid in sorted(claim_ids):
        res = pipeline.process(raws[cid])
        trace = res["trace"]
        TRACES_DIR.mkdir(parents=True, exist_ok=True)
        (TRACES_DIR / f"{cid}.json").write_text(trace.model_dump_json(indent=2), encoding="utf-8")
        out[cid] = {
            "run_id": trace.run_id,
            "decision": res["decision"].decision,
            "route": res["decision"].route,
            "stages": [(s.stage, getattr(s.status, "value", s.status)) for s in trace.stages],
        }
    return out


def _example(r: dict[str, Any], rep: dict[str, Any]) -> dict[str, Any]:
    return {
        "claim_id": r["claim_id"],
        "trace_id": rep["run_id"],
        "trace": f"results/traces/{r['claim_id']}.json",
        "replay_matches": rep["decision"] == r["decision"] and rep["route"] == r["route"],
        "scenario": r["scenario"],
        "perturbation": r["perturbation"],
        "held_out": r["held_out"],
        "expected": f"{r['expected_decision']} / {r['expected_route']}",
        "obtained": f"{r['decision']} / {r['route']}",
        "rule": r["rule"],
        "fraud_score": r["fraud_score"],
        "fraud_risk": r["fraud_risk"],
        "fraud_signals": r["fraud_signals"],
        "error_states": r["error_states"],
        "error_stage": r["error_stage"],
        "stage_problems": r["stage_problems"],
        "stages_not_ok": [f"{s}: {st}" for s, st in rep["stages"] if st != "ok"],
    }


def build(split: str = "test") -> dict[str, Any]:
    """Categorised examples of one evaluated split, with replayed traces."""
    rows = json.loads((EVAL_DIR / f"{split}-cases.json").read_text(encoding="utf-8"))
    cats = categorise(rows)
    reps = replay(split, {r["claim_id"] for group in cats.values() for r in group})
    return {
        "split": split,
        "n": len(rows),
        "counts": {k: len(v) for k, v in cats.items()} | {"correct": sum(r["outcome_ok"] for r in rows)},
        "correct_examples": len(cats["correct"]),
        "examples": {k: [_example(r, reps[r["claim_id"]]) for r in v] for k, v in cats.items()},
    }


def to_markdown(report: dict[str, Any]) -> str:
    """French Markdown view of :func:`build`."""
    lines = [
        f"# Exemples d'erreurs : split {report['split']}",
        "",
        "<!-- Généré par python -m vericlaim.eval.error_analysis : ne pas éditer. -->",
        "",
        f"Dossiers évalués : {report['n']}. Source : `results/eval/{report['split']}-cases.json`. "
        "Chaque exemple est rejoué dans le pipeline ; sa trace complète est enregistrée dans "
        "`results/traces/<claim_id>.json` et son identifiant (`run_id`) est indiqué.",
        "",
        "Ce document décrit des erreurs ; il ne sert jamais à modifier une règle ou un seuil "
        "(réglage sur le split dev uniquement, `make tune`).",
        "",
        "| Catégorie | Dossiers |",
        "|---|---|",
    ]
    lines += [f"| {CATEGORIES[k][0]} | {n} |" for k, n in report["counts"].items()]
    lines += ["", f"Exemples de décisions correctes montrés : {report['correct_examples']}."]
    for key, examples in report["examples"].items():
        title, text = CATEGORIES[key]
        lines += ["", f"## {title}", "", text, ""]
        if not examples:
            lines.append("Aucun dossier dans cette catégorie.")
            continue
        for e in examples:
            perturbation = e["perturbation"] or "aucune"
            if e["held_out"]:
                perturbation += " (réservée au test)"
            signals = ", ".join(f"`{s}`" for s in e["fraud_signals"]) or "aucun"
            lines += [
                f"### {e['claim_id']}",
                "",
                f"- Trace : `{e['trace_id']}` ([{e['trace']}]({e['trace'].removeprefix('results/')}))"
                + ("" if e["replay_matches"] else " ; **le rejeu ne redonne pas la même décision**"),
                f"- Scénario : `{e['scenario']}` ; perturbation : {perturbation}",
                f"- Attendu : {e['expected']} ; obtenu : {e['obtained']} (règle `{e['rule']}`)",
                f"- Score de fraude : {e['fraud_score']} ({e['fraud_risk']}) ; signaux : {signals}",
            ]
            if e["error_states"]:
                lines.append(f"- États nommés : {', '.join(e['error_states'])}")
            if e["error_stage"]:
                lines.append(f"- Première étape fautive : `{e['error_stage']}`")
            for stage, problems in e["stage_problems"].items():
                lines.append(f"- Écart `{stage}` : {' ; '.join(problems)}")
            if e["stages_not_ok"]:
                lines.append(f"- Étapes non nominales dans la trace : {', '.join(e['stages_not_ok'])}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", default="test")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = build(args.split)
    suffix = "" if args.split == "test" else f"-{args.split}"
    (config.RESULTS_DIR / f"error_examples{suffix}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (config.RESULTS_DIR / f"error_examples{suffix}.md").write_text(to_markdown(report), encoding="utf-8")
    logger.info("Wrote results/error_examples%s.md: %s", suffix, report["counts"])


if __name__ == "__main__":
    main()
