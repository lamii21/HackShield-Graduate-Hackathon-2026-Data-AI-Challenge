"""Review portal: queue of claims routed to a human, reviewer decision recorded in the trace."""

from __future__ import annotations

import streamlit as st

from vericlaim import config, review

from .common import ROUTE_COLOR, ROUTE_LABEL, base_claims, session_traces

ACTIONS = {
    "confirm": "Confirmer la proposition",
    "override": "Modifier la décision (commentaire obligatoire)",
    "request_documents": "Demander des pièces",
}
DECISIONS = ["covered", "not_covered", "undetermined"]


def _all_traces():
    """Demo claims only: results/traces also holds test-split error examples, which stay out of the demo."""
    demo_ids = {raw.get("claim_id") for raw in base_claims().values()}
    traces = {
        cid: t
        for cid, t in review.load_traces(config.RESULTS_DIR / "traces", config.REVIEWS_DIR).items()
        if cid in demo_ids
    }
    for cid, t in session_traces().items():
        if cid not in traces or traces[cid].decision.review is None:
            traces[cid] = t
    return traces


def _form(t) -> None:
    d = t.decision
    st.markdown(f"**Proposition du système** : `{d.decision}` · règle `{d.rule}` · score {d.fraud_score:.2f}")
    for s in d.statements:
        st.markdown(f"- {s.text}  \n  ↳ `{'`, `'.join(s.citations)}`")
    if d.fraud_signals:
        st.markdown("**Signaux** (aucun n'est une preuve) : " + " ; ".join(d.fraud_signals))
    with st.form(f"review-{t.claim_id}"):
        reviewer = st.text_input("Gestionnaire", value=st.session_state.get("reviewer", ""))
        action = st.radio("Action", list(ACTIONS), format_func=ACTIONS.get, horizontal=True)
        final = st.selectbox("Décision finale", DECISIONS, index=DECISIONS.index(d.decision))
        comment = st.text_area("Commentaire")
        if st.form_submit_button("Enregistrer dans la trace"):
            try:
                reviewed = review.record(t, reviewer, action, final, comment)
            except review.ReviewError as exc:
                st.error(str(exc))
                return
            path = review.save(reviewed)
            session_traces()[t.claim_id] = reviewed
            st.session_state["reviewer"] = reviewer
            st.success(f"Revue enregistrée dans {path.relative_to(config.ROOT)}")
            st.rerun()


def page() -> None:
    """Render the review portal."""
    st.markdown("### Portail de revue (humain dans la boucle)")
    st.caption(
        "Les dossiers en revue humaine ou en revue fraude attendent ici. La décision du gestionnaire est "
        "ajoutée à la trace (étape `human_review`) à côté de la proposition du système, qui reste visible."
    )
    traces = _all_traces()
    waiting = review.queue(traces)
    done = [t for t in traces.values() if t.decision and t.decision.review]

    c1, c2 = st.columns(2)
    c1.metric("En attente", len(waiting))
    c2.metric("Revus", len(done))
    if not waiting:
        st.info(
            "File vide. Les dossiers traités dans la vue « Dossier » qui demandent une revue "
            "apparaissent ici."
        )
    for t in waiting:
        d = t.decision
        with st.expander(f"{t.claim_id} · :{ROUTE_COLOR[d.route]}[{ROUTE_LABEL[d.route]}] · {d.rule}"):
            _form(t)

    if done:
        st.markdown("#### Dossiers revus")
        st.dataframe(
            [
                {
                    "dossier": t.claim_id,
                    "proposition": t.decision.decision,
                    "routage": t.decision.route,
                    "action": t.decision.review.action,
                    "décision finale": t.decision.review.final_decision,
                    "gestionnaire": t.decision.review.reviewer,
                    "commentaire": t.decision.review.comment,
                }
                for t in sorted(done, key=lambda t: t.claim_id)
            ],
            hide_index=True,
            width="stretch",
        )
