"""PDF report built from results/: required sections, no committed personal data."""

import re

import pymupdf

from vericlaim import report

REQUIRED_SECTIONS = [
    "Équipe",
    "Description du projet",
    "Architecture et flux",
    "Jeux de données et sources",
    "Modèles, algorithmes et technologies",
    "Modifications apportées au projet de départ",
    "Cas de test et protocole",
    "Résultats et métriques",
    "prédictions correctes, erreurs, faux positifs",
    "Performance de la détection de fraude",
    "taux de revue humaine",
    "Temps de traitement et coût",
    "Limites",
    "Difficultés rencontrées",
    "Améliorations possibles",
]


def test_report_has_every_required_section(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_test_count", lambda: "0")
    monkeypatch.setattr(report, "TEAM_FILE", tmp_path / "absent.json")
    html = report.build_html()
    for section in REQUIRED_SECTIONS:
        assert section in html, section
    assert "TwinNeurons" in html and "lamii21" in html and "Saadblkk" in html
    assert not re.search(
        r"[\w.+-]+@[\w-]+\.[\w.]+", html
    )  # emails stay placeholders unless a local, gitignored file provides them


def test_missing_results_are_shown_not_invented(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_test_count", lambda: "0")
    monkeypatch.setattr(report.config, "RESULTS_DIR", tmp_path)
    html = report.build_html()
    assert html.count("Non disponible") >= 5


def test_report_renders_a_pdf(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_test_count", lambda: "0")
    out = report.render(report.build_html(), tmp_path / "r.pdf")
    doc = pymupdf.open(str(out))
    assert doc.page_count >= 3
    assert "VeriClaim" in doc[0].get_text()
