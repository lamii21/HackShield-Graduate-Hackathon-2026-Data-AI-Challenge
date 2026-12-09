"""Evaluation of the pipeline on a generated split (dev or test).

For every case the pipeline runs on the claim files only. Its output is then compared
with ``labels.json``:

- outcome: decision, route, required citations, eligible amount, named states;
- each stage against field-level truth (form, document, image, fraud/consistency,
  contract retrieval), so a wrong outcome is attributed to the first stage that went
  wrong ("errors by pipeline stage");
- fraud review as a detector of the injected contradiction patterns (precision,
  recall, F1, confusion matrix, score distribution, false positive/negative examples).

A fraud pattern here is a contradiction we injected (estimate dated before the
incident, inflated declared amount). It is a label for the detector, not a proof of
fraud, and it says nothing about the claimant's intent. The detector is scored on the
patterns that remain observable (label route ``fraud_review``). A pattern hidden by a
missing or unreadable document cannot be seen; those are counted apart.
"""

from __future__ import annotations

import json
import logging
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from .. import intake, pipeline
from ..schemas import EvidenceStore

STAGES = [
    "intake",
    "form_agent",
    "document_agent",
    "image_agent",
    "fraud_consistency",
    "contract_reasoner",
    "arbiter",
]
MATERIAL_CODES = {"estimate_before_incident", "amount_mismatch"}
MINOR_CODES = {"severity_mismatch", "declared_damage_not_visible"}
ROUTES = ["automatic", "human_review", "fraud_review"]

# pypdf logs a warning for every corrupt PDF the perturbations create; the pipeline
# already turns them into named extraction_failed states.
logging.getLogger("pypdf").setLevel(logging.ERROR)


def load_split(split_dir: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Raw claim records (pipeline input) and labels (ground truth), keyed by claim_id."""
    raws = intake.load_synthetic_claims(split_dir / "claims.json", split_dir / "policies.json")
    labels = {
        lb["claim_id"]: lb for lb in json.loads((split_dir / "labels.json").read_text(encoding="utf-8"))
    }
    return raws, labels


# --------------------------------------------------------------------------- #
# Stage checks: each returns a list of readable problems (empty = stage correct)
# --------------------------------------------------------------------------- #
def check_intake(expected: dict[str, Any], states: set[str]) -> list[str]:
    want = "invalid_input" in expected["states"]
    got = "invalid_input" in states
    if want == got:
        return []
    return ["invalid_input expected but not raised" if want else "unexpected invalid_input"]


def check_form(store: EvidenceStore, truth: dict[str, Any]) -> list[str]:
    problems = []
    pairs = [
        ("incident_date", "incident_date", truth["incident_date"]),
        ("incident_type", "incident_type", truth["incident_type"]),
        ("declared_amount", "amount_eur", truth["declared_amount"]),
        ("incident_description", "declared_severity", truth["declared_severity"]),
    ]
    for field, attr, want in pairs:
        ev = store.first(field)
        got = ev.attributes.get(attr) if ev else None
        if got != want:
            problems.append(f"{field}.{attr}: got {got!r}, expected {want!r}")
    return problems


def check_document(store: EvidenceStore, truth: dict[str, Any]) -> list[str]:
    est = truth["estimate"]
    amount = store.first("estimate_amount")
    when = store.first("estimate_date")
    if est is None or not est["readable"]:
        return ["estimate evidence extracted from a missing/unreadable document"] if amount else []
    problems = []
    got_amount = amount.attributes.get("amount_eur") if amount else None
    if got_amount is None or abs(got_amount - est["amount_eur"]) > 0.5:
        problems.append(f"estimate_amount: got {got_amount!r}, expected {est['amount_eur']!r}")
    got_date = when.attributes.get("estimate_date") if when else None
    if got_date != est["date"]:
        problems.append(f"estimate_date: got {got_date!r}, expected {est['date']!r}")
    return problems


def check_images(store: EvidenceStore, truth: dict[str, Any]) -> list[str]:
    problems = []
    by_file = {Path(e.source_ref).name: e for e in store.find("damage", "image")}
    for photo in truth["photos"]:
        ev = by_file.get(photo["file"])
        if not photo["usable"]:
            if ev is not None:
                problems.append(f"{photo['file']}: unusable photo accepted")
            continue
        if ev is None:
            problems.append(f"{photo['file']}: usable photo rejected")
            continue
        detected = ev.attributes.get("damage_detected")
        severity = ev.attributes.get("severity")
        if detected != (photo["damage"] != "none") or severity != photo["damage"]:
            problems.append(f"{photo['file']}: got {severity!r}, expected {photo['damage']!r}")
    return problems


def check_fraud(store: EvidenceStore, expected: dict[str, Any]) -> list[str]:
    signals = expected.get("signals")
    if signals is None:  # the case is decided before contradictions matter
        return []
    codes = {s.code for s in store.fraud.details}
    got_material = sorted(codes & MATERIAL_CODES)
    got_minor = sorted(codes & MINOR_CODES)
    problems = []
    if got_material != signals["material"]:
        problems.append(f"material signals: got {got_material}, expected {signals['material']}")
    if got_minor != signals["minor"]:
        problems.append(f"minor signals: got {got_minor}, expected {signals['minor']}")
    return problems


def check_retrieval(retrieved: list[str], expected: dict[str, Any]) -> list[str]:
    missing = sorted(set(expected["required_citations"]) - set(retrieved))
    return [f"clauses not retrieved: {missing}"] if missing else []


def field_matches(store: EvidenceStore | None, truth: dict[str, Any]) -> dict[str, list[bool]]:
    """Exact match of every extracted field against the ground truth (one entry per field instance).

    A field is scored only when the truth says it can be read: no estimate fields for a missing or
    unreadable estimate, no image fields for an unusable photo. A missing evidence counts as a miss.
    """
    out: dict[str, list[bool]] = {}
    if store is None:
        return out

    def attr(field: str, name: str) -> Any:
        ev = store.first(field)
        return ev.attributes.get(name) if ev else None

    out["form.incident_date"] = [attr("incident_date", "incident_date") == truth["incident_date"]]
    out["form.incident_type"] = [attr("incident_type", "incident_type") == truth["incident_type"]]
    out["form.declared_amount"] = [attr("declared_amount", "amount_eur") == truth["declared_amount"]]
    out["form.declared_severity"] = [
        attr("incident_description", "declared_severity") == truth["declared_severity"]
    ]
    est = truth["estimate"]
    if est is not None and est["readable"]:
        amount = attr("estimate_amount", "amount_eur")
        out["document.estimate_amount"] = [amount is not None and abs(amount - est["amount_eur"]) <= 0.5]
        out["document.estimate_date"] = [attr("estimate_date", "estimate_date") == est["date"]]
    by_file = {Path(e.source_ref).name: e for e in store.find("damage", "image")}
    for photo in truth["photos"]:
        if not photo["usable"]:
            continue
        ev = by_file.get(photo["file"])
        got = ev.attributes if ev else {}
        out.setdefault("image.damage_detected", []).append(
            got.get("damage_detected") == (photo["damage"] != "none")
        )
        out.setdefault("image.severity", []).append(got.get("severity") == photo["damage"])
    return out


def first_wrong_stage(stage_problems: dict[str, list[str]]) -> str:
    """First stage (pipeline order) with a problem; the arbiter if every input was right."""
    return next((s for s in STAGES[:-1] if stage_problems.get(s)), "arbiter")


# --------------------------------------------------------------------------- #
# Per-case evaluation
# --------------------------------------------------------------------------- #
def evaluate_case(raw: dict[str, Any], lab: dict[str, Any]) -> dict[str, Any]:
    """Run the pipeline on one claim and compare every stage with the labels."""
    res = pipeline.process(raw)
    d, store, trace = res["decision"], res["evidence_store"], res["trace"]
    exp, truth = lab["expected"], lab["truth"]
    states = {e.state.value for e in d.errors}
    retrieved = [
        r.removeprefix("clause:")
        for s in trace.stages
        if s.stage == "contract_reasoner"
        for r in s.output_refs
    ]
    problems: dict[str, list[str]] = {"intake": check_intake(exp, states)}
    if store is not None:
        problems.update(
            form_agent=check_form(store, truth),
            document_agent=check_document(store, truth),
            image_agent=check_images(store, truth),
            fraud_consistency=check_fraud(store, exp),
            contract_reasoner=check_retrieval(retrieved, exp),
        )
    report = d.citation_report
    outcome_ok = d.decision == exp["decision"] and d.route == exp["route"]
    citations_ok = set(exp["required_citations"]) <= set(d.citations)
    amount_ok = exp["eligible_amount_eur"] is None or d.eligible_amount_eur == exp["eligible_amount_eur"]
    return {
        "claim_id": d.claim_id,
        "scenario": lab["scenario"],
        "perturbation": lab["perturbation"],
        "held_out": lab["held_out"],
        "expected_decision": exp["decision"],
        "decision": d.decision,
        "expected_route": exp["route"],
        "route": d.route,
        "required_citations": exp["required_citations"],
        "citations": d.citations,
        "expected_eligible_amount_eur": exp["eligible_amount_eur"],
        "eligible_amount_eur": d.eligible_amount_eur,
        "fraud_pattern": exp["fraud_pattern"],
        "fraud_score": d.fraud_score,
        "fraud_risk": d.fraud_risk,
        "fraud_signals": [s.code for s in store.fraud.details] if store else [],
        "rule": d.rule,
        "state": getattr(d.state, "value", d.state),
        "error_states": sorted(states),
        "outcome_ok": outcome_ok,
        "citations_ok": citations_ok,
        "amount_ok": amount_ok,
        "invalid_citations": d.citation_report.rejected_attempts if d.citation_report else 0,
        "stage_problems": {k: v for k, v in problems.items() if v},
        "error_stage": None if outcome_ok else first_wrong_stage(problems),
        "stage_errors": {
            s.stage: sorted({e.state.value for e in s.errors}) for s in trace.stages if s.errors
        },
        "field_matches": field_matches(store, truth),
        "citation_levels_failed": [c.level_failed for c in report.checks] if report else [],
        "citation_attempts": report.attempts if report else 0,
        "schema_errors": sum(
            int(s.details.get("schema_errors", 0)) for s in trace.stages if s.stage == "explainer"
        ),
        "stage_ms": {s.stage: s.duration_ms for s in trace.stages},
        "latency_ms": trace.total_ms,
    }


def evaluate_split(split_dir: Path) -> list[dict[str, Any]]:
    """Evaluate every case of a generated split, in claim_id order."""
    raws, labels = load_split(split_dir)
    return [evaluate_case(raws[cid], labels[cid]) for cid in sorted(raws)]


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _p95(values: list[float]) -> float:
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))], 2) if s else 0.0


def auc(pos: list[float], neg: list[float]) -> float | None:
    """ROC AUC as the probability that a positive outscores a negative (ties count 1/2)."""
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 4)


def binary(y_true: list[bool], y_pred: list[bool]) -> dict[str, Any]:
    tp = sum(t and p for t, p in zip(y_true, y_pred, strict=True))
    fp = sum(p and not t for t, p in zip(y_true, y_pred, strict=True))
    fn = sum(t and not p for t, p in zip(y_true, y_pred, strict=True))
    tn = len(y_true) - tp - fp - fn
    precision, recall = _rate(tp, tp + fp), _rate(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision and recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1}


def _example(r: dict[str, Any]) -> dict[str, Any]:
    keys = ["claim_id", "scenario", "perturbation", "expected_route", "route", "fraud_score", "fraud_signals"]
    return {k: r[k] for k in keys} | {"stage_problems": r["stage_problems"]}


def split_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Every metric of RESULTS_EXPECTATIONS.md that a split can support."""
    n = len(rows)
    auto = [r for r in rows if r["route"] == "automatic"]
    confusion = {e: {p: 0 for p in ROUTES} for e in ROUTES}
    for r in rows:
        confusion[r["expected_route"]][r["route"]] += 1
    per_route = {
        route: {
            "precision": _rate(confusion[route][route], sum(confusion[e][route] for e in ROUTES)),
            "recall": _rate(confusion[route][route], sum(confusion[route].values())),
        }
        for route in ROUTES
    }
    with_cites = [r for r in rows if r["required_citations"]]
    covered = [r for r in rows if r["expected_decision"] == "covered" and r["decision"] == "covered"]

    fraud_true = [r["expected_route"] == "fraud_review" for r in rows]
    fraud_pred = [r["route"] == "fraud_review" for r in rows]
    scores_pos = [r["fraud_score"] for r, t in zip(rows, fraud_true, strict=True) if t]
    scores_neg = [r["fraud_score"] for r, t in zip(rows, fraud_true, strict=True) if not t]

    errors = [r for r in rows if not r["outcome_ok"]]
    stage_counts = Counter(r["error_stage"] for r in errors)
    stage_problem_rate = {
        s: _rate(sum(bool(r["stage_problems"].get(s)) for r in rows), n) for s in STAGES[:-1]
    }
    agent_failures = Counter(stage for r in rows for stage in r["stage_errors"])

    def acc_by(key: str) -> dict[str, dict[str, Any]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            groups.setdefault(str(r[key] or "none"), []).append(r)
        return {
            g: {"n": len(v), "outcome_accuracy": _rate(sum(x["outcome_ok"] for x in v), len(v))}
            for g, v in sorted(groups.items())
        }

    lat = [r["latency_ms"] for r in rows]
    held = [r for r in rows if r["held_out"]]
    fields: dict[str, list[bool]] = {}
    for r in rows:
        for name, hits in r.get("field_matches", {}).items():
            fields.setdefault(name, []).extend(hits)
    levels = [lv for r in rows for lv in r.get("citation_levels_failed", [])]
    stage_ms: dict[str, list[float]] = {}
    for r in rows:
        for stage, ms in r.get("stage_ms", {}).items():
            stage_ms.setdefault(stage, []).append(ms)
    return {
        "n": n,
        "outcome_accuracy": _rate(sum(r["outcome_ok"] for r in rows), n),
        "decision_accuracy": _rate(sum(r["decision"] == r["expected_decision"] for r in rows), n),
        "route_accuracy": _rate(sum(r["route"] == r["expected_route"] for r in rows), n),
        "route_confusion": confusion,
        "route_precision_recall": per_route,
        "automatic_decisions": len(auto),
        "automatic_precision": _rate(sum(r["outcome_ok"] for r in auto), len(auto)),
        "wrong_automatic_decisions": [r["claim_id"] for r in auto if not r["outcome_ok"]],
        "human_review_rate": _rate(n - len(auto), n),
        # How much of that rate the scenario mix imposes, and how much is the pipeline's own caution.
        "expected_review_n": n - sum(confusion["automatic"].values()),
        "expected_review_rate": _rate(n - sum(confusion["automatic"].values()), n),
        "expected_automatic_n": sum(confusion["automatic"].values()),
        "unneeded_review_n": sum(confusion["automatic"].values()) - confusion["automatic"]["automatic"],
        "unneeded_review_rate": _rate(
            sum(confusion["automatic"].values()) - confusion["automatic"]["automatic"],
            sum(confusion["automatic"].values()),
        ),
        "required_citation_recall": _rate(sum(r["citations_ok"] for r in with_cites), len(with_cites)),
        "invalid_citation_rate": _rate(sum(r["invalid_citations"] > 0 for r in rows), n),
        "decisions_without_valid_citation": sum(r["rule"] == "R0-citation-fallback" for r in rows),
        "eligible_amount_accuracy": _rate(sum(r["amount_ok"] for r in covered), len(covered)),
        "fraud_review_detection": binary(fraud_true, fraud_pred),
        "fraud_score_auc": auc(scores_pos, scores_neg),
        "fraud_false_positives": [
            _example(r) for r, t, p in zip(rows, fraud_true, fraud_pred, strict=True) if p and not t
        ][:5],
        "fraud_false_negatives": [
            _example(r) for r, t, p in zip(rows, fraud_true, fraud_pred, strict=True) if t and not p
        ][:5],
        "fraud_patterns_hidden_by_missing_evidence": sum(
            r["fraud_pattern"] and r["expected_route"] != "fraud_review" for r in rows
        ),
        "errors_by_stage": {s: stage_counts.get(s, 0) for s in STAGES},
        "stage_problem_rate": stage_problem_rate,
        "agent_failure_rate": {k: _rate(v, n) for k, v in sorted(agent_failures.items())},
        "by_scenario": acc_by("scenario"),
        "by_perturbation": acc_by("perturbation"),
        "held_out_outcome_accuracy": _rate(sum(r["outcome_ok"] for r in held), len(held)),
        "latency_ms_mean": round(statistics.mean(lat), 2) if lat else 0.0,
        "latency_ms_p95": _p95(lat),
        "estimated_cost_eur_per_claim": 0.0,
        "field_exact_match": {
            name: {"n": len(hits), "exact_match": _rate(sum(hits), len(hits))}
            for name, hits in sorted(fields.items())
        },
        "citations": {
            "cited": len(levels),
            "exist_rate": _rate(sum(lv != 1 for lv in levels), len(levels)),
            "support_rate": _rate(sum(lv is None for lv in levels), len(levels)),
            "failed_by_level": {f"l{k}": sum(lv == k for lv in levels) for k in (1, 2, 3)},
            "rejected_attempts": sum(r["invalid_citations"] for r in rows),
            "regenerations": sum(max(r.get("citation_attempts", 1) - 1, 0) for r in rows),
            "schema_errors": sum(r.get("schema_errors", 0) for r in rows),
            "note": "checks of the decisions as delivered; rejected attempts are counted separately",
        },
        "stage_latency_ms_mean": {
            stage: round(statistics.mean(v), 2) for stage, v in sorted(stage_ms.items()) if v
        },
    }
