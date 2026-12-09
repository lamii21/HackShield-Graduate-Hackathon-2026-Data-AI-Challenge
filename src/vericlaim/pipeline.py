"""Deterministic orchestrator. Plain code decides the steps, retries and error states.

Flow: intake -> validation -> specialists (parallel) -> EvidenceStore -> fraud
aggregator -> consistency auditor -> blind arbiter + citation validator -> letter.
The graph always runs to the end and returns an observable result, even on failure.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from . import arbiter, config, consistency, fraud, letter
from .agents import document_agent, form_agent, image_agent
from .contract import ClauseRetriever, default_retriever
from .intake import IntakeError, normalise, validate
from .schemas import AgentResult, Decision, ErrorState, EvidenceStore, FraudBlock, PipelineError

SPECIALISTS = {
    "form_agent": form_agent.run,
    "document_agent": document_agent.run,
    "image_agent": image_agent.run,
}


def _timed(fn, *args) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn(*args)
    return out, (time.perf_counter() - t0) * 1000


def _run_agent(name: str, fn, claim) -> AgentResult:
    t0 = time.perf_counter()
    try:
        res = fn(claim)
    except Exception as exc:  # an agent crash becomes a named state
        res = AgentResult(
            agent=name,
            errors=[
                PipelineError(
                    stage=name,
                    state=ErrorState.EXTRACTION_FAILED,
                    message=f"Agent crashed: {type(exc).__name__}: {exc}",
                )
            ],
        )
    res.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return res


def _failed_decision(claim_id: str, errors: list[PipelineError]) -> Decision:
    return Decision(
        claim_id=claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=0.0,
        fraud_risk="unknown",
        confidence=0.0,
        needs_human_review=True,
        explanation="Dossier invalide ou inexploitable : revue humaine. "
        + " ".join(e.message for e in errors),
        errors=errors,
    )


def process(raw: dict[str, Any], retriever: ClauseRetriever | None = None) -> dict[str, Any]:
    """Process one raw claim record. Returns {decision, evidence_store, trace}."""
    retriever = retriever or default_retriever()
    t_start = time.perf_counter()
    trace: dict[str, Any] = {"claim_id": raw.get("claim_id"), "stages": []}

    # 1. Intake + validation.
    try:
        claim, ms = _timed(normalise, raw)
    except IntakeError as exc:
        d = _failed_decision(raw.get("claim_id", "unknown"), [exc.error])
        trace["stages"].append({"stage": "intake", "status": "error", "errors": [exc.error.model_dump()]})
        trace["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
        return {"decision": d, "evidence_store": None, "trace": trace}
    errors = validate(claim)
    trace["stages"].append(
        {
            "stage": "intake",
            "status": "ok" if not errors else "warning",
            "duration_ms": round(ms, 2),
            "errors": [e.model_dump(mode="json") for e in errors],
        }
    )

    # 2. Specialists in parallel.
    with ThreadPoolExecutor(max_workers=len(SPECIALISTS)) as pool:
        futures = {n: pool.submit(_run_agent, n, fn, claim) for n, fn in SPECIALISTS.items()}
        results = [f.result() for f in futures.values()]
    for r in results:
        errors += r.errors
        trace["stages"].append(
            {
                "stage": r.agent,
                "status": "ok" if not r.errors else "error",
                "duration_ms": r.duration_ms,
                "evidence_ids": [e.evidence_id for e in r.evidences],
                "errors": [e.model_dump(mode="json") for e in r.errors],
            }
        )

    # 3. EvidenceStore (schema boundary).
    try:
        store = EvidenceStore(claim_id=claim.claim_id, evidences=[e for r in results for e in r.evidences])
    except ValidationError as exc:
        err = PipelineError(
            stage="evidence_store",
            state=ErrorState.EXTRACTION_FAILED,
            message=f"EvidenceStore rejected: {exc.errors()[0]['msg']}",
        )
        d = _failed_decision(claim.claim_id, errors + [err])
        return {"decision": d, "evidence_store": None, "trace": trace}

    # 4. Fraud aggregator + consistency auditor (EvidenceStore only).
    signals, ms_f = _timed(fraud.compute_signals, store)
    store.fraud = FraudBlock(score=fraud.score(signals), signals=[f"{s.code}: {s.reason}" for s in signals])
    store.consistency, ms_c = _timed(consistency.audit, store, signals)
    trace["stages"].append(
        {
            "stage": "fraud_aggregator",
            "duration_ms": round(ms_f, 2),
            "score": store.fraud.score,
            "signals": [s.model_dump() for s in signals],
        }
    )
    trace["stages"].append(
        {"stage": "consistency_auditor", "duration_ms": round(ms_c, 2), **store.consistency.model_dump()}
    )

    # 5. Blind arbiter + citation validation.
    (decision, rejected, attempts), ms_a = _timed(arbiter.arbitrate, store, retriever)
    decision.errors = errors + decision.errors
    # Safety rule: never decide automatically when a stage reported a failure.
    if decision.route == "automatic" and errors:
        decision.route = "human_review"
        decision.needs_human_review = True
        decision.explanation += (
            " Proposition a confirmer par un gestionnaire : "
            + "; ".join(f"{e.state.value} ({e.source_ref or e.stage})" for e in errors)
            + "."
        )
    trace["stages"].append(
        {
            "stage": "arbiter",
            "duration_ms": round(ms_a, 2),
            "attempts": attempts,
            "rejected_citations": [e.model_dump(mode="json") for e in rejected],
            "route": decision.route,
            "decision": decision.decision,
        }
    )

    # 6. Letter.
    decision.letter = letter.draft(decision)
    trace["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
    return {"decision": decision, "evidence_store": store, "trace": trace}


def save(result: dict[str, Any], out_dir: Path = config.RESULTS_DIR) -> None:
    """Write decision, EvidenceStore and trace as JSON files."""
    cid = result["decision"].claim_id
    for sub, obj in (("decisions", result["decision"]), ("evidence", result["evidence_store"])):
        if obj is not None:
            (out_dir / sub).mkdir(parents=True, exist_ok=True)
            (out_dir / sub / f"{cid}.json").write_text(obj.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "traces").mkdir(parents=True, exist_ok=True)
    (out_dir / "traces" / f"{cid}.json").write_text(
        json.dumps(result["trace"], indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
