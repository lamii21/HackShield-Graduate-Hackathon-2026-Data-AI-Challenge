"""Rendered documents: every number comes from a results file, and a bad placeholder is an error."""

import pytest

from vericlaim import config
from vericlaim.eval import render

TEMPLATES = sorted(p for d in render.TEMPLATE_DIRS for p in d.glob("*.md.tmpl"))
FAKE = {
    "metrics": {"test": {"n": 300, "acc": 0.95331, "ids": ["CLM-A", "CLM-B"], "none": []}},
    "config": config,
}


def test_formats_are_french():
    assert render.fmt(0.95331, "pct") == "95,3 %"
    assert render.fmt(1234, "int") == "1 234"
    assert render.fmt(["CLM-A", "CLM-B"], "raw") == "`CLM-A`, `CLM-B`"
    assert render.fmt([], "raw") == "aucun"


def test_placeholders_are_replaced():
    out = render.render("{{metrics:test.n|int}} / {{metrics:test.acc|pct}} / {{metrics:test.ids}}", FAKE)
    assert out == "300 / 95,3 % / `CLM-A`, `CLM-B`"


def test_missing_value_is_an_error_not_a_blank():
    with pytest.raises(render.RenderError):
        render.render("{{metrics:test.typo|int}}", FAKE)
    with pytest.raises(render.RenderError):
        render.render("{{metrics:test.n|pct2}}", FAKE)


def test_vehide_values_are_marked_pending_before_the_import():
    assert render.render("{{vision:test.map50|dec3}}", FAKE) == render.PENDING
    assert render.render("{{table:vehide_per_class}}", FAKE) == render.PENDING


def test_fraud_weights_are_read_from_the_code():
    codes = {s["code"] for s in render.fraud_signal_weights()}
    assert {"amount_mismatch", "zone_mismatch"} <= codes


@pytest.mark.skipif(not render.SOURCES["metrics"].is_file(), reason="run `make eval` first")
@pytest.mark.parametrize("tmpl", TEMPLATES, ids=lambda p: p.name)
def test_every_template_renders(tmpl):
    out = render.render(tmpl.read_text(encoding="utf-8"), render.load_sources())
    assert "{{" not in out
