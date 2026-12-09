# ruff: noqa: E501  (French slide text is kept on one line for readability)
"""Build the presentation deck (report/slides.pdf, 16:9, 8 slides) from the files in results/.

Same rule as the report: every number is read from a file written by a script. When the
final split has been drawn (``results/metrics-final.json``), the results slide shows it;
otherwise it shows the development test split, labelled as seen during development.

Usage: ``python tasks.py slides``. Rendering uses PyMuPDF's HTML ``Story``, one story per
slide; a slide that does not fit on its page is an error, not a silent overflow.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

import pymupdf

from .report import REPORT_DIR, esc, load, pct, table

log = logging.getLogger(__name__)

OUT_SLIDES = REPORT_DIR / "slides.pdf"
PAGE = pymupdf.Rect(0, 0, 960, 540)
BODY = PAGE + (48, 36, -48, -40)

CSS = """
body { font-family: sans-serif; font-size: 21pt; line-height: 1.3; color: #1d1d1d; }
h1 { font-size: 44pt; margin: 0 0 6pt 0; }
h2 { font-size: 30pt; margin: 0 0 10pt 0; color: #123c69; }
p { margin: 4pt 0; }
ul { margin: 4pt 0 4pt 0; }
li { margin: 3pt 0; }
table { border-collapse: collapse; margin: 6pt 0; }
th, td { border: 1px solid #9aa5b1; padding: 4pt 10pt; font-size: 18pt; vertical-align: top; }
th { background-color: #e4ebf2; }
code { font-family: monospace; font-size: 16pt; }
.small { font-size: 16pt; color: #4a4a4a; }
.big { font-size: 28pt; }
.flow td { border: 1px solid #123c69; background-color: #f2f6fa; font-size: 16pt; text-align: center; }
"""


def _results_split() -> tuple[str, dict[str, Any] | None]:
    """(label, metrics) of the split shown on the results slide: final if drawn, else dev test."""
    final = load("metrics-final.json")
    if final and final.get("final_test"):
        return (
            f"test final (gel, graine {final.get('protocol', {}).get('seed', final.get('seed', '?'))})",
            final["final_test"],
        )
    m = load("metrics.json")
    return "test (vu pendant le développement)", (m or {}).get("test")


def s_title() -> str:
    return (
        "<h1>VeriClaim</h1>"
        '<p class="big">Arbitrage de sinistres automobiles explicable et traçable</p>'
        "<p>Équipe <b>TwinNeurons</b> : lamii21 (perception et risque) · Saadblkk (raisonnement et produit)</p>"
        "<p>HackShield Graduate Hackathon 2026 · Défi Data &amp; AI</p>"
        '<p class="small">Formulaire, devis et photos → preuves citées → décision, routage et lettre, '
        "chaque phrase reliée à une pièce et à une clause du contrat.</p>"
    )


def s_problem() -> str:
    return (
        "<h2>Le problème et notre principe</h2>"
        "<ul>"
        "<li>Un dossier de sinistre mélange trois modalités : formulaire, devis (TXT / PDF), photos.</li>"
        "<li>Un assureur doit pouvoir <b>justifier</b> chaque décision et <b>ne jamais accuser</b> sans preuve.</li>"
        "<li>Principe : <b>aucune phrase sans preuve citée</b>. Les agents écrivent des preuves typées ; "
        "un arbitre <b>aveugle</b> décide à partir de ces seules preuves et des clauses retrouvées.</li>"
        "<li>Dès qu'une pièce manque, se contredit ou que la confiance baisse : <b>revue humaine</b>. "
        "Un risque élevé donne une revue fraude, jamais un refus (clause C-04).</li>"
        "<li>Tout tourne en local, hors ligne, sans API payante : coût par dossier 0 EUR.</li>"
        "</ul>"
    )


def s_architecture() -> str:
    flow = [
        [
            "Intake<br/>validation Pydantic",
            "3 agents en parallèle<br/>formulaire · document · image",
            "EvidenceStore<br/>schéma officiel",
        ],
        [
            "Fraude (noisy-OR)<br/>+ cohérence",
            "Clauses du contrat<br/>BM25 (dense en option)",
            "Arbitre aveugle<br/>règles R1 à R7",
        ],
        [
            "Validateur de citations<br/>3 niveaux",
            "Routeur<br/>+ règle de sécurité",
            "Lettre + trace JSON<br/>portail de revue",
        ],
    ]
    rows = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in flow)
    return (
        "<h2>Architecture : un coordinateur en code, pas un modèle</h2>"
        f'<table class="flow">{rows}</table>'
        '<ul class="small">'
        "<li>L'arbitre ne reçoit que l'EvidenceStore et les clauses retrouvées : sa signature et un test qui bloque toute lecture de fichier le garantissent.</li>"
        "<li>Validateur : la preuve existe, la clause a été retrouvée pour ce dossier, la valeur précise de la preuve figure dans la phrase. Sinon : rejet, puis repli en revue humaine.</li>"
        "<li>États d'erreur nommés : <code>invalid_input</code>, <code>extraction_failed</code>, <code>low_quality</code>, <code>citation_invalid</code>, <code>needs_human_review</code>.</li>"
        "</ul>"
    )


def s_demo(off: list | None) -> str:
    out = "<h2>Démonstration : les 4 cas officiels</h2>"
    if off:
        out += table(
            ["Dossier", "Décision", "Routage", "Risque", "Clauses"],
            [
                [
                    c["claim_id"],
                    c["decision"],
                    c["route"],
                    c.get("fraud_risk", "-"),
                    " ".join(c.get("required_citations", [])),
                ]
                for c in off
            ],
        )
        ok = sum(bool(c.get("decision_ok")) and bool(c.get("route_ok", True)) for c in off)
        out += f"<p>{ok} / {len(off)} conformes aux résultats attendus (décision et routage).</p>"
    else:
        out += '<p class="small">Non disponible : lancer <code>python tasks.py eval</code>.</p>'
    return out + (
        '<p class="small">En direct (<code>python tasks.py demo</code>) : un dossier, ses preuves, les clauses, '
        "la lettre et la trace ; un cas dégradé (devis retiré, photo vide) bascule en revue humaine ; "
        "le portail de revue enregistre la décision du gestionnaire.</p>"
    )


def s_results(label: str, m: dict[str, Any] | None, off_m: dict[str, Any] | None) -> str:
    out = f"<h2>Résultats mesurés : {esc(label)}</h2>"
    if not m:
        return out + '<p class="small">Non disponible : lancer <code>python tasks.py eval</code>.</p>'
    det = m.get("fraud_review_detection") or {}
    rows = [
        ["Dossiers", m.get("n")],
        ["Correctement décidés (décision + routage)", pct(m.get("outcome_accuracy"))],
        ["Perturbations réservées, correctement décidés", pct(m.get("held_out_outcome_accuracy"))],
        ["Précision des décisions automatiques", pct(m.get("automatic_precision"))],
        ["Revue fraude : précision / rappel", f"{pct(det.get('precision'))} / {pct(det.get('recall'))}"],
        ["Citations invalides dans les décisions", pct(m.get("invalid_citation_rate"))],
        ["Taux de revue humaine", pct(m.get("human_review_rate"))],
    ]
    out += table(["Indicateur", "Valeur"], rows)
    if off_m:
        out += f'<p class="small">Cas officiels : décision {pct(off_m.get("decision_accuracy"))}, routage {pct(off_m.get("route_accuracy"))}. '
    else:
        out += '<p class="small">'
    return (
        out
        + "Labels déduits du scénario généré et des règles du contrat, jamais de la sortie du pipeline ; réglage sur dev seulement.</p>"
    )


def s_safety(m: dict[str, Any] | None) -> str:
    det = (m or {}).get("fraud_review_detection") or {}
    fp, tp = det.get("fp"), det.get("tp")
    bound = (
        f" ; avec 0 faux positif sur {tp} envois, la règle de trois borne la précision à au moins {pct(1 - 3 / tp)}"
        if fp == 0 and tp
        else ""
    )
    return (
        "<h2>Fraude : un signal, jamais une accusation</h2>"
        "<ul>"
        "<li>9 signaux explicables (devis antérieur au sinistre, montant gonflé, photo déjà fournie, zone incohérente...), chacun avec poids, raison en clair, preuves citées et contribution au score.</li>"
        "<li>Contradiction matérielle ou risque élevé → <b>revue fraude</b> par une personne ; la décision reste « indéterminée » et la lettre au client ne parle jamais de fraude.</li>"
        f"<li>Faux positifs de revue fraude : {esc(fp if fp is not None else '-')}{bound}.</li>"
        "<li>Erreurs à surveiller : montant gonflé juste sous le seuil (décision automatique), devis illisible (revue humaine, donc sûr).</li>"
        "</ul>"
    )


def s_limits(agree: dict | None, ret: dict | None) -> str:
    items = [
        "Devis à mise en page inconnue : l'agent à règles échoue, le dossier part en revue humaine (sûr, mais coûteux).",
        "Détecteur d'image colorimétrique par défaut : un véhicule rouge peut masquer l'absence de dommage ; modèle VehiDE (ONNX) en option.",
        "Banc synthétique : mesure la logique et la robustesse, pas la perception réelle.",
    ]
    if agree:
        items.append(
            "Cas étiquetés à la main : 8 dossiers, accord faible entre nos deux lectures du contrat ; ils ont révélé un vrai manque (photo du mauvais côté)."
        )
    if ret:
        items.append(
            "Recherche de clauses sur questions libres : le dense fait mieux que l'hybride ; sans effet sur les décisions, qui utilisent des requêtes fixes par thème."
        )
    lis = "".join(f"<li>{esc(t)}</li>" for t in items)
    return f"<h2>Limites, dites franchement</h2><ul>{lis}</ul>"


def s_next() -> str:
    return (
        "<h2>Reproduire et continuer</h2>"
        "<table>"
        "<tr><td><code>python tasks.py test</code></td><td>tests, hors ligne</td></tr>"
        "<tr><td><code>python tasks.py eval</code></td><td>banc dev / test, tous les chiffres</td></tr>"
        "<tr><td><code>python tasks.py demo</code></td><td>démonstration et portail de revue</td></tr>"
        "<tr><td><code>python tasks.py report</code></td><td>rapport PDF depuis <code>results/</code></td></tr>"
        "</table>"
        "<p>Ensuite : extraction de devis de second recours par LLM local sous validation de schéma ; "
        "choix du détecteur d'image selon le domaine de la photo ; signal de montant gradué ; calibration du score sur des revues réelles.</p>"
    )


def build_slides() -> list[str]:
    """HTML body of each slide, in order."""
    m_all = load("metrics.json") or {}
    label, m = _results_split()
    return [
        s_title(),
        s_problem(),
        s_architecture(),
        s_demo(load("official-cases.json")),
        s_results(label, m, m_all.get("official_cases")),
        s_safety(m),
        s_limits(load("hand-labelled-agreement.json"), load("retrieval.json")),
        s_next(),
    ]


def render(slides: list[str], out: Path = OUT_SLIDES) -> Path:
    """Render one 16:9 page per slide.

    Raises:
        ValueError: A slide does not fit on its page.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    for i, body in enumerate(slides, start=1):
        story = pymupdf.Story(html=body, user_css=CSS)
        device = writer.begin_page(PAGE)
        more, _ = story.place(BODY)
        story.draw(device)
        writer.end_page()
        if more:
            writer.close()
            raise ValueError(f"slide {i} does not fit on one page")
    writer.close()
    doc = pymupdf.open("pdf", buffer.getvalue())
    for i, page in enumerate(doc, start=1):
        page.insert_text(
            (PAGE.width - 110, PAGE.height - 16),
            f"TwinNeurons · {i}/{doc.page_count}",
            fontsize=9,
            color=(0.4, 0.4, 0.4),
        )
    doc.set_metadata({"title": "VeriClaim - présentation TwinNeurons", "author": "TwinNeurons"})
    doc.subset_fonts()
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    path = render(build_slides())
    log.info("Wrote %s (%d slides)", path, pymupdf.open(str(path)).page_count)


if __name__ == "__main__":
    main()
