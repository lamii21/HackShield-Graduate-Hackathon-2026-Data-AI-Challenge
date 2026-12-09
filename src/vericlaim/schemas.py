"""Typed data contracts shared by every component of the VeriClaim pipeline.

Only cross-component contracts live here. Types used inside a single component
(image detections, regex matches, generated evaluation cases) stay in that
component's module, so this shared file changes rarely.

``EvidenceStore`` is a strict superset of ``contracts/evidence-store.schema.json``:
every official field exists with the same type and constraints. The only
additions are the optional ``details`` lists in ``fraud`` and ``consistency``,
which the official schema allows (it does not forbid additional properties).
A test validates every produced EvidenceStore against the official JSON schema.

Evidence id convention: ``ev-<source>-<subject>[-<field>]``, for example
``ev-form-incident-date``, ``ev-pdf-repair-estimate-amount``,
``ev-image-damage-left-side``. Components must not parse ids: they look evidence
up with ``EvidenceStore.find(field=...)``, using the ``field`` key that every
specialist writes into ``attributes``.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
CLAUSE_ID_PATTERN = r"^C-\d{2}$"

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
CoverageDecision = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
FraudRisk = Literal["low", "medium", "high", "unknown"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
StageStatus = Literal["ok", "warning", "error", "skipped"]


class _Strict(BaseModel):
    """Base for our own models: unknown fields are a bug, not data."""

    model_config = ConfigDict(extra="forbid")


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


# Most severe first: the decision's ``state`` is the first one present.
ERROR_STATE_PRECEDENCE: tuple[ErrorState, ...] = (
    ErrorState.INVALID_INPUT,
    ErrorState.EXTRACTION_FAILED,
    ErrorState.LOW_QUALITY,
    ErrorState.CITATION_INVALID,
    ErrorState.NEEDS_HUMAN_REVIEW,
)


class PipelineError(_Strict):
    """An observable error raised by one stage of the pipeline."""

    stage: str
    state: ErrorState
    message: str
    source_ref: str | None = None


# --------------------------------------------------------------------------- #
# Normalised claim file (input side, read by intake and specialists only)
# --------------------------------------------------------------------------- #
class Attachment(_Strict):
    """One file attached to a claim, after path resolution."""

    kind: Literal["image", "document", "audio", "unknown"]
    path: Path
    ref: str = Field(description="Path as written in the claim file, used in source_ref.")
    view: Literal["front", "rear", "side"] | None = Field(
        default=None,
        description="Optional view of a photo as declared by the claimant or a claims app; never inferred.",
    )

    @property
    def exists(self) -> bool:
        """Whether the file is present on disk."""
        return self.path.is_file()


class Policy(_Strict):
    """Insurance policy terms attached to the claim."""

    policy_id: str
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = Field(default=0.0, ge=0)


class Incident(_Strict):
    """Incident as declared by the claimant."""

    date: date
    type: str
    description: str = ""
    location: str | None = None


class ClaimFile(_Strict):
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
class Evidence(_Strict):
    """A single structured finding written by a specialist agent.

    ``attributes["field"]`` names what the evidence is about (for example
    ``incident_date``, ``estimate_amount``, ``damage``) so consumers never
    depend on the id spelling.
    """

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudSignal(_Strict):
    """An explainable fraud indicator. A signal is never proof of fraud (C-04)."""

    code: str
    weight: float = Field(ge=0, le=1)
    contribution: float = Field(default=0.0, ge=0, le=1, description="Marginal effect on the score.")
    material: bool = Field(default=False, description="Material contradiction in the sense of C-04.")
    reason: str
    evidence_ids: list[str] = Field(min_length=1)

    @field_validator("evidence_ids")
    @classmethod
    def _ids_well_formed(cls, v: list[str]) -> list[str]:
        bad = [i for i in v if not i.startswith("ev-")]
        if bad:
            raise ValueError(f"malformed evidence id(s): {bad}")
        return v


class FraudBlock(_Strict):
    """Official ``fraud`` block, plus the structured signals behind it."""

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)
    details: list[FraudSignal] = Field(default_factory=list)
    method: str = "noisy-or-v1"

    @classmethod
    def from_signals(cls, signals: list[FraudSignal], score: float, method: str) -> FraudBlock:
        """Build the block so ``signals`` (text) and ``details`` never drift apart."""
        return cls(
            score=score,
            signals=[f"{s.code}: {s.reason}" for s in signals],
            details=signals,
            method=method,
        )


class ConsistencyIssue(_Strict):
    """A cross-modal conflict found by the consistency auditor."""

    code: str
    severity: Literal["minor", "material"]
    description: str
    evidence_ids: list[str] = Field(min_length=1)


class ConsistencyBlock(_Strict):
    """Official ``consistency`` block, plus the structured issues behind it."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)
    details: list[ConsistencyIssue] = Field(default_factory=list)


class EvidenceStore(_Strict):
    """The only claim-derived object the arbiter is allowed to read."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudBlock = Field(default_factory=lambda: FraudBlock(score=0.0))
    consistency: ConsistencyBlock = Field(default_factory=lambda: ConsistencyBlock(status="consistent"))

    @field_validator("evidences")
    @classmethod
    def _unique_ids(cls, v: list[Evidence]) -> list[Evidence]:
        ids = [e.evidence_id for e in v]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate evidence_id(s): {sorted(dupes)}")
        return v

    def ids(self) -> set[str]:
        """All evidence ids in the store."""
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        """Evidence with this exact id, or None."""
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_prefix(self, prefix: str) -> list[Evidence]:
        """Deprecated: kept until every consumer uses ``find``."""
        return [e for e in self.evidences if e.evidence_id.startswith(prefix)]

    def find(self, field: str | None = None, source_type: SourceType | None = None) -> list[Evidence]:
        """Evidence filtered by ``attributes['field']`` and/or source type."""
        return [
            e
            for e in self.evidences
            if (field is None or e.attributes.get("field") == field)
            and (source_type is None or e.source_type == source_type)
        ]

    def first(self, field: str, source_type: SourceType | None = None) -> Evidence | None:
        """First evidence matching ``find``, or None."""
        found = self.find(field, source_type)
        return found[0] if found else None


# --------------------------------------------------------------------------- #
# Specialist outputs
# --------------------------------------------------------------------------- #
class AgentResult(_Strict):
    """What a specialist agent returns to the orchestrator."""

    agent: str
    evidences: list[Evidence] = Field(default_factory=list)
    errors: list[PipelineError] = Field(default_factory=list)
    duration_ms: float = 0.0
    input_refs: list[str] = Field(default_factory=list, description="Attachments this agent read.")
    backend: str | None = Field(default=None, description="e.g. regex, ollama:llama3.2, yolo-vehide.")
    retries: int = 0
    counters: dict[str, int] = Field(
        default_factory=dict, description="e.g. llm_schema_errors, llm_regenerations, fallbacks."
    )


# --------------------------------------------------------------------------- #
# Contract retrieval (input of the arbiter, together with the EvidenceStore)
# --------------------------------------------------------------------------- #
class Clause(_Strict):
    """One contract clause, chunked by section."""

    clause_id: str = Field(pattern=CLAUSE_ID_PATTERN)
    title: str
    text: str


class RetrievedClause(_Strict):
    """A clause returned by the contract reasoner for one tagged query."""

    clause: Clause
    query_tag: Literal["collision", "exclusion", "evidence", "fraud", "deductible", "free"]
    query: str
    score: float
    score_bm25: float | None = None
    score_dense: float | None = None
    rank: int = Field(ge=1)


# --------------------------------------------------------------------------- #
# Decision
# --------------------------------------------------------------------------- #
class Statement(_Strict):
    """One sentence of the arbiter's reasoning, with mandatory citations.

    Syntax is checked here (a malformed id is a schema error, which counts as a
    regeneration). Existence and support are checked by the citation validator.
    """

    text: str
    citations: list[str] = Field(min_length=1)

    @field_validator("citations")
    @classmethod
    def _citations_well_formed(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if not (re.match(EVIDENCE_ID_PATTERN, c) or re.match(CLAUSE_ID_PATTERN, c))]
        if bad:
            raise ValueError(f"malformed citation(s): {bad}")
        return v


class CitationCheck(_Strict):
    """Result of the 3-level validation of one citation inside one statement."""

    statement_index: int
    citation: str
    level_failed: Literal[1, 2, 3] | None = None
    message: str = ""


class CitationReport(_Strict):
    """Summary of the citation validation, kept in the decision for the judges."""

    checks: list[CitationCheck] = Field(default_factory=list)
    attempts: int = 1
    rejected_attempts: int = 0

    @property
    def valid_rate(self) -> float:
        """Share of citations that passed all three levels."""
        if not self.checks:
            return 0.0
        return sum(c.level_failed is None for c in self.checks) / len(self.checks)


class HumanReview(_Strict):
    """A reviewer's outcome from the review portal (human in the loop)."""

    reviewer: str
    action: Literal["confirm", "override", "request_documents"]
    final_decision: CoverageDecision
    comment: str = ""
    reviewed_at: datetime


class Decision(_Strict):
    """Final decision record (RESULTS_EXPECTATIONS.md format, extended)."""

    claim_id: str
    decision: CoverageDecision
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: FraudRisk
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    statements: list[Statement] = Field(default_factory=list)
    errors: list[PipelineError] = Field(default_factory=list)
    letter: str | None = None
    # Extensions
    state: Literal["ok"] | ErrorState = "ok"
    rule: str | None = Field(default=None, description="Precedence rule that fired, e.g. R2-exclusion.")
    citation_report: CitationReport | None = None
    review: HumanReview | None = None


def dominant_state(errors: list[PipelineError]) -> Literal["ok"] | ErrorState:
    """Most severe named state among ``errors``, or ``"ok"``."""
    present = {e.state for e in errors}
    return next((s for s in ERROR_STATE_PRECEDENCE if s in present), "ok")


# --------------------------------------------------------------------------- #
# Trace (results/traces/<claim_id>.json)
# --------------------------------------------------------------------------- #
class StageTrace(_Strict):
    """What one stage read, wrote, how long it took and what went wrong."""

    stage: str
    status: StageStatus
    duration_ms: float = 0.0
    input_refs: list[str] = Field(default_factory=list)
    output_refs: list[str] = Field(default_factory=list)
    retries: int = 0
    errors: list[PipelineError] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ClaimTrace(_Strict):
    """Full, replayable record of one pipeline run."""

    claim_id: str
    run_id: str
    started_at: datetime
    config: dict[str, Any] = Field(default_factory=dict, description="Backends, thresholds, seeds, versions.")
    stages: list[StageTrace] = Field(default_factory=list)
    decision: Decision | None = None
    total_ms: float = 0.0
