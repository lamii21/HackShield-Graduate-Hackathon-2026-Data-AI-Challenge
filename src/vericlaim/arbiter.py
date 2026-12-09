"""Blind arbiter + citation validator.

The arbiter's inputs are, by construction, only the validated ``EvidenceStore`` and
the contract clauses. It has no access to claim files or attachments: its signature
does not accept paths, and ``test_blind_arbiter_decides_without_raw_files`` in
``tests/test_traceability.py`` checks it decides with all raw files made unreadable.

Decision precedence (documented in docs/DECISIONS.md):
1. no policy evidence            -> undetermined / human_review   (C-03)
2. excluded or uncovered peril   -> not_covered  / automatic      (C-02)
3. incident outside policy dates -> not_covered  / automatic      (C-01)
4. missing required evidence     -> undetermined / human_review   (C-03), fraud risk unknown
5. material contradictions / high fraud score -> undetermined / fraud_review (C-01, C-04)
6. ambiguity / medium score / low confidence  -> undetermined / human_review (C-04)
7. otherwise                     -> covered      / automatic      (C-01, C-05)
"""

from __future__ import annotations

import re
from collections.abc import Callable

from . import config
from .contract import ClauseRetriever
from .fraud import risk_level
from .schemas import Decision, ErrorState, EvidenceStore, PipelineError, Statement

# Retrieval queries: the clause ids are found by search, not hardcoded.
Q_COLLISION = "collision damage covered policy effective dates consistent"
Q_EXCLUSION = "mechanical failure excluded"
Q_EVIDENCE = "missing evidence description damage human review"
Q_FRAUD = "material contradictions fraud review"
Q_DEDUCTIBLE = "deductible subtracted eligible repair amount"


def _clause(retriever: ClauseRetriever, query: str) -> str:
    c = retriever.best(query)
    if c is None:
        raise LookupError(f"No clause found for query: {query}")
    return c.clause_id


def _strip_ids(issue: str) -> str:
    return re.sub(r"\s*\[ev-[^\]]*\]", "", issue).rstrip(".")


def _first(store: EvidenceStore, prefix: str, suffix: str = ""):
    return next(
        (e for e in store.evidences if e.evidence_id.startswith(prefix) and e.evidence_id.endswith(suffix)),
        None,
    )


def decide(store: EvidenceStore, retriever: ClauseRetriever) -> Decision:
    """Deterministic, rule-based arbitration over the EvidenceStore only."""
    st: list[Statement] = []
    score = store.fraud.score
    risk = risk_level(score)

    itype = store.get("ev-form-incident-type")
    cov = store.get("ev-policy-coverage")
    period = store.get("ev-policy-period")
    ded = store.get("ev-policy-deductible")
    amount = _first(store, "ev-doc", "-amount")
    images = store.by_prefix("ev-img-")
    incident_type = itype.attributes["incident_type"] if itype else "unknown"

    def make(decision, route, conf, eligible=None, fraud_risk=risk):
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
        )

    # 1. No policy -> cannot decide.
    if cov is None or itype is None:
        st.append(
            Statement(
                text=f"Aucune police exploitable n'est associee au dossier "
                f"(sinistre {incident_type}) : transmission a un gestionnaire.",
                citations=[_clause(retriever, Q_EVIDENCE)] + ([itype.evidence_id] if itype else []),
            )
        )
        return make("undetermined", "human_review", 0.5, fraud_risk="unknown")

    coverage = cov.attributes.get("coverage", [])
    # 2. Exclusion / uncovered peril.
    needed = config.COVERAGE_FOR_INCIDENT.get(incident_type)
    if incident_type in config.EXCLUDED_TYPES or needed not in coverage:
        reason = (
            "est exclu de la garantie collision_damage"
            if incident_type in config.EXCLUDED_TYPES
            else f"necessite la garantie {needed}, absente"
        )
        st.append(
            Statement(
                text=f"Le sinistre de type {incident_type} {reason} ; la police couvre "
                f"{', '.join(coverage) or 'aucune garantie'}.",
                citations=[
                    itype.evidence_id,
                    cov.evidence_id,
                    _clause(retriever, Q_EXCLUSION)
                    if incident_type in config.EXCLUDED_TYPES
                    else _clause(retriever, Q_COLLISION),
                ],
            )
        )
        return make("not_covered", "automatic", 0.95)

    # 3. Outside policy period.
    if period and not period.attributes.get("incident_in_period"):
        st.append(
            Statement(
                text=f"L'incident est hors de la periode de la police "
                f"({period.attributes['effective_from']} - {period.attributes['effective_to']}).",
                citations=[period.evidence_id, _clause(retriever, Q_COLLISION)],
            )
        )
        return make("not_covered", "automatic", 0.9)

    # 4. Missing required evidence (repair estimate or usable damage photo).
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
                citations=[itype.evidence_id, _clause(retriever, Q_EVIDENCE)],
            )
        )
        return make("undetermined", "human_review", 0.6, fraud_risk="unknown")

    # 5. Material contradictions / high risk -> fraud review (never an accusation).
    if store.consistency.status == "inconsistent" or risk == "high":
        signal_ids = sorted({i for s in store.consistency.issues for i in re.findall(r"ev-[a-z0-9-]+", s)})
        st.append(
            Statement(
                text=f"Sinistre {incident_type} avec contradictions materielles entre les pieces "
                f"(score de risque {score:g}) : "
                + " ; ".join(_strip_ids(i) for i in store.consistency.issues)
                + ". Un signal n'est pas une preuve de fraude : revue fraude requise.",
                citations=[itype.evidence_id, _clause(retriever, Q_COLLISION), _clause(retriever, Q_FRAUD)]
                + signal_ids,
            )
        )
        return make("undetermined", "fraud_review", 0.8)

    # 6. Ambiguity, medium risk or low confidence -> human review.
    key = [itype, cov, amount, *images]
    low = [e for e in key if e.confidence < config.MIN_KEY_EVIDENCE_CONFIDENCE]
    if store.consistency.status == "ambiguous" or risk == "medium" or low:
        detail = "".join(
            f" ; confiance faible ({e.confidence:g}) sur {e.evidence_id} : "
            f"{(_scalars(list(e.attributes.values())) or ['-'])[0]}"
            for e in low
        )
        st.append(
            Statement(
                text=f"Dossier {incident_type} ambigu (statut {store.consistency.status}, risque "
                f"{risk}){detail} : revue humaine.",
                citations=[itype.evidence_id, _clause(retriever, Q_FRAUD)] + [e.evidence_id for e in low],
            )
        )
        return make("undetermined", "human_review", 0.6)

    # 7. Covered.
    est = amount.attributes["amount_eur"]
    deductible = ded.attributes["deductible_eur"] if ded else 0.0
    eligible = max(est - deductible, 0.0)
    worst = max(
        images,
        key=lambda e: ["none", "minor", "moderate", "severe"].index(e.attributes.get("severity", "none")),
    )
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
            + [_clause(retriever, Q_COLLISION)],
        )
    )
    st.append(
        Statement(
            text=f"Montant eligible : devis de {est:g} EUR moins la franchise de {deductible:g} EUR "
            f"= {eligible:g} EUR.",
            citations=[amount.evidence_id]
            + ([ded.evidence_id] if ded else [])
            + [_clause(retriever, Q_DEDUCTIBLE)],
        )
    )
    conf = min(e.confidence for e in key)
    return make("covered", "automatic", conf, eligible=eligible)


# --------------------------------------------------------------------------- #
# Citation validator (3 levels)
# --------------------------------------------------------------------------- #
def _scalars(value) -> list[str]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, float):
        return [f"{value:g}"]
    if isinstance(value, (int, str)):
        return [str(value)]
    if isinstance(value, list):
        return [s for v in value for s in _scalars(v)]
    return []


def validate_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[PipelineError]:
    """Level 1: evidence exists. Level 2: clause exists. Level 3: the evidence supports
    the statement (one of its attribute values appears in the statement text)."""
    errors: list[PipelineError] = []
    for s in decision.statements:
        for c in s.citations:
            if c.startswith("ev-"):
                ev = store.get(c)
                if ev is None:
                    errors.append(
                        PipelineError(
                            stage="citation_validator",
                            state=ErrorState.CITATION_INVALID,
                            message=f"L1: evidence '{c}' not in EvidenceStore.",
                        )
                    )
                    continue
                values = [v for a in ev.attributes.values() for v in _scalars(a)]
                if values and not any(v in s.text for v in values):
                    errors.append(
                        PipelineError(
                            stage="citation_validator",
                            state=ErrorState.CITATION_INVALID,
                            message=f"L3: '{c}' does not support: {s.text[:80]}",
                        )
                    )
            elif c not in clause_ids:
                errors.append(
                    PipelineError(
                        stage="citation_validator",
                        state=ErrorState.CITATION_INVALID,
                        message=f"L2: clause '{c}' not in contract.",
                    )
                )
    return errors


def arbitrate(
    store: EvidenceStore,
    retriever: ClauseRetriever,
    generator: Callable[[EvidenceStore, ClauseRetriever], Decision] = decide,
    max_attempts: int = 2,
) -> tuple[Decision, list[PipelineError], int]:
    """Run the arbiter, reject outputs with invalid citations, retry, then fall back.

    Returns (decision, rejected_errors, attempts). Rejections stay observable.
    """
    rejected: list[PipelineError] = []
    for attempt in range(1, max_attempts + 1):
        d = generator(store, retriever)
        errs = validate_citations(d, store, retriever.ids())
        if not errs:
            return d, rejected, attempt
        rejected += errs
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
    )
    return fallback, rejected, max_attempts
