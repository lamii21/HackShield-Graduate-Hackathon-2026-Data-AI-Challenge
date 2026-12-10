"""Evaluation dashboard: reads results/ produced by `python tasks.py eval` (nothing is computed here)."""

from __future__ import annotations

import streamlit as st

from vericlaim import config

from .common import load_json

HEADLINE = [
    ("outcome_accuracy", "Dossiers correctement décidés (décision + routage)", "pct"),
    ("decision_accuracy", "Décision exacte", "pct"),
    ("route_accuracy", "Routage exact", "pct"),
    ("automatic_precision", "Précision des décisions automatiques", "pct"),
    ("human_review_rate", "Taux de revue humaine", "pct"),
    ("required_citation_recall", "Rappel des clauses requises", "pct"),
    ("invalid_citation_rate", "Citations invalides", "pct"),
    ("fraud_score_auc", "AUC du score de risque", "num"),
    ("latency_ms_mean", "Latence moyenne (ms / dossier)", "num"),
    ("latency_ms_p95", "Latence p95 (ms / dossier)", "num"),
    ("estimated_cost_eur_per_claim", "Coût estimé (EUR / dossier)", "num"),
]


def _fmt(v, kind: str) -> str:
    if v is None:
        return "-"
    return f"{v:.1%}" if kind == "pct" else f"{v:g}"


SPLIT_NAMES = {
    "official_cases": "cas officiels",
    "dev": "dev",
    "test": "test (vu en dév.)",
    "final_test": "test final (référence)",
}


def _headline(m: dict) -> None:
    splits = [s for s in SPLIT_NAMES if s in m]
    rows = []
    for key, label, kind in HEADLINE:
        rows.append({"métrique": label, **{SPLIT_NAMES[s]: _fmt(m[s].get(key), kind) for s in splits}})
    rows.append(
        {"métrique": "Nombre de dossiers", **{SPLIT_NAMES[s]: str(m[s].get("n", "-")) for s in splits}}
    )
    st.dataframe(rows, hide_index=True, width="stretch")


def _fraud(t: dict, split: str) -> None:
    det = t.get("fraud_review_detection", {})
    c = st.columns(4)
    c[0].metric("Précision revue fraude", _fmt(det.get("precision"), "num"))
    c[1].metric("Rappel revue fraude", _fmt(det.get("recall"), "num"))
    c[2].metric("F1", _fmt(det.get("f1"), "num"))
    c[3].metric("Faux positifs / négatifs", f"{det.get('fp', '-')} / {det.get('fn', '-')}")
    for name, key in (("Faux négatifs", "fraud_false_negatives"), ("Faux positifs", "fraud_false_positives")):
        rows = t.get(key) or []
        if rows:
            st.markdown(f"**{name} ({split})**")
            st.dataframe(
                [
                    {
                        "dossier": r.get("claim_id"),
                        "scénario": r.get("scenario"),
                        "perturbation": r.get("perturbation"),
                        "routage attendu": r.get("expected_route"),
                        "routage": r.get("route"),
                        "score": r.get("fraud_score"),
                        "étape en cause": "; ".join(
                            f"{k}: {', '.join(v)}" for k, v in (r.get("stage_problems") or {}).items()
                        ),
                    }
                    for r in rows
                ],
                hide_index=True,
                width="stretch",
            )


def _confusion(t: dict, split: str) -> None:
    conf = t.get("route_confusion") or {}
    if conf:
        st.markdown(f"**Routage : attendu (lignes) × obtenu (colonnes), {split}**")
        st.dataframe([{"attendu": k, **v} for k, v in conf.items()], hide_index=True, width="stretch")
    errs = t.get("errors_by_stage") or {}
    if errs:
        st.markdown(f"**Erreurs attribuées à la première étape en échec ({split})**")
        st.dataframe([{"étape": k, "erreurs": v} for k, v in errs.items()], hide_index=True, width="stretch")
    by_p = t.get("by_perturbation") or {}
    if by_p:
        st.markdown(f"**Exactitude par perturbation ({split})**")
        held = set((load_json("metrics.json") or {}).get("protocol", {}).get("held_out_perturbations", []))
        held |= set((load_json("metrics-final.json") or {}).get("protocol", {}).get("held_out_types", []))
        st.dataframe(
            [
                {
                    "perturbation": k,
                    "réservée au test": k in held,
                    "n": v["n"],
                    "exactitude": _fmt(v["outcome_accuracy"], "pct"),
                }
                for k, v in by_p.items()
            ],
            hide_index=True,
            width="stretch",
        )


def _retrieval() -> None:
    r = load_json("retrieval.json")
    if not r:
        st.info("Lancer `python -m vericlaim.contract` pour mesurer la recherche de clauses.")
        return
    st.markdown(f"**Recherche de clauses** ({r['probes']} requêtes paraphrasées, écrites à la main)")
    st.dataframe(
        [{"mode": x["mode"], "hit@1": x["hit_at_1"], "MRR": x["mrr"]} for x in r["runs"]],
        hide_index=True,
        width="stretch",
    )


def page() -> None:
    """Render the evaluation dashboard."""
    st.markdown("### Évaluation")
    m = load_json("metrics.json")
    if not m:
        st.warning("`results/metrics.json` absent : lancer `python tasks.py eval`.")
        return
    st.caption(m.get("note", ""))
    final = (load_json("metrics-final.json") or {}).get("final_test")
    if final:
        m = {**m, "final_test": final}
        st.caption(
            "« test final (référence) » : split tiré une seule fois au gel du code, avec une graine jamais "
            "utilisée (D-16). Les onglets ci-dessous le détaillent."
        )
    _headline(m)
    key = "final_test" if final else "test"
    detail = m.get(key, {})
    tabs = st.tabs(["Fraude", "Routage et erreurs", "Recherche de clauses", "Figures"])
    with tabs[0]:
        _fraud(detail, SPLIT_NAMES[key])
    with tabs[1]:
        _confusion(detail, SPLIT_NAMES[key])
    with tabs[2]:
        _retrieval()
    with tabs[3]:
        for p in sorted((config.RESULTS_DIR / "plots").glob("*.png")):
            st.image(str(p), caption=p.stem)
