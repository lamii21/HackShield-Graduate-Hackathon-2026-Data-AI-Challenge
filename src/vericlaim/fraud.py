"""Fraud aggregator: explainable signals combined into a bounded risk score.

Reads only the EvidenceStore. Each signal has a weight, a plain-language reason and
the evidence ids that triggered it. Signals are combined with a noisy-OR:
``score = 1 - prod(1 - w_i)``, so the score stays in [0, 1] and each signal's
contribution is easy to explain. A high score is a reason for review, never proof.
"""

from __future__ import annotations

from datetime import date

from . import config
from .schemas import EvidenceStore, FraudSignal


def _doc_value(store: EvidenceStore, suffix: str, key: str):
    for e in store.evidences:
        if e.evidence_id.startswith("ev-doc") and e.evidence_id.endswith(suffix):
            return e, e.attributes.get(key)
    return None, None


BODY_WORDS = ("aile", "portiere", "portière", "pare-chocs", "carrosserie", "door", "bumper")


def documents_relevant(store: EvidenceStore) -> bool:
    """A body-work estimate is not evidence for a mechanical-failure claim.

    In that case the document is reported as a type/document mismatch by the
    consistency auditor, but it is not used for amount/date fraud comparisons.
    """
    itype = store.get("ev-form-incident-type")
    if not itype or itype.attributes.get("incident_type") != "mechanical_failure":
        return True
    zones = [
        e.attributes.get("zone", "").lower()
        for e in store.evidences
        if e.evidence_id.startswith("ev-doc") and e.evidence_id.endswith("-zone")
    ]
    return not any(w in z for z in zones for w in BODY_WORDS)


def compute_signals(store: EvidenceStore) -> list[FraudSignal]:
    signals: list[FraudSignal] = []
    inc = store.get("ev-form-incident-date")
    inc_date = date.fromisoformat(inc.attributes["incident_date"]) if inc else None
    use_docs = documents_relevant(store)

    # 1. Repair estimate dated before the incident.
    est_ev, est_date = _doc_value(store, "-date", "estimate_date")
    if use_docs and inc_date and est_date and date.fromisoformat(est_date) < inc_date:
        signals.append(
            FraudSignal(
                code="estimate_before_incident",
                weight=0.35,
                reason=f"Le devis ({est_date}) est anterieur a l'incident declare ({inc_date}).",
                evidence_ids=[est_ev.evidence_id, inc.evidence_id],
            )
        )

    # 2. Declared amount far from the estimate amount.
    declared = store.get("ev-form-declared-amount")
    amt_ev, est_amount = _doc_value(store, "-amount", "amount_eur")
    if use_docs and declared and est_amount:
        d_amt = declared.attributes["amount_eur"]
        ratio = max(d_amt, est_amount) / min(d_amt, est_amount)
        if ratio >= config.AMOUNT_MISMATCH_RATIO:
            signals.append(
                FraudSignal(
                    code="amount_mismatch",
                    weight=0.30,
                    reason=f"Montant declare {d_amt:g} EUR vs devis {est_amount:g} EUR (x{ratio:.1f}).",
                    evidence_ids=[declared.evidence_id, amt_ev.evidence_id],
                )
            )

    # 3. Declared severity higher than what the images show.
    desc = store.get("ev-form-description")
    images = store.by_prefix("ev-img-")
    if desc and images and desc.attributes.get("declared_severity") == "severe":
        worst = max(
            images,
            key=lambda e: ["none", "minor", "moderate", "severe"].index(e.attributes.get("severity", "none")),
        )
        if worst.attributes.get("severity") != "severe":
            signals.append(
                FraudSignal(
                    code="severity_mismatch",
                    weight=0.15,
                    reason=f"Gravite declaree 'severe', gravite observee '{worst.attributes['severity']}'.",
                    evidence_ids=[desc.evidence_id, worst.evidence_id],
                )
            )

    # 4. Declared collision but no damage visible on any image.
    itype = store.get("ev-form-incident-type")
    if (
        itype
        and itype.attributes.get("incident_type") == "collision"
        and images
        and not any(e.attributes.get("damage_detected") for e in images)
    ):
        signals.append(
            FraudSignal(
                code="declared_damage_not_visible",
                weight=0.15,
                reason="Collision declaree mais aucun dommage visible sur les images fournies.",
                evidence_ids=[itype.evidence_id] + [e.evidence_id for e in images],
            )
        )

    # 5. Policy timing.
    period = store.get("ev-policy-period")
    if period:
        a = period.attributes
        if not a.get("incident_in_period"):
            signals.append(
                FraudSignal(
                    code="incident_outside_policy_period",
                    weight=0.30,
                    reason="L'incident se situe hors de la periode de validite de la police.",
                    evidence_ids=[period.evidence_id],
                )
            )
        elif a.get("days_since_policy_start", 9999) < config.NEW_POLICY_DAYS:
            signals.append(
                FraudSignal(
                    code="recent_policy",
                    weight=0.10,
                    reason=f"Incident {a['days_since_policy_start']} jours apres la souscription.",
                    evidence_ids=[period.evidence_id],
                )
            )

    # 6. Late reporting.
    rep = store.get("ev-form-declared-at")
    if rep and rep.attributes.get("report_delay_days", 0) > config.LATE_REPORT_DAYS:
        signals.append(
            FraudSignal(
                code="late_report",
                weight=0.10,
                reason=f"Declaration {rep.attributes['report_delay_days']} jours apres l'incident.",
                evidence_ids=[rep.evidence_id],
            )
        )
    return signals


def score(signals: list[FraudSignal]) -> float:
    remaining = 1.0
    for s in signals:
        remaining *= 1 - s.weight
    return round(1 - remaining, 4)


def risk_level(value: float) -> str:
    if value < config.FRAUD_LOW_MAX:
        return "low"
    if value < config.FRAUD_HIGH_MIN:
        return "medium"
    return "high"
