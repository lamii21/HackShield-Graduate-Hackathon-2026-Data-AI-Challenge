"""Presentation deck: built from results/, one page per slide, overflow is an error."""

import pymupdf
import pytest

from vericlaim import slides


def test_deck_has_6_to_8_slides_each_on_one_page(tmp_path):
    out = slides.render(slides.build_slides(), tmp_path / "slides.pdf")
    doc = pymupdf.open(str(out))
    assert 6 <= doc.page_count <= 8
    assert doc[0].rect.width > doc[0].rect.height  # 16:9 landscape
    assert "VeriClaim" in doc[0].get_text()


def test_a_slide_that_overflows_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="slide 1"):
        slides.render(["<p>" + "texte trop long " * 2000 + "</p>"], tmp_path / "x.pdf")
