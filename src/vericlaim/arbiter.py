"""Blind arbiter + citation validator.

The arbiter's inputs are, by construction, only the validated ``EvidenceStore`` and
the clause texts retrieved by the contract reasoner (``RetrievedClause``). It has no
access to claim files, attachments, the retriever or the contract file: the signature
``decide(store, clauses)`` accepts nothing else (``test_arbiter_signature_is_blind``),
and ``test_blind_arbiter_decides_without_raw_files`` in ``tests/test_traceability.py``
runs it with every raw file made unreadable.

Decision precedence (documented in docs/DECISIONS.md). The rule that fired is written
in ``Decision.rule``:

- R1-no-policy: no policy evidence -> undetermined / human_review (C-03)
- R2-exclusion: excluded peril -> not_covered / automatic (C-02)
- R2-uncovered-peril: peril absent from the coverage -> not_covered / automatic (C-01)
- R3-outside-period: incident outside the policy dates -> not_covered / automatic (C-01)
- R4-missing-evidence: missing required evidence -> undetermined / human_review (C-03),
  fraud risk unknown
- R5-fraud-review: material contradictions or high score -> undetermined / fraud_review
  (C-01, C-04)
- R6-human-review: ambiguity, medium score or low confidence -> undetermined / human_review
- R7-covered: otherwise -> covered / automatic (C-01, C-05)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from . import config
from .fraud import SEVERITY_ORDER, risk_level
from .schemas import (
    CitationCheck,
    CitationReport,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    PipelineError,
    RetrievedClause,
    Statement,
)

Generator = Callable[[EvidenceStore, list[RetrievedClause]], Decision]


def clause_for(clauses: list[RetrievedClause], tag: str) -> str:
    """Id of the best clause retrieved for a decision topic.

    Raises:
        LookupError: If the contract reasoner returned nothing for this topic.
    """
    tagged = sorted((c for c in clauses if c.query_tag == tag), key=lambda c: c.rank)
    if not tagged:
        raise LookupError(f"No clause retrieved for topic '{tag}'")
    return tagged[0].clause.clause_id


def decide(store: EvidenceStore, clauses: list[RetrievedClause]) -> Decision:
    """Deterministic, rule-based arbitration over the EvidenceStore and retrieved clauses only.

    Args:
        store: The validated EvidenceStore (evidences, fraud block, consistency block).
        clauses: Clauses retrieved for this claim, tagged by decision topic.

    Returns:
        A decision whose every statement cites evidence ids and clause ids.
    """
    st: list[Statement] = []
    score = store.fraud.score
    risk = risk_level(score)

    itype = store.first("incident_type")
    cov = store.first("policy_coverage")
    period = store.first("policy_period")
    ded = store.first("policy_deductible")
    amount = store.first("estimate_amount")
    images = store.find("damage", "image")
    incident_type = itype.attributes["incident_type"] if itype else "unknown"

    def make(rule: str, decision: str, route: str, conf: float, eligible=None, fraud_risk=risk) -> Decision:
        cites = sorted({c for s in st for c in s.citations})
        return Decision(
            claim_id=store.claim_id,
            decision=decision,
            route=route,
            fraud_score=score,
            fraud_risk=fraud_risk,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=eligible,
            citations=cites,
            confidence=round(conf, 2),
            needs_human_review=route != "automatic",
            explanation=" ".join(s.text for s in st),
            statements=list(st),
            rule=rule,
        )

    # R1. No policy -> cannot decide.
    if cov is None or itype is None:
        st.append(
            Statement(
                text=f"Aucune police exploitable n'est associee au dossier "
                f"(sinistre {incident_type}) : transmission a un gestionnaire.",
                citations=[clause_for(clauses, "evidence")] + ([itype.evidence_id] if itype else []),
            )
        )
        return make("R1-no-policy", "undetermined", "human_review", 0.5, fraud_risk="unknown")

    coverage = cov.attributes.get("coverage", [])
    # R2. Exclusion / uncovered peril.
    needed = config.COVERAGE_FOR_INCIDENT.get(incident_type)
    excluded = incident_type in config.EXCLUDED_TYPES
    if excluded or needed not in coverage:
        reason = (
            "est exclu de la garantie collision_damage"
            if excluded
            else f"necessite la garantie {needed}, absente"
        )
        st.append(
            Statement(
                text=f"Le sinistre de type {incident_type} {reason} ; la police couvre "
                f"{', '.join(coverage) or 'aucune garantie'}.",
                citations=[
                    itype.evidence_id,
                    cov.evidence_id,
                    clause_for(clauses, "exclusion" if excluded else "collision"),
                ],
            )
        )
        rule = "R2-exclusion" if excluded else "R2-uncovered-peril"
        return make(rule, "not_covered", "automatic", 0.95)

    # R3. Outside policy period.
    if period and not period.attributes.get("incident_in_period"):
        st.append(
            Statement(
                text=f"L'incident est hors de la periode de la police "
                f"({period.attributes['effective_from']} - {period.attributes['effective_to']}).",
                citations=[period.evidence_id, clause_for(clauses, "collision")],
            )
        )
        return make("R3-outside-period", "not_covered", "automatic", 0.9)

    # R4. Missing required evidence (repair estimate or usable damage photo).
    missing = []
    if amount is None:
        missing.append("devis de reparation exploitable")
    if not images:
        missing.append("photo exploitable du dommage")
    if missing:
        st.append(
            Statement(
                text=f"Pieces manquantes ou inexploitables : {', '.join(missing)}. Une piece manquante "
                f"ne prouve pas une fraude ; le dossier ({incident_type}) va en revue humaine.",
                citations=[itype.evidence_id, clause_for(clauses, "evidence")],
            )
        )
        return make("R4-missing-evidence", "undetermined", "human_review", 0.6, fraud_risk="unknown")

    # R5. Material contradictions / high risk -> fraud review (never an accusation).
    issues = store.consistency.details
    if store.consistency.status == "inconsistent" or risk == "high":
        signal_ids = sorted({i for issue in issues for i in issue.evidence_ids})
        st.append(
            Statement(
                text=f"Sinistre {incident_type} avec contradictions materielles entre les pieces "
                f"(score de risque {score:g}) : "
                + " ; ".join(f"{i.code}: {i.description.rstrip('.')}" for i in issues)
                + ". Un signal n'est pas une preuve de fraude : revue fraude requise.",
                citations=[itype.evidence_id, clause_for(clauses, "collision"), clause_for(clauses, "fraud")]
                + signal_ids,
            )
        )
        return make("R5-fraud-review", "undetermined", "fraud_review", 0.8)

    # R6. Ambiguity, medium risk or low confidence -> human review.
    key = [itype, cov, amount, *images]
    low = [e for e in key if e.confidence < config.MIN_KEY_EVIDENCE_CONFIDENCE]
    if store.consistency.status == "ambiguous" or risk == "medium" or low:
        detail = "".join(
            f" ; confiance faible ({e.confidence:g}) sur {e.evidence_id} : {(support_values(e) or ['-'])[0]}"
            for e in low
        )
        st.append(
            Statement(
                text=f"Dossier {incident_type} ambigu (statut {store.consistency.status}, risque "
                f"{risk}){detail} : revue humaine.",
                citations=[itype.evidence_id, clause_for(clauses, "fraud")] + [e.evidence_id for e in low],
            )
        )
        return make("R6-human-review", "undetermined", "human_review", 0.6)

    # R7. Covered.
    est = amount.attributes["amount_eur"]
    deductible = ded.attributes["deductible_eur"] if ded else 0.0
    eligible = max(est - deductible, 0.0)
    worst = max(images, key=lambda e: SEVERITY_ORDER.index(e.attributes.get("severity", "none")))
    st.append(
        Statement(
            text=f"Le sinistre {incident_type} est couvert par la garantie {needed}"
            + (
                f", dans la periode de la police ({period.attributes['effective_from']} - "
                f"{period.attributes['effective_to']})"
                if period
                else ""
            )
            + f" ; dommage observe de gravite {worst.attributes['severity']}.",
            citations=[itype.evidence_id, cov.evidence_id, worst.evidence_id]
            + ([period.evidence_id] if period else [])
            + [clause_for(clauses, "collision")],
        )
    )
    st.append(
        Statement(
            text=f"Montant eligible : devis de {est:g} EUR moins la franchise de {deductible:g} EUR "
            f"= {eligible:g} EUR.",
            citations=[amount.evidence_id]
            + ([ded.evidence_id] if ded else [])
            + [clause_for(clauses, "deductible")],
        )
    )
    conf = min(e.confidence for e in key)
    return make("R7-covered", "covered", "automatic", conf, eligible=eligible)


# --------------------------------------------------------------------------- #
# Citation validator (3 levels)
# --------------------------------------------------------------------------- #
def _scalars(value: Any) -> list[str]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, float):
        return [f"{value:g}"]
    if isinstance(value, (int, str)):
        return [str(value)]
    if isinstance(value, list):
        return [s for v in value for s in _scalars(v)]
    return []


def support_values(evidence: Evidence) -> list[str]:
    """Attribute values that can support a statement (the ``field`` tag is not a value)."""
    return [v for key, attr in evidence.attributes.items() if key != "field" for v in _scalars(attr)]


def check_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[CitationCheck]:
    """Check every citation of every statement.

    Level 1: the evidence id exists in the EvidenceStore. Level 2: the clause exists in
    the contract. Level 3: the evidence supports the statement (one of its attribute
    values appears in the statement text).
    """
    checks: list[CitationCheck] = []
    for i, s in enumerate(decision.statements):
        for c in s.citations:
            if c.startswith("ev-"):
                ev = store.get(c)
                if ev is None:
                    checks.append(
                        CitationCheck(
                            statement_index=i,
                            citation=c,
                            level_failed=1,
                            message=f"L1: evidence '{c}' not in EvidenceStore.",
                        )
                    )
                    continue
                values = support_values(ev)
                if values and not any(v in s.text for v in values):
                    checks.append(
                        CitationCheck(
                            statement_index=i,
                            citation=c,
                            level_failed=3,
                            message=f"L3: '{c}' does not support: {s.text[:80]}",
                        )
                    )
                    continue
            elif c not in clause_ids:
                checks.append(
                    CitationCheck(
                        statement_index=i,
                        citation=c,
                        level_failed=2,
                        message=f"L2: clause '{c}' not in contract.",
                    )
                )
                continue
            checks.append(CitationCheck(statement_index=i, citation=c))
    return checks


def validate_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[PipelineError]:
    """Failed citation checks as ``citation_invalid`` pipeline errors (empty when all pass)."""
    return [
        PipelineError(stage="citation_validator", state=ErrorState.CITATION_INVALID, message=c.message)
        for c in check_citations(decision, store, clause_ids)
        if c.level_failed is not None
    ]


def arbitrate(
    store: EvidenceStore,
    clauses: list[RetrievedClause],
    clause_ids: set[str],
    generator: Generator = decide,
    max_attempts: int = 2,
) -> tuple[Decision, list[PipelineError], int]:
    """Run the arbiter, reject invalid outputs, retry, then fall back to human review.

    An output is rejected when it does not match the Decision schema (for example a
    malformed citation) or when any citation fails the 3-level check. Every rejection
    is kept and returned, so it stays observable in the decision and the trace.

    Returns:
        (decision, rejected errors, attempts). The decision carries its CitationReport.
    """
    rejected: list[PipelineError] = []
    for attempt in range(1, max_attempts + 1):
        try:
            d = generator(store, clauses)
        except (ValidationError, LookupError) as exc:
            first_line = str(exc).splitlines()[0][:120]
            rejected.append(
                PipelineError(
                    stage="arbiter",
                    state=ErrorState.CITATION_INVALID,
                    message=f"schema: invalid arbiter output ({type(exc).__name__}): {first_line}",
                )
            )
            continue
        checks = check_citations(d, store, clause_ids)
        failed = [c for c in checks if c.level_failed is not None]
        if not failed:
            d.citation_report = CitationReport(checks=checks, attempts=attempt, rejected_attempts=attempt - 1)
            return d, rejected, attempt
        rejected += [
            PipelineError(stage="citation_validator", state=ErrorState.CITATION_INVALID, message=c.message)
            for c in failed
        ]
    fallback = Decision(
        claim_id=store.claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=store.fraud.score,
        fraud_risk="unknown",
        fraud_signals=store.fraud.signals,
        citations=[],
        confidence=0.0,
        needs_human_review=True,
        explanation="Sortie de l'arbitre rejetee (citations invalides) : revue humaine.",
        errors=rejected,
        state=ErrorState.CITATION_INVALID,
        rule="R0-citation-fallback",
        citation_report=CitationReport(attempts=max_attempts, rejected_attempts=max_attempts),
    )
    return fallback, rejected, max_attempts
