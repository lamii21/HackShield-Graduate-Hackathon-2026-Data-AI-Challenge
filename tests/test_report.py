"""PDF report built from results/: required sections, no committed personal data."""

import re

import pymupdf

from vericlaim import report

REQUIRED_SECTIONS = [  # topics required by the organizers (13.9), wording of the rendered headings
    "Équipe",
    "Description du projet",
    "Architecture et flux",
    "Données et sources",
    "Modèles et algorithmes",
    "Modifications apportées au projet de départ",
    "Protocole",
    "Résultats et métriques",
    "prédictions correctes, erreurs, faux positifs",
    "Performance de la détection de fraude",
    "taux de revue humaine",
    "Temps de traitement et coût",
    "Limites",
    "Difficultés rencontrées",
    "méliorations",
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


def test_report_opens_with_a_cover_and_a_linked_table_of_contents(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_test_count", lambda: "0")
    monkeypatch.setattr(report, "TEAM_FILE", tmp_path / "absent.json")
    doc = pymupdf.open(str(report.render(report.build_html(), tmp_path / "r.pdf")))
    cover, contents = doc[0].get_text(), doc[1].get_text()
    assert "Rapport technique" in cover and "TwinNeurons" in cover
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", cover)  # no e-mail without the local file
    assert "Sommaire" in contents and "1. Équipe" in contents
    toc = doc.get_toc()
    assert toc and toc[0][1] == "1. Équipe"
    assert all(3 <= page <= doc.page_count for _, _, page in toc)  # bookmarks point at body pages
    assert "Équipe" in doc[toc[0][2] - 1].get_text()


def test_markdown_sections_are_converted():
    html = report.md_to_html(
        "<!-- generated -->\n## 4. Fraude\n\nTexte **gras** et `code`.\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n- un\n- deux\n"
    )
    assert "generated" not in html and "<h2>4. Fraude</h2>" in html
    assert "<b>gras</b>" in html and "<code>code</code>" in html
    assert "<th>a</th>" in html and "<td>2</td>" in html and "---" not in html
    assert "<ul><li>un</li><li>deux</li></ul>" in html


def test_headings_are_numbered_in_document_order():
    out = report.number_headings("<h2>4. A</h2><h3>4.1 x</h3><h2>B</h2><h3>y</h3><h3>z</h3>")
    assert out == "<h2>1. A</h2><h3>1.1 x</h3><h2>2. B</h2><h3>2.1 y</h3><h3>2.2 z</h3>"


def test_rendered_sections_replace_built_in_ones(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "_test_count", lambda: "0")
    monkeypatch.setattr(report, "SECTIONS_DIR", tmp_path)
    (tmp_path / "04-performance-fraude.md").write_text(
        "## 4. Performance de la détection de fraude\n\nRendu.\n", encoding="utf-8"
    )
    html = report.build_html()
    assert "<p>Rendu.</p>" in html
    assert html.count("Performance de la détection de fraude") == 1
