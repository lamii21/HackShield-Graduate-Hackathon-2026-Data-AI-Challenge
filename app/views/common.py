"""Shared helpers of the demo: claim catalogue, cached pipeline runs, results loading."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import streamlit as st

from vericlaim import config, intake, pipeline
from vericlaim.contract import parse_clauses
from vericlaim.eval import perturbations, real_photos
from vericlaim.schemas import ClaimTrace

SAMPLE_LABEL = "CLM-DEMO-001 (dossier exemple)"
REAL_PHOTO_SUFFIX = " (photo réelle VehiDE, modèle onnx)"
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


def real_photo_claims() -> dict[str, dict[str, Any]]:
    """Copies of case 001 with a real VehiDE photo, by label (``real_photos.demo_claims``).

    Only when the ONNX model and the local samples (``models/vehide-samples``, never committed)
    are present: on a fresh clone or on Streamlit Cloud this list is empty.
    """
    samples = real_photos.list_samples()
    if not samples or not config.YOLO_ONNX.is_file():
        return {}
    return {f"{cid}{REAL_PHOTO_SUFFIX}": raw for cid, raw in real_photos.demo_claims(samples).items()}


def is_real_photo(label: str) -> bool:
    """True for a real-photo demo case (run with the onnx image backend)."""
    return label.endswith(REAL_PHOTO_SUFFIX)


@st.cache_data
def base_claims() -> dict[str, dict[str, Any]]:
    """The 4 official synthetic claims, the sample claim, then the real-photo cases, by label."""
    return {
        **intake.load_synthetic_claims(),
        SAMPLE_LABEL: intake.load_sample_claim(),
        **real_photo_claims(),
    }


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
    """Run the pipeline once per (claim, perturbation) and keep the result for the session.

    Real-photo cases run with the onnx image backend (the switch of ``real_photos.run``); every
    other case, the 4 official ones included, keeps the default backend.
    """
    raw = base_claims()[label]
    if perturbation != NO_PERTURBATION:
        raw = degraded(raw, perturbation)
    if is_real_photo(label):
        with real_photos.image_backend("onnx"):
            return pipeline.process(raw)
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


def submitted_claims() -> dict[str, dict[str, Any]]:
    """Claims declared online during this session, by claim id: {"raw": record, "result": pipeline output}."""
    return st.session_state.setdefault("submitted", {})


STYLE = """
<style>
:root { --vc-navy: #0B2545; --vc-blue: #1D4ED8; --vc-soft: #EEF2FF; --vc-line: #E2E8F0; }
.block-container { padding-top: 3.5rem; max-width: 1200px; }
.vc-hero {
  background: linear-gradient(120deg, var(--vc-navy) 0%, var(--vc-blue) 100%);
  color: #fff; border-radius: 16px; padding: 1.4rem 1.8rem; margin-bottom: 1.4rem;
}
.vc-hero h1 { color: #fff; font-size: 2rem; margin: 0; padding: 0; letter-spacing: .5px; }
.vc-hero p { margin: .35rem 0 .8rem 0; opacity: .9; }
.vc-badge {
  display: inline-block; background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.3);
  border-radius: 999px; padding: .15rem .7rem; margin: 0 .4rem .3rem 0; font-size: .8rem;
}
div[data-testid="stMetric"] {
  background: #fff; border: 1px solid var(--vc-line); border-radius: 12px; padding: .8rem 1rem;
  box-shadow: 0 1px 3px rgba(15, 23, 42, .06);
}
div[data-testid="stForm"] { border-radius: 14px; border-color: var(--vc-line); background: #fff; }
div[data-testid="stExpander"] details { border-radius: 12px; }
.stTabs [data-baseweb="tab-list"] { gap: .25rem; }
.stTabs [data-baseweb="tab"] { border-radius: 8px 8px 0 0; padding: .4rem .9rem; }
.stTabs [aria-selected="true"] { background: var(--vc-soft); font-weight: 600; }
section[data-testid="stSidebar"] { background: #F8FAFC; border-right: 1px solid var(--vc-line); }
.stButton button, .stDownloadButton button,
div[data-testid="stFormSubmitButton"] button { border-radius: 10px; }
.vc-steps { display: flex; gap: .6rem; margin: .6rem 0 1rem 0; flex-wrap: wrap; }
.vc-step {
  flex: 1; min-width: 150px; border: 1px solid var(--vc-line); border-radius: 10px; padding: .5rem .7rem;
  color: #64748B; background: #fff;
}
.vc-step span {
  display: inline-block; width: 1.4rem; height: 1.4rem; line-height: 1.4rem; text-align: center;
  border-radius: 50%; background: var(--vc-line); margin-right: .5rem; font-size: .8rem;
}
.vc-step-done { color: var(--vc-navy); border-color: var(--vc-blue); background: var(--vc-soft); }
.vc-step-done span { background: var(--vc-blue); color: #fff; }
.vc-status { border-radius: 12px; padding: .9rem 1.1rem; margin-bottom: 1rem; border-left: 6px solid; }
.vc-ok { background: #ECFDF5; border-color: #059669; }
.vc-no { background: #FEF2F2; border-color: #DC2626; }
.vc-pending { background: #FFFBEB; border-color: #D97706; }
</style>
"""


def apply_style() -> None:
    """Theme of the demo: CSS on top of .streamlit/config.toml, then the header banner."""
    st.markdown(STYLE, unsafe_allow_html=True)
    st.markdown(
        '<div class="vc-hero"><h1>VeriClaim</h1>'
        "<p>Arbitrage de sinistres auto explicable et traçable : formulaire, devis et photos → preuves "
        "citées → décision, routage et projet de lettre.</p>"
        '<span class="vc-badge">Arbitre déterministe</span>'
        '<span class="vc-badge">Citations vérifiées</span>'
        '<span class="vc-badge">Humain dans la boucle</span>'
        '<span class="vc-badge">Sans API externe</span>'
        '<span class="vc-badge">Équipe TwinNeurons</span></div>',
        unsafe_allow_html=True,
    )


def remember(trace: ClaimTrace) -> None:
    """Make a processed claim available to the review portal (unless already reviewed)."""
    current = session_traces().get(trace.claim_id)
    if current is None or current.decision.review is None:
        session_traces()[trace.claim_id] = trace
