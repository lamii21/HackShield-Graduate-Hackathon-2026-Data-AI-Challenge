"""Online claim form: turns what a policyholder typed and uploaded into a claim record.

Pure functions, no Streamlit: the record has the synthetic-dataset format, so the frozen
pipeline reads it through the usual intake. Uploaded files are written under a temporary
folder with server-chosen names (never the user's file name, never under data/).
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vericlaim import config

INCIDENT_TYPES = {
    "collision": "Collision ou accrochage",
    "glass": "Bris de glace",
    "theft": "Vol du véhicule",
    "mechanical_failure": "Panne mécanique (sans choc)",
}
PHOTO_VIEWS = {"": "Non précisé", "front": "Avant", "rear": "Arrière", "side": "Côté"}
COVERAGE_LABELS = {
    "collision_damage": "dommages collision",
    "theft": "vol",
    "glass": "bris de glace",
    "third_party_liability": "responsabilité civile",
}
ESTIMATE_EXT = sorted(config.SUPPORTED_DOC_EXT)
PHOTO_EXT = sorted(config.SUPPORTED_IMAGE_EXT)
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PHOTOS = 6


@dataclass
class Upload:
    """A file received from the form: its original name (for the extension only) and bytes."""

    name: str
    data: bytes


@dataclass
class ClaimForm:
    policy_id: str
    incident_date: dt.date
    incident_type: str
    description: str
    amount_eur: float
    location: str = ""
    estimate: Upload | None = None
    photos: list[Upload] = field(default_factory=list)
    photo_view: str = ""
    certified: bool = False


def load_policies(path: Path = config.SYNTHETIC_DIR / "policies.json") -> dict[str, dict[str, Any]]:
    """Policies a policyholder can pick in the demo, by id."""
    return {p["policy_id"]: p for p in json.loads(path.read_text(encoding="utf-8"))}


def policy_summary(p: dict[str, Any]) -> str:
    cover = ", ".join(COVERAGE_LABELS.get(c, c) for c in p.get("coverage", []))
    return (
        f"{p.get('product', '-')} · garanties : {cover or '-'} · "
        f"franchise {p.get('deductible_eur', 0):g} EUR · "
        f"du {p.get('effective_from', '?')} au {p.get('effective_to', '?')}"
    )


def check(form: ClaimForm, policies: dict[str, dict[str, Any]], today: dt.date) -> list[str]:
    """Problems that stop the submission, in French for the policyholder. Empty when valid.

    Only form-level checks: whether the claim is covered is the pipeline's decision, not the form's.
    """
    problems = []
    if form.policy_id not in policies:
        problems.append("Choisissez votre contrat.")
    if form.incident_type not in INCIDENT_TYPES:
        problems.append("Choisissez le type de sinistre.")
    if form.incident_date > today:
        problems.append("La date du sinistre ne peut pas être dans le futur.")
    if len(form.description.strip()) < 15:
        problems.append("Décrivez les circonstances en une phrase au moins (15 caractères).")
    if form.amount_eur <= 0:
        problems.append("Indiquez le montant estimé des réparations ou du préjudice.")
    if form.photo_view not in PHOTO_VIEWS:
        problems.append("Orientation des photos inconnue.")
    if len(form.photos) > MAX_PHOTOS:
        problems.append(f"{MAX_PHOTOS} photos au maximum.")
    if form.estimate and Path(form.estimate.name).suffix.lower() not in ESTIMATE_EXT:
        problems.append("Le devis doit être un fichier " + " ou ".join(ESTIMATE_EXT) + ".")
    for f in form.photos:
        if Path(f.name).suffix.lower() not in PHOTO_EXT:
            problems.append(f"Format de photo non accepté : {f.name}.")
    for f in [form.estimate, *form.photos]:
        if f and len(f.data) > MAX_FILE_BYTES:
            problems.append(f"Fichier trop lourd (10 Mo au maximum) : {f.name}.")
    if not form.certified:
        problems.append("Cochez la case qui certifie l'exactitude de la déclaration.")
    return problems


def new_claim_id(today: dt.date) -> str:
    return f"CLM-WEB-{today:%Y%m%d}-{secrets.token_hex(3).upper()}"


def build_claim(
    form: ClaimForm, policies: dict[str, dict[str, Any]], dest: Path, today: dt.date, claim_id: str
) -> dict[str, Any]:
    """Write the uploads under ``dest`` and return the claim record for ``pipeline.process``."""
    dest.mkdir(parents=True, exist_ok=True)
    attachments: list[Any] = []
    for i, photo in enumerate(form.photos, start=1):
        name = f"photo-{i}{Path(photo.name).suffix.lower()}"
        (dest / name).write_bytes(photo.data)
        attachments.append({"type": "image", "path": name, "view": form.photo_view or None})
    if form.estimate:
        name = f"devis{Path(form.estimate.name).suffix.lower()}"
        (dest / name).write_bytes(form.estimate.data)
        attachments.append(name)
    incident = {
        "date": form.incident_date.isoformat(),
        "type": form.incident_type,
        "description": form.description.strip(),
    }
    if form.location.strip():
        incident["location"] = form.location.strip()
    return {
        "claim_id": claim_id,
        "policy_id": form.policy_id,
        "declared_at": today.isoformat(),
        "incident": incident,
        "estimated_amount_eur": form.amount_eur,
        "attachments": attachments,
        "reported_by": "policyholder",
        "_policy": policies[form.policy_id],
        "_base_dir": str(dest),
        "_source_file": "portail-assure",
    }


def customer_status(decision) -> tuple[str, str, str]:
    """(title, message, tone) shown to the policyholder.

    A claim waiting for a human reads the same whether it is in human or fraud review: a review
    is not an accusation (C-04), and the draft letter is only shown for an automatic decision.
    """
    if decision.route != "automatic":
        return (
            "Dossier en cours d'examen",
            "Un gestionnaire vérifie votre dossier. Vous serez informé de sa décision ; "
            "il pourra vous demander une pièce complémentaire.",
            "pending",
        )
    if decision.decision == "covered":
        amount = decision.eligible_amount_eur or 0
        return (
            "Sinistre pris en charge",
            f"Montant éligible : {amount:g} EUR, franchise déduite. "
            "Le détail figure dans le courrier ci-dessous.",
            "ok",
        )
    return (
        "Sinistre non pris en charge",
        "Votre contrat ne couvre pas ce sinistre. Le motif et les clauses figurent dans le courrier "
        "ci-dessous ; vous pouvez contester cette décision.",
        "no",
    )
