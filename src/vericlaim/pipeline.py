"""Deterministic orchestrator. Plain code decides the steps, retries and error states.

Flow: intake -> validation -> specialists (parallel) -> EvidenceStore -> fraud
aggregator -> consistency auditor -> contract reasoner -> blind arbiter + citation
validator -> routing safety rule -> letter. The graph always runs to the end and
returns an observable result, even on failure. Every stage is recorded in a typed
``ClaimTrace`` saved to ``results/traces/<claim_id>.json``.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from . import __version__, arbiter, config, consistency, contract, fraud, letter
from .agents import document_agent, form_agent, image_agent
from .contract import ClauseRetriever, default_retriever
from .intake import IntakeError, normalise, validate
from .schemas import (
    AgentResult,
    ClaimTrace,
    Decision,
    ErrorState,
    EvidenceStore,
    PipelineError,
    StageTrace,
    dominant_state,
)

SPECIALISTS = {
    "form_agent": form_agent.run,
    "document_agent": document_agent.run,
    "image_agent": image_agent.run,
}


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def run_config(retrieval: str = "bm25") -> dict[str, Any]:
    """Settings that influence a decision, stored in every trace for replay.

    Args:
        retrieval: Mode of the clause retriever used for this run (``ClauseRetriever.mode``).
    """
    return {
        "version": __version__,
        "image_backend": config.IMAGE_BACKEND,
        "retrieval": retrieval,
        "fraud_method": fraud.METHOD,
        "fraud_thresholds": {"low_max": config.FRAUD_LOW_MAX, "high_min": config.FRAUD_HIGH_MIN},
        "amount_mismatch_ratio": config.AMOUNT_MISMATCH_RATIO,
        "new_policy_days": config.NEW_POLICY_DAYS,
        "late_report_days": config.LATE_REPORT_DAYS,
        "min_key_evidence_confidence": config.MIN_KEY_EVIDENCE_CONFIDENCE,
        "seed": config.SEED,
    }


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
    res.duration_ms = _ms(t0)
    return res


def _failed_decision(claim_id: str, rule: str, errors: list[PipelineError]) -> Decision:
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
        rule=rule,
    )


def _finalize(decision: Decision, upstream: list[PipelineError]) -> tuple[Decision, bool]:
    """Merge upstream errors, apply the safety rule and set the named state.

    Safety rule: never decide automatically when a stage reported a failure; the
    decision is kept as a proposal for a human. Any non-automatic route without a
    more severe error gets the ``needs_human_review`` state.

    Returns:
        The decision and whether the safety rule downgraded its route.
    """
    decision.errors = upstream + decision.errors
    downgraded = decision.route == "automatic" and bool(upstream)
    if downgraded:
        decision.route = "human_review"
        decision.needs_human_review = True
        decision.explanation += (
            " Proposition a confirmer par un gestionnaire : "
            + "; ".join(f"{e.state.value} ({e.source_ref or e.stage})" for e in upstream)
            + "."
        )
    state = dominant_state(decision.errors)
    if state == "ok" and decision.route != "automatic":
        state = ErrorState.NEEDS_HUMAN_REVIEW
    decision.state = state
    return decision, downgraded


def _finish(
    trace: ClaimTrace, decision: Decision, store: EvidenceStore | None, t_start: float
) -> dict[str, Any]:
    t0 = time.perf_counter()
    decision.letter = letter.draft(decision)
    trace.stages.append(
        StageTrace(stage="letter_writer", status="ok", duration_ms=_ms(t0), input_refs=["decision"])
    )
    trace.decision = decision.model_copy(deep=True)
    trace.total_ms = _ms(t_start)
    return {"decision": decision, "evidence_store": store, "trace": trace}


def process(raw: dict[str, Any], retriever: ClauseRetriever | None = None) -> dict[str, Any]:
    """Process one raw claim record.

    Args:
        raw: Claim record in either supported format (see ``intake``).
        retriever: Clause retriever; the default contract when None.

    Returns:
        ``{"decision": Decision, "evidence_store": EvidenceStore | None, "trace": ClaimTrace}``.
    """
    retriever = retriever or default_retriever()
    t_start = time.perf_counter()
    trace = ClaimTrace(
        claim_id=str(raw.get("claim_id") or "unknown"),
        run_id=uuid.uuid4().hex[:12],
        started_at=datetime.now(timezone.utc),
        config=run_config(retriever.mode),
    )

    # 1. Intake + validation.
    t0 = time.perf_counter()
    try:
        claim = normalise(raw)
    except IntakeError as exc:
        trace.stages.append(
            StageTrace(
                stage="intake",
                status="error",
                duration_ms=_ms(t0),
                input_refs=[str(raw.get("_source_file", "unknown"))],
                errors=[exc.error],
            )
        )
        decision, _ = _finalize(
            _failed_decision(trace.claim_id, "R0-invalid-input", [exc.error]), [exc.error]
        )
        return _finish(trace, decision, None, t_start)
    errors = validate(claim)
    trace.stages.append(
        StageTrace(
            stage="intake",
            status="warning" if errors else "ok",
            duration_ms=_ms(t0),
            input_refs=[claim.source_file] + [a.ref for a in claim.attachments],
            errors=errors,
        )
    )

    # 2. Specialists in parallel.
    with ThreadPoolExecutor(max_workers=len(SPECIALISTS)) as pool:
        futures = [pool.submit(_run_agent, n, fn, claim) for n, fn in SPECIALISTS.items()]
        results = [f.result() for f in futures]
    for r in results:
        errors += r.errors
        trace.stages.append(
            StageTrace(
                stage=r.agent,
                status="error" if r.errors else "ok",
                duration_ms=r.duration_ms,
                input_refs=r.input_refs,
                output_refs=[e.evidence_id for e in r.evidences],
                retries=r.retries,
                errors=r.errors,
                details={"backend": r.backend, "counters": r.counters},
            )
        )

    # 3. EvidenceStore (schema boundary).
    t0 = time.perf_counter()
    try:
        store = EvidenceStore(claim_id=claim.claim_id, evidences=[e for r in results for e in r.evidences])
    except ValidationError as exc:
        err = PipelineError(
            stage="evidence_store",
            state=ErrorState.EXTRACTION_FAILED,
            message=f"EvidenceStore rejected: {exc.errors()[0]['msg']}",
        )
        trace.stages.append(
            StageTrace(stage="evidence_store", status="error", duration_ms=_ms(t0), errors=[err])
        )
        decision, _ = _finalize(
            _failed_decision(claim.claim_id, "R0-evidence-store-rejected", [err]), errors + [err]
        )
        return _finish(trace, decision, None, t_start)
    trace.stages.append(
        StageTrace(
            stage="evidence_store",
            status="ok",
            duration_ms=_ms(t0),
            output_refs=[e.evidence_id for e in store.evidences],
        )
    )

    # 4. Fraud aggregator + consistency auditor (EvidenceStore only).
    t0 = time.perf_counter()
    store.fraud = fraud.aggregate(store)
    trace.stages.append(
        StageTrace(
            stage="fraud_aggregator",
            status="ok",
            duration_ms=_ms(t0),
            input_refs=["evidence_store"],
            details={
                "score": store.fraud.score,
                "method": store.fraud.method,
                "signals": [s.model_dump() for s in store.fraud.details],
            },
        )
    )
    t0 = time.perf_counter()
    store.consistency = consistency.audit(store)
    trace.stages.append(
        StageTrace(
            stage="consistency_auditor",
            status="ok",
            duration_ms=_ms(t0),
            input_refs=["evidence_store"],
            details={
                "status": store.consistency.status,
                "issues": [i.model_dump() for i in store.consistency.details],
            },
        )
    )

    # 5. Contract reasoner: retrieval happens before the arbiter.
    t0 = time.perf_counter()
    clauses = contract.retrieve(store, retriever)
    clause_refs = sorted({f"clause:{c.clause.clause_id}" for c in clauses})
    trace.stages.append(
        StageTrace(
            stage="contract_reasoner",
            status="ok",
            duration_ms=_ms(t0),
            input_refs=["evidence_store"],
            output_refs=clause_refs,
            details={
                "hits": [
                    {"tag": c.query_tag, "clause_id": c.clause.clause_id, "rank": c.rank, "score": c.score}
                    for c in clauses
                ]
            },
        )
    )

    # 6. Blind arbiter + citation validation (EvidenceStore + retrieved clauses only).
    t0 = time.perf_counter()
    decision, rejected, attempts = arbiter.arbitrate(store, clauses, retriever.ids())
    fell_back = decision.rule == "R0-citation-fallback"
    trace.stages.append(
        StageTrace(
            stage="arbiter",
            status="error" if fell_back else ("warning" if rejected else "ok"),
            duration_ms=_ms(t0),
            input_refs=["evidence_store", *clause_refs],
            output_refs=decision.citations,
            retries=attempts - 1,
            errors=rejected,
            details={"rule": decision.rule, "decision": decision.decision, "route": decision.route},
        )
    )

    # 7. Routing safety rule and named state.
    t0 = time.perf_counter()
    route_before = decision.route
    decision, downgraded = _finalize(decision, errors)
    trace.stages.append(
        StageTrace(
            stage="routing",
            status="warning" if downgraded else "ok",
            duration_ms=_ms(t0),
            input_refs=["decision"],
            details={
                "route_before": route_before,
                "route": decision.route,
                "state": getattr(decision.state, "value", decision.state),
            },
        )
    )
    return _finish(trace, decision, store, t_start)


def save(result: dict[str, Any], out_dir: Path = config.RESULTS_DIR) -> None:
    """Write decision, EvidenceStore and trace as JSON files under ``out_dir``."""
    cid = result["decision"].claim_id
    for sub, obj in (
        ("decisions", result["decision"]),
        ("evidence", result["evidence_store"]),
        ("traces", result["trace"]),
    ):
        if obj is not None:
            (out_dir / sub).mkdir(parents=True, exist_ok=True)
            (out_dir / sub / f"{cid}.json").write_text(obj.model_dump_json(indent=2), encoding="utf-8")
