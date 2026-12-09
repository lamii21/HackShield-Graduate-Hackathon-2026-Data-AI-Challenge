"""Form agent: turns the declared claim and its policy into structured evidence.

Every evidence carries ``attributes["field"]`` (incident_date, incident_type,
incident_description, declared_amount, declared_at, policy_coverage,
policy_deductible, policy_period) so downstream components never parse ids.
"""

from __future__ import annotations

import re

from ..schemas import AgentResult, ClaimFile, Evidence

BACKEND = "rules-v1"

# Keyword lexicons (FR + EN) used to structure the free-text description.
SEVERITY_WORDS = {
    "severe": ["major", "severe", "important", "majeur", "grave", "lourd"],
    "minor": ["minor", "light", "low speed", "leger", "léger", "rayure", "scratch"],
}
ZONE_WORDS = {
    "front": ["front", "avant", "pare-chocs", "bumper", "capot"],
    "side": ["lateral", "latéral", "side", "portiere", "portière", "door", "aile"],
    "rear": ["rear", "arriere", "arrière", "coffre", "trunk"],
    "engine": ["engine", "moteur", "mechanical", "mécanique"],
}


def _match(text: str, lexicon: dict[str, list[str]]) -> str | None:
    low = text.lower()
    for label, words in lexicon.items():
        if any(re.search(rf"\b{re.escape(w)}", low) for w in words):
            return label
    return None


def run(claim: ClaimFile) -> AgentResult:
    """Extract form and policy evidence. Pure function of the claim file.

    Args:
        claim: The normalised claim.

    Returns:
        The evidence, the references read and the backend name.
    """
    src = claim.source_file
    inc = claim.incident
    ev: list[Evidence] = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=f"{src}#/incident/date",
            claim=f"La date du sinistre declaree est le {inc.date.isoformat()}.",
            confidence=1.0,
            attributes={"field": "incident_date", "incident_date": inc.date.isoformat()},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref=f"{src}#/incident/type",
            claim=f"Le type de sinistre declare est '{inc.type}'.",
            confidence=1.0,
            attributes={"field": "incident_type", "incident_type": inc.type},
        ),
    ]
    if inc.description:
        severity = _match(inc.description, SEVERITY_WORDS)
        zone = _match(inc.description, ZONE_WORDS)
        ev.append(
            Evidence(
                evidence_id="ev-form-description",
                source_type="form",
                source_ref=f"{src}#/incident/description",
                claim=f"Description declaree : {inc.description}",
                confidence=0.9,
                attributes={
                    "field": "incident_description",
                    "description": inc.description,
                    "declared_severity": severity or "unspecified",
                    "declared_zone": zone or "unspecified",
                },
            )
        )
    if claim.estimated_amount_eur is not None:
        ev.append(
            Evidence(
                evidence_id="ev-form-declared-amount",
                source_type="form",
                source_ref=f"{src}#/estimated_amount_eur",
                claim=f"Le montant declare par l'assure est de {claim.estimated_amount_eur:g} EUR.",
                confidence=1.0,
                attributes={"field": "declared_amount", "amount_eur": claim.estimated_amount_eur},
            )
        )
    if claim.declared_at:
        delay = (claim.declared_at - inc.date).days
        ev.append(
            Evidence(
                evidence_id="ev-form-declared-at",
                source_type="form",
                source_ref=f"{src}#/declared_at",
                claim=f"Le sinistre a ete declare le {claim.declared_at.isoformat()}, "
                f"soit {delay} jour(s) apres l'incident.",
                confidence=1.0,
                attributes={
                    "field": "declared_at",
                    "declared_at": claim.declared_at.isoformat(),
                    "report_delay_days": delay,
                },
            )
        )

    refs = [src]
    pol = claim.policy
    if pol is not None:
        pref = f"policy:{pol.policy_id}"
        refs.append(pref)
        ev.append(
            Evidence(
                evidence_id="ev-policy-coverage",
                source_type="contract",
                source_ref=f"{pref}#/coverage",
                claim=f"La police {pol.policy_id} couvre : {', '.join(pol.coverage) or 'aucune garantie'}.",
                confidence=1.0,
                attributes={"field": "policy_coverage", "policy_id": pol.policy_id, "coverage": pol.coverage},
            )
        )
        ev.append(
            Evidence(
                evidence_id="ev-policy-deductible",
                source_type="contract",
                source_ref=f"{pref}#/deductible_eur",
                claim=f"La franchise de la police est de {pol.deductible_eur:g} EUR.",
                confidence=1.0,
                attributes={"field": "policy_deductible", "deductible_eur": pol.deductible_eur},
            )
        )
        if pol.effective_from and pol.effective_to:
            in_period = pol.effective_from <= inc.date <= pol.effective_to
            ev.append(
                Evidence(
                    evidence_id="ev-policy-period",
                    source_type="contract",
                    source_ref=f"{pref}#/effective_from",
                    claim=f"La police est active du {pol.effective_from} au {pol.effective_to} ; "
                    f"l'incident est {'dans' if in_period else 'hors de'} cette periode.",
                    confidence=1.0,
                    attributes={
                        "field": "policy_period",
                        "effective_from": pol.effective_from.isoformat(),
                        "effective_to": pol.effective_to.isoformat(),
                        "incident_in_period": in_period,
                        "days_since_policy_start": (inc.date - pol.effective_from).days,
                    },
                )
            )
    return AgentResult(agent="form_agent", evidences=ev, input_refs=refs, backend=BACKEND)
