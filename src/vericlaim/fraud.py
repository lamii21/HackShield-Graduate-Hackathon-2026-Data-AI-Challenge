"""Fraud aggregator: explainable signals combined into a bounded risk score.

Reads only the EvidenceStore. Each signal has a weight, a plain-language reason, the
evidence ids that triggered it, a ``material`` flag (a material contradiction in the
sense of clause C-04) and its contribution to the score. Signals are combined with a
noisy-OR: ``score = 1 - prod(1 - w_i)``, so the score stays in [0, 1] and is monotone.
A signal's contribution is leave-one-out: how much the score drops without it.
A high score is a reason for review, never proof of fraud.
"""

from __future__ import annotations

from datetime import date

from . import config
from .schemas import Evidence, EvidenceStore, FraudBlock, FraudSignal

METHOD = "noisy-or-v1"
SEVERITY_ORDER = ["none", "minor", "moderate", "severe"]
BODY_WORDS = ("aile", "portiere", "portière", "pare-chocs", "carrosserie", "door", "bumper")


def _incident_type(store: EvidenceStore) -> str | None:
    ev = store.first("incident_type")
    return ev.attributes.get("incident_type") if ev else None


def documents_relevant(store: EvidenceStore) -> bool:
    """A body-work estimate is not evidence for a mechanical-failure claim.

    In that case the document is reported as a type/document mismatch by the
    consistency auditor, but it is not used for amount/date fraud comparisons.
    """
    if _incident_type(store) != "mechanical_failure":
        return True
    zones = [e.attributes.get("zone", "").lower() for e in store.find("estimate_zone")]
    return not any(w in z for z in zones for w in BODY_WORDS)


def _worst_image(images: list[Evidence]) -> Evidence:
    return max(images, key=lambda e: SEVERITY_ORDER.index(e.attributes.get("severity", "none")))


def compute_signals(store: EvidenceStore) -> list[FraudSignal]:
    """Detect every fraud signal supported by the EvidenceStore (contributions not set)."""
    signals: list[FraudSignal] = []
    inc = store.first("incident_date")
    inc_date = date.fromisoformat(inc.attributes["incident_date"]) if inc else None
    use_docs = documents_relevant(store)

    # 1. Repair estimate dated before the incident (material contradiction).
    est = store.first("estimate_date")
    est_date = est.attributes.get("estimate_date") if est else None
    if use_docs and inc_date and est_date and date.fromisoformat(est_date) < inc_date:
        signals.append(
            FraudSignal(
                code="estimate_before_incident",
                weight=0.35,
                material=True,
                reason=f"Le devis ({est_date}) est anterieur a l'incident declare ({inc_date}).",
                evidence_ids=[est.evidence_id, inc.evidence_id],
            )
        )

    # 2. Declared amount far from the estimate amount (material contradiction).
    declared = store.first("declared_amount")
    amt = store.first("estimate_amount")
    est_amount = amt.attributes.get("amount_eur") if amt else None
    if use_docs and declared and est_amount:
        d_amt = declared.attributes["amount_eur"]
        ratio = max(d_amt, est_amount) / min(d_amt, est_amount)
        if ratio >= config.AMOUNT_MISMATCH_RATIO:
            signals.append(
                FraudSignal(
                    code="amount_mismatch",
                    weight=0.30,
                    material=True,
                    reason=f"Montant declare {d_amt:g} EUR vs devis {est_amount:g} EUR (x{ratio:.1f}).",
                    evidence_ids=[declared.evidence_id, amt.evidence_id],
                )
            )

    # 3. Declared severity higher than what the images show.
    desc = store.first("incident_description")
    images = store.find("damage", "image")
    if desc and images and desc.attributes.get("declared_severity") == "severe":
        worst = _worst_image(images)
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
    itype = store.first("incident_type")
    if (
        _incident_type(store) == "collision"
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
    period = store.first("policy_period")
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
    rep = store.first("declared_at")
    if rep and rep.attributes.get("report_delay_days", 0) > config.LATE_REPORT_DAYS:
        signals.append(
            FraudSignal(
                code="late_report",
                weight=0.10,
                reason=f"Declaration {rep.attributes['report_delay_days']} jours apres l'incident.",
                evidence_ids=[rep.evidence_id],
            )
        )

    # 7. Photo already sent with an earlier claim (material contradiction with the history, C-04).
    duplicates = store.find("image_duplicate")
    if duplicates:
        first = duplicates[0].attributes
        signals.append(
            FraudSignal(
                code="duplicate_image",
                weight=0.35,
                material=True,
                reason=f"Photo (empreinte {first['pixel_sha']}) deja fournie avec le dossier "
                f"{first['matched_claim_id']} du {first['matched_incident_date']}.",
                evidence_ids=[
                    i for d in duplicates for i in (d.evidence_id, d.attributes["photo_evidence_id"])
                ],
            )
        )
    return signals


def score(signals: list[FraudSignal]) -> float:
    """Noisy-OR combination of the signal weights, in [0, 1]."""
    remaining = 1.0
    for s in signals:
        remaining *= 1 - s.weight
    return round(1 - remaining, 4)


def with_contributions(signals: list[FraudSignal]) -> list[FraudSignal]:
    """Copy of the signals with their leave-one-out contribution to the score."""
    total = score(signals)
    return [
        s.model_copy(update={"contribution": round(total - score(signals[:i] + signals[i + 1 :]), 4)})
        for i, s in enumerate(signals)
    ]


def aggregate(store: EvidenceStore) -> FraudBlock:
    """Fraud block of the EvidenceStore: score, readable signals and structured details."""
    signals = with_contributions(compute_signals(store))
    return FraudBlock.from_signals(signals, score(signals), METHOD)


def risk_level(value: float) -> str:
    """Map a score to low / medium / high with the documented thresholds."""
    if value < config.FRAUD_LOW_MAX:
        return "low"
    if value < config.FRAUD_HIGH_MIN:
        return "medium"
    return "high"
