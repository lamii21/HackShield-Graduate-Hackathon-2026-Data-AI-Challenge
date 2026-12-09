"""Shared helpers of the demo: claim catalogue, cached pipeline runs, results loading."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import streamlit as st

from vericlaim import config, intake, pipeline
from vericlaim.contract import parse_clauses
from vericlaim.eval import perturbations
from vericlaim.schemas import ClaimTrace

SAMPLE_LABEL = "CLM-DEMO-001 (dossier exemple)"
NO_PERTURBATION = "aucune (dossier d'origine)"
PERTURBATION_LABELS = {
    "remove_estimate": "devis retiré",
    "corrupt_estimate": "devis illisible (fichier corrompu)",
    "estimate_before_incident": "devis antidaté + montant gonflé",
    "missing_file_on_disk": "pièce jointe absente du disque",
    "malformed_claim": "dossier mal formé (date invalide)",
}
ROUTE_COLOR = {"automatic": "green", "human_review": "orange", "fraud_review": "red"}
ROUTE_LABEL = {"automatic": "automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}


@st.cache_data
def base_claims() -> dict[str, dict[str, Any]]:
    """The 4 official synthetic claims and the sample claim, by label."""
    return {**intake.load_synthetic_claims(), SAMPLE_LABEL: intake.load_sample_claim()}


def degraded(raw: dict[str, Any], name: str) -> dict[str, Any]:
    """Apply a perturbation to a copy of the claim, in a temporary folder (never in data/).

    The claim id gets a suffix so the degraded run never overwrites the original in the queue.
    """
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-demo-"))
    rec, _expected = perturbations.PERTURBATIONS[name](raw, tmp)
    rec["claim_id"] = f"{raw.get('claim_id', 'CLM')}-{name.replace('_', '-')}"
    return rec


@st.cache_resource(show_spinner="Traitement du dossier...")
def run(label: str, perturbation: str) -> dict[str, Any]:
    """Run the pipeline once per (claim, perturbation) and keep the result for the session."""
    raw = base_claims()[label]
    if perturbation != NO_PERTURBATION:
        raw = degraded(raw, perturbation)
    return pipeline.process(raw)


@st.cache_data
def clause_texts() -> dict[str, str]:
    """Clause id -> 'title: text', for the clauses cited in the decision."""
    return {c.clause_id: f"{c.title} : {c.text}" for c in parse_clauses()}


def load_json(name: str) -> Any | None:
    """A JSON file from results/, or None if it has not been produced yet."""
    path = config.RESULTS_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def session_traces() -> dict[str, ClaimTrace]:
    """Traces of the claims processed during this demo session, by claim id."""
    return st.session_state.setdefault("traces", {})


def remember(trace: ClaimTrace) -> None:
    """Make a processed claim available to the review portal (unless already reviewed)."""
    current = session_traces().get(trace.claim_id)
    if current is None or current.decision.review is None:
        session_traces()[trace.claim_id] = trace
