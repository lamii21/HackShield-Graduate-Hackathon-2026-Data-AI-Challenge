"""Consistency auditor: cross-modal checks over the EvidenceStore only.

Inputs: the evidences and the fraud block already written in the store. Output: the
official ``consistency`` block (status + readable issues) and structured
``details``, so the arbiter never parses issue strings.
"""

from __future__ import annotations

from .fraud import BODY_WORDS
from .schemas import ConsistencyBlock, ConsistencyIssue, EvidenceStore

# Fraud signals that are minor cross-modal contradictions (material ones carry the flag).
# zone_mismatch (D-15): damage seen or repaired outside the declared impact zone.
MINOR_SIGNALS = {"severity_mismatch", "declared_damage_not_visible", "zone_mismatch"}


def audit(store: EvidenceStore) -> ConsistencyBlock:
    """Classify the claim as consistent / ambiguous / inconsistent and list the issues.

    Args:
        store: EvidenceStore whose ``fraud`` block is already filled.

    Returns:
        ``inconsistent`` if any material contradiction, ``ambiguous`` if only minor
        ones, ``consistent`` otherwise.
    """
    details: list[ConsistencyIssue] = []
    for s in store.fraud.details:
        if s.material or s.code in MINOR_SIGNALS:
            details.append(
                ConsistencyIssue(
                    code=s.code,
                    severity="material" if s.material else "minor",
                    description=s.reason,
                    evidence_ids=s.evidence_ids,
                )
            )

    # Incident type vs document content (e.g. engine failure with a body-panel estimate).
    itype = store.first("incident_type")
    if itype and itype.attributes.get("incident_type") == "mechanical_failure":
        for zone in store.find("estimate_zone"):
            if any(w in zone.attributes.get("zone", "").lower() for w in BODY_WORDS):
                details.append(
                    ConsistencyIssue(
                        code="type_document_mismatch",
                        severity="minor",
                        description="panne mecanique declaree mais devis de carrosserie",
                        evidence_ids=[itype.evidence_id, zone.evidence_id],
                    )
                )

    if any(i.severity == "material" for i in details):
        status = "inconsistent"
    elif details:
        status = "ambiguous"
    else:
        status = "consistent"
    issues = [f"{i.code}: {i.description} [{', '.join(i.evidence_ids)}]" for i in details]
    return ConsistencyBlock(status=status, issues=issues, details=details)
