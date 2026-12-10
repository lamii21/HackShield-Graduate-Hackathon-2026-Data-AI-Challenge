"""Claim view: agents, EvidenceStore, clauses, fraud signals, decision with citations, letter, trace."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from vericlaim import config
from vericlaim.contract import default_retriever

from .common import (
    NO_PERTURBATION,
    PERTURBATION_LABELS,
    ROUTE_COLOR,
    ROUTE_LABEL,
    base_claims,
    clause_texts,
    remember,
    run,
    submitted_claims,
)

ONLINE_SUFFIX = " (déclaré en ligne)"
STATUS_ICON = {"ok": "✅", "warning": "⚠️", "error": "❌", "skipped": "⏭️"}


def _pick() -> tuple[str, str]:
    claims = base_claims()
    online = [f"{cid}{ONLINE_SUFFIX}" for cid in submitted_claims()]
    label = st.sidebar.selectbox(
        "Dossier",
        [*list(claims), *online],
        help="Les 4 cas officiels, le dossier exemple, les dossiers déclarés en ligne pendant la session "
        "et des photos réelles si le modèle VehiDE est importé.",
    )
    pert = st.sidebar.selectbox(
        "Cas dégradé",
        [NO_PERTURBATION, *PERTURBATION_LABELS],
        format_func=lambda k: PERTURBATION_LABELS.get(k, k),
        help="Applique une perturbation du banc d'évaluation à une copie du dossier.",
    )
    return label, pert


def _header(d) -> None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Décision", d.decision)
    c2.markdown(f"**Routage**  \n:{ROUTE_COLOR[d.route]}[{ROUTE_LABEL[d.route]}]")
    c3.metric("Score de risque", f"{d.fraud_score:.2f}", d.fraud_risk, delta_color="off")
    c4.metric(
        "Montant éligible", f"{d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else "-"
    )
    state = getattr(d.state, "value", d.state)
    st.caption(f"Règle : `{d.rule}` · état : `{state}` · confiance : {d.confidence:.2f}")
    if d.confidence < config.MIN_KEY_EVIDENCE_CONFIDENCE:
        st.warning(
            f"Confiance faible ({d.confidence:.2f} < {config.MIN_KEY_EVIDENCE_CONFIDENCE}) : "
            "la décision doit être vérifiée par un gestionnaire."
        )
    if d.route == "fraud_review":
        st.info(
            "Revue fraude : des signaux demandent une vérification. Un signal n'est pas une preuve (C-04)."
        )


def _agents(trace) -> None:
    st.subheader("Étapes du pipeline")
    rows = [
        {
            "étape": s.stage,
            "statut": f"{STATUS_ICON[s.status]} {s.status}",
            "ms": s.duration_ms,
            "entrées": ", ".join(s.input_refs)[:80],
            "relances": s.retries,
            "erreurs": "; ".join(f"{e.state.value}: {e.message}" for e in s.errors)[:160],
        }
        for s in trace.stages
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


def _statements(d, store) -> None:
    st.subheader("Décision de l'arbitre aveugle")
    st.caption(
        "L'arbitre ne reçoit que l'EvidenceStore validé et les clauses retrouvées, jamais les fichiers."
    )
    clauses = clause_texts()
    for i, s in enumerate(d.statements, start=1):
        st.markdown(f"**{i}.** {s.text}")
        with st.expander(f"Citations ({len(s.citations)}) : {', '.join(s.citations)}"):
            for c in s.citations:
                ev = store.get(c) if store else None
                if ev is not None:
                    st.markdown(
                        f"`{c}` · {ev.source_type} · confiance {ev.confidence:g}  \n{ev.claim}  \n"
                        f"_source : {ev.source_ref or '-'}_"
                    )
                else:
                    st.markdown(f"`{c}` · {clauses.get(c, 'clause inconnue')}")
    report = d.citation_report
    if report:
        st.caption(
            f"Validation des citations : {report.valid_rate:.0%} valides sur {len(report.checks)} · "
            f"tentatives : {report.attempts} · sorties rejetées : {report.rejected_attempts}"
        )
    if d.errors:
        st.warning(
            "États d'erreur : " + " ; ".join(f"{e.state.value} ({e.stage}) : {e.message}" for e in d.errors)
        )


def _evidence(d, store) -> None:
    if not store:
        st.info("Aucun EvidenceStore : le dossier a été rejeté avant les agents.")
        return
    st.dataframe(
        [
            {
                "evidence_id": e.evidence_id,
                "source": e.source_type,
                "ref": e.source_ref,
                "conclusion": e.claim,
                "confiance": e.confidence,
                "cité": e.evidence_id in d.citations,
            }
            for e in store.evidences
        ],
        hide_index=True,
        width="stretch",
    )
    st.markdown(f"**Cohérence entre modalités : `{store.consistency.status}`**")
    for i in store.consistency.details:
        st.markdown(f"- `{i.severity}` **{i.code}** : {i.description} ({', '.join(i.evidence_ids)})")


def _clauses(trace) -> None:
    stage = next((s for s in trace.stages if s.stage == "contract_reasoner"), None)
    if stage is None:
        st.info("Pas de recherche de clauses pour ce dossier.")
        return
    st.caption(f"Mode de recherche : `{trace.config.get('retrieval')}` · {default_retriever().mode} chargé")
    texts = clause_texts()
    st.dataframe(
        [
            {
                "thème": h["tag"],
                "clause": h["clause_id"],
                "rang": h["rank"],
                "score": h["score"],
                "texte": texts.get(h["clause_id"], ""),
            }
            for h in stage.details.get("hits", [])
        ],
        hide_index=True,
        width="stretch",
    )


def _fraud(store) -> None:
    if store and store.fraud.details:
        st.dataframe(
            [
                {
                    "signal": s.code,
                    "poids": s.weight,
                    "contribution": s.contribution,
                    "matériel (C-04)": s.material,
                    "raison": s.reason,
                    "preuves": ", ".join(s.evidence_ids),
                }
                for s in store.fraud.details
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(f"Méthode : `{store.fraud.method}` · contribution = baisse du score sans ce signal.")
    else:
        st.info("Aucun signal de fraude.")
    st.caption("Un signal n'est pas une preuve de fraude (clause C-04) : il déclenche une revue humaine.")


def _images(raw) -> None:
    base = Path(raw["_base_dir"])
    refs = [a if isinstance(a, str) else a["path"] for a in raw.get("attachments", [])]
    imgs = [base / r for r in refs if Path(r).suffix.lower() in config.SUPPORTED_IMAGE_EXT]
    shown = [p for p in imgs if p.is_file()]
    if not shown:
        st.info("Aucune photo lisible dans ce dossier.")
    for col, p in zip(st.columns(max(len(shown), 1)), shown, strict=False):
        col.image(str(p), caption=p.name)


def page() -> None:
    """Render the claim view."""
    label, pert = _pick()
    if label.endswith(ONLINE_SUFFIX):
        entry = submitted_claims()[label.removesuffix(ONLINE_SUFFIX)]
        result, raw = entry["result"], entry["raw"]
        if pert != NO_PERTURBATION:
            st.sidebar.caption("Les cas dégradés s'appliquent aux dossiers de démonstration uniquement.")
    else:
        result, raw = run(label, pert), base_claims()[label]
    d, store, trace = result["decision"], result["evidence_store"], result["trace"]
    remember(trace)

    st.markdown(f"### Dossier `{d.claim_id}`")
    _header(d)
    _statements(d, store)
    tabs = st.tabs(
        ["Étapes", "EvidenceStore", "Clauses", "Signaux de fraude", "Photos", "Projet de lettre", "Trace"]
    )
    with tabs[0]:
        _agents(trace)
    with tabs[1]:
        _evidence(d, store)
    with tabs[2]:
        _clauses(trace)
    with tabs[3]:
        _fraud(store)
    with tabs[4]:
        _images(raw)
    with tabs[5]:
        st.text(d.letter or "")
    with tabs[6]:
        st.download_button(
            "Télécharger la trace JSON", trace.model_dump_json(indent=2), file_name=f"{d.claim_id}-trace.json"
        )
        st.json(trace.model_dump(mode="json"), expanded=False)
    with st.sidebar.expander("Dossier entrant (JSON)"):
        st.json({k: v for k, v in raw.items() if not k.startswith("_")})
