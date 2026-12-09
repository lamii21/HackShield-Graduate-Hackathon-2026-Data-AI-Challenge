"""Output writer: draft letter generated from the decision only (template-based)."""

from __future__ import annotations

from .schemas import Decision

TEMPLATES = {
    "covered": (
        "Objet : votre dossier {claim_id}\n\nMadame, Monsieur,\n\n"
        "Apres examen, votre sinistre est pris en charge. Le montant eligible est de "
        "{amount} EUR, franchise deduite.\n\nMotif : {explanation}\n\n"
        "References : {citations}\n\nCordialement,\nService sinistres (projet de lettre)"
    ),
    "not_covered": (
        "Objet : votre dossier {claim_id}\n\nMadame, Monsieur,\n\n"
        "Apres examen, nous ne pouvons pas prendre en charge ce sinistre au titre de votre "
        "contrat.\n\nMotif : {explanation}\n\nReferences : {citations}\n\n"
        "Vous pouvez contester cette decision aupres de notre service.\n\n"
        "Cordialement,\nService sinistres (projet de lettre)"
    ),
    "undetermined": (
        "Objet : votre dossier {claim_id}\n\nMadame, Monsieur,\n\n"
        "Votre dossier est en cours d'examen par un gestionnaire. Nous reviendrons vers vous "
        "rapidement{extra}.\n\nCordialement,\nService sinistres (projet de lettre)"
    ),
}


def draft(decision: Decision) -> str:
    """Never mentions fraud to the customer: a review is not an accusation."""
    extra = (
        " ; merci de nous transmettre les pieces manquantes si besoin"
        if decision.fraud_risk == "unknown"
        else ""
    )
    return TEMPLATES[decision.decision].format(
        claim_id=decision.claim_id,
        amount=f"{decision.eligible_amount_eur:g}" if decision.eligible_amount_eur is not None else "-",
        explanation=decision.explanation,
        citations=", ".join(decision.citations),
        extra=extra,
    )
