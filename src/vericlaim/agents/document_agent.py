"""Document agent: extracts structured fields from repair estimates (.txt or .pdf).

Baseline = robust regex extraction with field validation. An optional local LLM
extractor can be plugged in later, behind the same validation and fallback.

Evidence ids: ``ev-pdf-<document-slug>-amount|date|zone``; fields: ``estimate_amount``,
``estimate_date``, ``estimate_zone``.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from ..schemas import AgentResult, Attachment, ClaimFile, ErrorState, Evidence, PipelineError
from .ids import unique_slugs

BACKEND = "regex-v1"

FIELD_PATTERNS = {
    "reference": r"R[ée]f[ée]rence\s*:\s*(?P<v>[A-Z0-9-]+)",
    "vehicle": r"V[ée]hicule\s*:\s*(?P<v>.+)",
    "zone": r"Zone\s*:\s*(?P<v>.+)",
    "amount_eur": r"Montant total(?: TTC)?\s*:\s*(?P<v>[\d\s.,]+)\s*EUR",
    "estimate_date": r"Date du devis\s*:\s*(?P<v>\d{4}-\d{2}-\d{2})",
}
REQUIRED_FIELDS = ("amount_eur", "estimate_date")


def read_text(path: Path) -> str:
    """Return the text of a .txt or .pdf document."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8")


def extract_fields(text: str) -> dict[str, object]:
    """Regex extraction + type validation. Invalid values are dropped, not guessed."""
    fields: dict[str, object] = {}
    for name, pattern in FIELD_PATTERNS.items():
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if not m:
            continue
        value = m.group("v").strip()
        if name == "amount_eur":
            try:
                amount = float(value.replace(" ", "").replace(",", "."))
            except ValueError:
                continue
            if amount <= 0:
                continue
            fields[name] = amount
        elif name == "estimate_date":
            try:
                fields[name] = date.fromisoformat(value).isoformat()
            except ValueError:
                continue
        else:
            fields[name] = value
    return fields


def _analyse(att: Attachment, doc_slug: str) -> AgentResult:
    tag = f"ev-pdf-{doc_slug}"
    try:
        text = read_text(att.path)
    except Exception as exc:  # unreadable/corrupt file -> named state, never a crash
        return AgentResult(
            agent="document_agent",
            errors=[
                PipelineError(
                    stage="document_agent",
                    state=ErrorState.EXTRACTION_FAILED,
                    message=f"Document unreadable: {type(exc).__name__}",
                    source_ref=att.ref,
                )
            ],
        )

    fields = extract_fields(text)
    missing = [f for f in REQUIRED_FIELDS if f not in fields]
    result = AgentResult(agent="document_agent")
    if missing:
        result.errors.append(
            PipelineError(
                stage="document_agent",
                state=ErrorState.EXTRACTION_FAILED,
                message=f"Partial extraction, missing field(s): {', '.join(missing)}",
                source_ref=att.ref,
            )
        )
    name = att.path.name
    if "amount_eur" in fields:
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-amount",
                source_type="pdf",
                source_ref=f"{name}#Montant total TTC",
                claim=f"Le devis de reparation indique un montant de {fields['amount_eur']:g} EUR TTC.",
                confidence=0.99,
                attributes={
                    "field": "estimate_amount",
                    "amount_eur": fields["amount_eur"],
                    "reference": fields.get("reference"),
                },
            )
        )
    if "estimate_date" in fields:
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-date",
                source_type="pdf",
                source_ref=f"{name}#Date du devis",
                claim=f"Le devis est date du {fields['estimate_date']}.",
                confidence=0.99,
                attributes={"field": "estimate_date", "estimate_date": fields["estimate_date"]},
            )
        )
    if "zone" in fields:
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-zone",
                source_type="pdf",
                source_ref=f"{name}#Zone",
                claim=f"Le devis porte sur la zone : {fields['zone']}.",
                confidence=0.95,
                attributes={"field": "estimate_zone", "zone": fields["zone"]},
            )
        )
    return result


def run(claim: ClaimFile) -> AgentResult:
    """Analyse every document attachment of the claim.

    Args:
        claim: The normalised claim.

    Returns:
        Evidence per document, extraction errors, the documents read and the backend.
    """
    docs = [a for a in claim.attachments if a.kind == "document" and a.exists]
    out = AgentResult(agent="document_agent", input_refs=[a.ref for a in docs], backend=BACKEND)
    for att, doc_slug in zip(docs, unique_slugs([a.path for a in docs]), strict=True):
        r = _analyse(att, doc_slug)
        out.evidences += r.evidences
        out.errors += r.errors
    return out
