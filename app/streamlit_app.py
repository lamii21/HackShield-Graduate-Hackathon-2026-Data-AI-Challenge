"""VeriClaim demo: claim view, evidence, fraud signals, decision, letter and trace.

Run: streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vericlaim import config, intake, pipeline  # noqa: E402

st.set_page_config(page_title="VeriClaim · TwinNeurons", layout="wide")
st.title("VeriClaim")
st.caption("Arbitrage de sinistres auto explicable et traçable · équipe TwinNeurons")

claims = intake.load_synthetic_claims()
options = {**{cid: raw for cid, raw in claims.items()}, "CLM-DEMO-001 (sample)": intake.load_sample_claim()}
choice = st.sidebar.selectbox("Dossier", list(options))
raw = options[choice]

with st.sidebar.expander("Dossier entrant (JSON)"):
    st.json({k: v for k, v in raw.items() if not k.startswith("_")})

result = pipeline.process(raw)
d, store, trace = result["decision"], result["evidence_store"], result["trace"]

ROUTE_COLOR = {"automatic": "green", "human_review": "orange", "fraud_review": "red"}
c1, c2, c3, c4 = st.columns(4)
c1.metric("Décision", d.decision)
c2.markdown(f"**Routage**  \n:{ROUTE_COLOR[d.route]}[{d.route}]")
c3.metric("Risque de fraude", f"{d.fraud_score:.2f}", d.fraud_risk, delta_color="off")
c4.metric("Montant éligible", f"{d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else "-")

st.subheader("Raisonnement de l'arbitre (aveugle aux pièces brutes)")
state = getattr(d.state, "value", d.state)
st.caption(f"Règle appliquée : `{d.rule}` · état : `{state}`")
for s in d.statements:
    st.markdown(f"- {s.text}  \n  ↳ citations : `{'`, `'.join(s.citations)}`")
if d.errors:
    st.warning("États d'erreur : " + "; ".join(f"{e.state.value} — {e.message}" for e in d.errors))

tab_ev, tab_fraud, tab_img, tab_letter, tab_trace = st.tabs(
    ["EvidenceStore", "Signaux de fraude", "Images", "Projet de lettre", "Trace"]
)
with tab_ev:
    if store:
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
            width="stretch",
        )
        st.write("Cohérence :", store.consistency.status)
        for i in store.consistency.issues:
            st.markdown(f"- {i}")
with tab_fraud:
    if store and store.fraud.details:
        st.dataframe([s.model_dump() for s in store.fraud.details], width="stretch")
    else:
        st.info("Aucun signal de fraude.")
    st.caption("Un signal n'est pas une preuve de fraude (clause C-04) : il déclenche une revue humaine.")
with tab_img:
    base = Path(raw["_base_dir"])
    refs = [a if isinstance(a, str) else a["path"] for a in raw.get("attachments", [])]
    imgs = [base / r for r in refs if Path(r).suffix.lower() in config.SUPPORTED_IMAGE_EXT]
    cols = st.columns(max(len(imgs), 1))
    for col, p in zip(cols, imgs, strict=False):
        if p.is_file():
            col.image(str(p), caption=p.name)
with tab_letter:
    st.text(d.letter or "")
with tab_trace:
    st.json(trace.model_dump(mode="json"))
    st.download_button(
        "Télécharger la trace", trace.model_dump_json(indent=2), file_name=f"{d.claim_id}-trace.json"
    )
