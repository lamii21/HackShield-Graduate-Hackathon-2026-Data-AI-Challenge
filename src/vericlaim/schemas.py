"""Typed data contracts shared by every component of the VeriClaim pipeline.

The ``EvidenceStore`` model mirrors ``contracts/evidence-store.schema.json`` exactly.
Everything downstream of the specialist agents (fraud aggregator, consistency
auditor, arbiter) reads only from these models, never from raw attachments.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"


# --------------------------------------------------------------------------- #
# Error states (ARCHITECTURE.md)
# --------------------------------------------------------------------------- #
class ErrorState(str, Enum):
    """Named failure states. Every failure becomes one of these, never a crash."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class PipelineError(BaseModel):
    """An observable error raised by one stage of the pipeline."""

    stage: str
    state: ErrorState
    message: str
    source_ref: str | None = None


# --------------------------------------------------------------------------- #
# Normalised claim file (input side)
# --------------------------------------------------------------------------- #
class Attachment(BaseModel):
    """One file attached to a claim, after path resolution."""

    kind: Literal["image", "document", "audio", "unknown"]
    path: Path
    ref: str = Field(description="Path as written in the claim file, used in source_ref.")

    @property
    def exists(self) -> bool:
        return self.path.is_file()


class Policy(BaseModel):
    """Insurance policy terms attached to the claim."""

    policy_id: str
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = 0.0


class Incident(BaseModel):
    """Incident as declared by the claimant."""

    date: date
    type: str
    description: str = ""
    location: str | None = None


class ClaimFile(BaseModel):
    """A claim normalised from any of the supported input formats."""

    claim_id: str
    domain: str = "auto"
    declared_at: date | None = None
    incident: Incident
    estimated_amount_eur: float | None = None
    policy: Policy | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    source_file: str
    reported_by: str | None = None


# --------------------------------------------------------------------------- #
# EvidenceStore (contracts/evidence-store.schema.json)
# --------------------------------------------------------------------------- #
class Evidence(BaseModel):
    """A single structured finding written by a specialist agent."""

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudBlock(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class ConsistencyBlock(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """The only object the arbiter is allowed to read."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudBlock = Field(default_factory=lambda: FraudBlock(score=0.0))
    consistency: ConsistencyBlock = Field(
        default_factory=lambda: ConsistencyBlock(status="consistent")
    )

    @field_validator("evidences")
    @classmethod
    def _unique_ids(cls, v: list[Evidence]) -> list[Evidence]:
        ids = [e.evidence_id for e in v]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate evidence_id(s): {sorted(dupes)}")
        return v

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_prefix(self, prefix: str) -> list[Evidence]:
        return [e for e in self.evidences if e.evidence_id.startswith(prefix)]


# --------------------------------------------------------------------------- #
# Agent outputs, fraud signals, contract clauses, decision
# --------------------------------------------------------------------------- #
class AgentResult(BaseModel):
    """What a specialist agent returns to the orchestrator."""

    agent: str
    evidences: list[Evidence] = Field(default_factory=list)
    errors: list[PipelineError] = Field(default_factory=list)
    duration_ms: float = 0.0


class FraudSignal(BaseModel):
    """An explainable fraud indicator. A signal is never proof of fraud (C-04)."""

    code: str
    weight: float = Field(ge=0, le=1)
    reason: str
    evidence_ids: list[str]


class Clause(BaseModel):
    clause_id: str
    title: str
    text: str


class Statement(BaseModel):
    """One sentence of the arbiter's reasoning, with mandatory citations."""

    text: str
    citations: list[str] = Field(min_length=1)


class Decision(BaseModel):
    """Final decision record (format of RESULTS_EXPECTATIONS.md, extended)."""

    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    statements: list[Statement] = Field(default_factory=list)
    errors: list[PipelineError] = Field(default_factory=list)
    letter: str | None = None
