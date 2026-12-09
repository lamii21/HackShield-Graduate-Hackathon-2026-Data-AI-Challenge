"""VeriClaim demo: claim view, review portal and evaluation dashboard.

Run: python tasks.py demo   (or: streamlit run app/streamlit_app.py)
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(APP_DIR.parent / "src"), str(APP_DIR)]

from views import claim_view, eval_view, review_view  # noqa: E402
from views.common import load_json  # noqa: E402

st.set_page_config(page_title="VeriClaim · TwinNeurons", layout="wide")
st.title("VeriClaim")
st.caption(
    "Arbitrage de sinistres auto explicable et traçable : formulaire, devis et photos → preuves citées → "
    "décision, routage et projet de lettre · équipe TwinNeurons"
)


def _about() -> None:
    m = load_json("metrics.json") or {}
    test = m.get("test", {})
    with st.sidebar.expander("À propos du modèle", expanded=False):
        st.markdown(
            "- Arbitre **déterministe à règles**, aveugle aux fichiers bruts\n"
            "- Chaque phrase cite des preuves et des clauses, vérifiées sur 3 niveaux\n"
            "- Score de risque explicable : jamais une preuve de fraude (C-04)"
        )
        if test:
            st.markdown(
                f"Split test ({test.get('n')} dossiers) : "
                f"**{test.get('outcome_accuracy', 0):.1%}** bien décidés · "
                f"citations invalides **{test.get('invalid_citation_rate', 0):.0%}** · "
                f"revue humaine {test.get('human_review_rate', 0):.0%} · "
                f"latence p95 {test.get('latency_ms_p95', '-')} ms"
            )


nav = st.navigation(
    [
        st.Page(claim_view.page, title="Dossier", url_path="dossier", default=True),
        st.Page(review_view.page, title="Portail de revue", url_path="revue"),
        st.Page(eval_view.page, title="Évaluation", url_path="evaluation"),
    ]
)
_about()
nav.run()
