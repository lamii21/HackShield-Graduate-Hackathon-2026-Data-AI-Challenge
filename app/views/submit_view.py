"""Policyholder space: declare a claim online, get an acknowledgement and a first answer."""

from __future__ import annotations

import datetime as dt
import tempfile
from html import escape as _escape
from pathlib import Path

import streamlit as st

from vericlaim import pipeline

from .common import remember, submitted_claims
from .submission import (
    ESTIMATE_EXT,
    INCIDENT_TYPES,
    MAX_PHOTOS,
    PHOTO_EXT,
    PHOTO_VIEWS,
    ClaimForm,
    Upload,
    build_claim,
    check,
    customer_status,
    load_policies,
    new_claim_id,
    policy_summary,
)


def escape(text: str) -> str:
    """HTML-escape text shown inside our own markup (quotes kept: they are never in an attribute)."""
    return _escape(text, quote=False)


STEPS = ["Déclaration reçue", "Pièces analysées", "Décision"]


def _upload(f) -> Upload | None:
    return Upload(f.name, f.getvalue()) if f is not None else None


def _timeline(done: int) -> None:
    items = "".join(
        f'<div class="vc-step {"vc-step-done" if i < done else ""}"><span>{i + 1}</span>{escape(s)}</div>'
        for i, s in enumerate(STEPS)
    )
    st.markdown(f'<div class="vc-steps">{items}</div>', unsafe_allow_html=True)


def _receipt(entry: dict) -> None:
    d = entry["result"]["decision"]
    title, message, tone = customer_status(d)
    st.markdown(f"#### Accusé de réception · dossier `{d.claim_id}`")
    _timeline(3 if d.route == "automatic" else 2)
    st.markdown(
        f'<div class="vc-status vc-{tone}"><strong>{escape(title)}</strong><br>{escape(message)}</div>',
        unsafe_allow_html=True,
    )
    raw = entry["raw"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Déclaré le", raw["declared_at"])
    c2.metric("Montant déclaré", f"{raw['estimated_amount_eur']:g} EUR")
    c3.metric("Pièces jointes", len(raw["attachments"]))
    incident = raw["incident"]
    kind = INCIDENT_TYPES.get(incident["type"], incident["type"])
    st.caption(f"{kind} du {incident['date']} · contrat {raw['policy_id']}")
    if d.route == "automatic" and d.letter:
        with st.expander("Votre courrier", expanded=True):
            st.text(d.letter)
    st.caption(
        "Côté assureur, ce dossier est visible dans « Dossier » (analyse complète et trace) "
        "et, s'il attend un gestionnaire, dans le « Portail de revue »."
    )


def page() -> None:
    """Render the policyholder claim form."""
    st.markdown("### Déclarer un sinistre en ligne")
    st.caption(
        "Formulaire de l'assuré : la déclaration, le devis et les photos sont analysés immédiatement par "
        "le même pipeline que les dossiers des gestionnaires. Démo : choisissez un des contrats de test ; "
        "les fichiers restent dans un dossier temporaire de la session."
    )
    policies = load_policies()
    today = dt.date.today()

    with st.form("declaration", clear_on_submit=False):
        st.markdown("##### 1. Votre contrat")
        policy_id = st.selectbox(
            "Numéro de contrat", list(policies), format_func=lambda p: f"{p} · {policy_summary(policies[p])}"
        )
        st.markdown("##### 2. Le sinistre")
        a, b = st.columns(2)
        incident_type = a.selectbox("Type de sinistre", list(INCIDENT_TYPES), format_func=INCIDENT_TYPES.get)
        incident_date = b.date_input("Date du sinistre", value=today, max_value=today, format="DD/MM/YYYY")
        location = st.text_input("Lieu (facultatif)", placeholder="Ex. parking du centre commercial, Rabat")
        description = st.text_area(
            "Circonstances",
            placeholder="Ex. En reculant sur un parking, j'ai heurté un poteau avec l'arrière du véhicule.",
        )
        amount = st.number_input("Montant estimé (EUR)", min_value=0.0, step=50.0, value=0.0)
        st.markdown("##### 3. Pièces justificatives")
        c, d = st.columns(2)
        estimate = c.file_uploader("Devis de réparation", type=[e.lstrip(".") for e in ESTIMATE_EXT])
        photos = d.file_uploader(
            f"Photos des dégâts ({MAX_PHOTOS} au maximum)",
            type=[e.lstrip(".") for e in PHOTO_EXT],
            accept_multiple_files=True,
        )
        view = st.selectbox("Les photos montrent", list(PHOTO_VIEWS), format_func=PHOTO_VIEWS.get)
        certified = st.checkbox("Je certifie l'exactitude des informations déclarées.")
        sent = st.form_submit_button("Envoyer ma déclaration", type="primary")

    if sent:
        form = ClaimForm(
            policy_id=policy_id,
            incident_date=incident_date,
            incident_type=incident_type,
            description=description,
            amount_eur=float(amount),
            location=location,
            estimate=_upload(estimate),
            photos=[Upload(p.name, p.getvalue()) for p in photos or []],
            photo_view=view,
            certified=certified,
        )
        problems = check(form, policies, today)
        if problems:
            st.error("Merci de corriger :\n" + "\n".join(f"- {p}" for p in problems))
        else:
            claim_id = new_claim_id(today)
            dest = Path(tempfile.mkdtemp(prefix="vericlaim-web-")) / claim_id
            raw = build_claim(form, policies, dest, today, claim_id)
            with st.spinner("Analyse de votre dossier..."):
                result = pipeline.process(raw)
            submitted_claims()[claim_id] = {"raw": raw, "result": result}
            remember(result["trace"])
            st.session_state["last_submission"] = claim_id

    last = st.session_state.get("last_submission")
    if last in submitted_claims():
        _receipt(submitted_claims()[last])
