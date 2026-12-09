"""Consistency auditor: cross-modal checks over the EvidenceStore only."""

from __future__ import annotations

from .fraud import BODY_WORDS
from .schemas import ConsistencyBlock, EvidenceStore, FraudSignal

# Signals that are material contradictions between pieces of evidence (C-04).
MATERIAL = {"estimate_before_incident", "amount_mismatch"}
MINOR = {"severity_mismatch", "declared_damage_not_visible"}


def audit(store: EvidenceStore, signals: list[FraudSignal]) -> ConsistencyBlock:
    """Classify the claim as consistent / ambiguous / inconsistent and list the issues."""
    issues = [
        f"{s.code}: {s.reason} [{', '.join(s.evidence_ids)}]" for s in signals if s.code in MATERIAL | MINOR
    ]

    # Incident type vs document content (e.g. engine failure with a body-panel estimate).
    itype = store.get("ev-form-incident-type")
    for z in (
        e for e in store.evidences if e.evidence_id.endswith("-zone") and e.evidence_id.startswith("ev-doc")
    ):
        if (
            itype
            and itype.attributes.get("incident_type") == "mechanical_failure"
            and any(w in z.attributes.get("zone", "").lower() for w in BODY_WORDS)
        ):
            issues.append(
                f"type_document_mismatch: panne mecanique declaree mais devis de "
                f"carrosserie [{itype.evidence_id}, {z.evidence_id}]"
            )

    codes = {s.code for s in signals}
    if codes & MATERIAL:
        status = "inconsistent"
    elif issues:
        status = "ambiguous"
    else:
        status = "consistent"
    return ConsistencyBlock(status=status, issues=issues)
