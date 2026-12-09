"""Intake: load claim files in any supported format and validate them.

Two input formats exist in the starter kit:
- ``data/synthetic-dataset/claims.json`` + ``policies.json`` (policy joined by id);
- ``data/sample-claim/claim.json`` (inline policy, typed attachments).
Both are normalised into :class:`ClaimFile`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from . import config, zones
from .schemas import Attachment, ClaimFile, ErrorState, PipelineError, Policy

logger = logging.getLogger(__name__)


class IntakeError(Exception):
    """Raised when a claim file cannot be turned into a ClaimFile at all."""

    def __init__(self, error: PipelineError):
        super().__init__(error.message)
        self.error = error


def _kind_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in config.SUPPORTED_IMAGE_EXT:
        return "image"
    if ext in config.SUPPORTED_DOC_EXT:
        return "document"
    if ext in config.SUPPORTED_AUDIO_EXT:
        return "audio"
    return "unknown"


def _attachment(ref: str, base_dir: Path, view: object = None) -> Attachment:
    path = (base_dir / ref).resolve()
    kind = _kind_for(path)
    declared = zones.normalise_view(view) if kind == "image" else None
    if view is not None and declared is None:
        logger.warning("Ignoring unknown photo view %r for %s", view, ref)
    return Attachment(kind=kind, path=path, ref=ref, view=declared)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IntakeError(
            PipelineError(
                stage="intake",
                state=ErrorState.INVALID_INPUT,
                message=f"Unreadable or malformed JSON: {exc}",
                source_ref=str(path),
            )
        ) from exc


def load_synthetic_claims(
    claims_path: Path = config.SYNTHETIC_DIR / "claims.json",
    policies_path: Path = config.SYNTHETIC_DIR / "policies.json",
) -> dict[str, dict[str, Any]]:
    """Return raw claim records keyed by claim_id, with their policy joined in."""
    claims = _read_json(claims_path)
    policies = {p["policy_id"]: p for p in _read_json(policies_path)}
    out: dict[str, dict[str, Any]] = {}
    for raw in claims:
        rec = dict(raw)
        rec["_policy"] = policies.get(raw.get("policy_id"))
        rec["_base_dir"] = str(claims_path.parent)
        rec["_source_file"] = claims_path.name
        out[raw["claim_id"]] = rec
    return out


def load_sample_claim(path: Path = config.SAMPLE_DIR / "claim.json") -> dict[str, Any]:
    """Return the raw record of the rich sample claim format."""
    rec = _read_json(path)
    rec["_base_dir"] = str(path.parent)
    rec["_source_file"] = path.name
    return rec


def normalise(raw: dict[str, Any]) -> ClaimFile:
    """Turn a raw record (either format) into a validated ClaimFile.

    Raises:
        IntakeError: with state ``invalid_input`` if mandatory data is missing.
    """
    base_dir = Path(raw.get("_base_dir", "."))
    incident = dict(raw.get("incident") or {})

    # Policy: joined record (synthetic format) or inline block (sample format).
    policy_raw = raw.get("_policy")
    if policy_raw is None and isinstance(raw.get("policy"), dict):
        p = raw["policy"]
        cov = p.get("coverage", [])
        if not isinstance(cov, list):
            cov = ["collision_damage"] if "collision" in str(cov) else [str(cov)]
        policy_raw = {
            "policy_id": p.get("policy_id"),
            "coverage": cov,
            "deductible_eur": p.get("deductible_eur", 0),
        }

    # Attachments: list of strings or list of {"type", "path"} with an optional declared "view".
    attachments = []
    for a in raw.get("attachments", []) or []:
        ref = a if isinstance(a, str) else a.get("path", "")
        attachments.append(_attachment(ref, base_dir, None if isinstance(a, str) else a.get("view")))

    # The sample format has no incident type: a collision cover implies a collision claim.
    if "type" not in incident and policy_raw and "collision_damage" in policy_raw["coverage"]:
        incident["type"] = "collision"
    amount = raw.get("estimated_amount_eur", incident.pop("estimated_amount_eur", None))
    declared = raw.get("declared_at")
    try:
        return ClaimFile(
            claim_id=raw.get("claim_id", ""),
            domain=raw.get("domain", "auto"),
            declared_at=str(declared)[:10] if declared else None,
            incident=incident,
            estimated_amount_eur=amount,
            policy=Policy(**policy_raw) if policy_raw else None,
            attachments=attachments,
            source_file=raw.get("_source_file", "unknown"),
            reported_by=raw.get("reported_by"),
        )
    except ValidationError as exc:
        raise IntakeError(
            PipelineError(
                stage="intake",
                state=ErrorState.INVALID_INPUT,
                message=f"Claim does not match the expected structure: {exc.errors()[0]['msg']} "
                f"at {'/'.join(map(str, exc.errors()[0]['loc']))}",
                source_ref=raw.get("_source_file"),
            )
        ) from exc


def validate(claim: ClaimFile) -> list[PipelineError]:
    """Business validation. Returns non-fatal errors; the pipeline keeps running."""
    errors: list[PipelineError] = []
    if not claim.claim_id:
        errors.append(
            PipelineError(stage="intake", state=ErrorState.INVALID_INPUT, message="Missing claim_id.")
        )
    if claim.domain != "auto":
        errors.append(
            PipelineError(
                stage="intake",
                state=ErrorState.INVALID_INPUT,
                message=f"Unsupported domain '{claim.domain}'.",
            )
        )
    if claim.policy is None:
        errors.append(
            PipelineError(
                stage="intake", state=ErrorState.INVALID_INPUT, message="No policy found for this claim."
            )
        )
    for att in claim.attachments:
        if att.kind == "unknown":
            errors.append(
                PipelineError(
                    stage="intake",
                    state=ErrorState.INVALID_INPUT,
                    message="Unsupported file type.",
                    source_ref=att.ref,
                )
            )
        elif not att.exists:
            errors.append(
                PipelineError(
                    stage="intake",
                    state=ErrorState.INVALID_INPUT,
                    message="Attachment listed but file not found.",
                    source_ref=att.ref,
                )
            )
    return errors
