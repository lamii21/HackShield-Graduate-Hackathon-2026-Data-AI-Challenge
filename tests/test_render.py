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


def test_hand_labelled_tables():
    row = {"decision": "covered", "route": "automatic", "required_citations": ["C-01", "C-05"]}
    field = {"agreement": 0.5, "kappa": -0.1}
    agree_block = {
        "n": 2,
        "fields": {
            "decision": field,
            "route": field,
            "required_citations": {"agreement": 1.0, "jaccard_mean": 1.0},
        },
    }
    data = {
        "agreement": {
            "overall": agree_block,
            "pipeline_vs": {"blind-bob": agree_block},
            "labels": {"blind-bob": {"X": row}},
            "pipeline": {"X": {**row, "rule": "R7-covered"}},
        }
    }
    summary = render.table(data, "hand_labelled_agreement")
    assert "| pipeline / blind-bob | 2 | 50,0 % | -0,10 |" in summary
    cases = render.table(data, "hand_labelled_cases")
    assert "| `X` | covered / automatic / C-01 C-05 | covered / automatic / C-01 C-05 |" in cases


def test_bootstrap_table_marks_the_final_split_pending():
    m = {"estimate": 0.95, "low": 0.93, "high": 0.97, "undefined_resamples": 0}
    data = {"bootstrap_test": {"metrics": {"outcome_accuracy": m}}}
    out = render.table(data, "bootstrap_ci")
    assert "| Correctement décidés | 95,0 % [93,0 % ; 97,0 %] | _(à compléter après le gel du code)_ |" in out


def test_readme_block_is_rendered_between_markers(tmp_path):
    tmpl = tmp_path / "b.md.tmpl"
    tmpl.write_text("> {{metrics:test.n|int}} dossiers\n", encoding="utf-8")
    data = {"metrics": {"test": {"n": 300}}}
    text = "intro\n<!-- b:start -->\nold\n<!-- b:end -->\nrest\n"
    out = render.render_blocks(text, data, {"b": tmpl})
    assert out == "intro\n<!-- b:start -->\n> 300 dossiers\n<!-- b:end -->\nrest\n"
    assert render.render_blocks(out, data, {"b": tmpl}) == out  # idempotent
    with pytest.raises(render.RenderError):
        render.render_blocks("no markers", data, {"b": tmpl})


def test_readme_has_the_results_block():
    text = render.README.read_text(encoding="utf-8")
    assert "<!-- results:start -->" in text and "<!-- results:end -->" in text


def test_text_formats_for_the_freeze_commit():
    assert render.fmt("7e84fc75ce1a45b4bbefb8463ea269081d5b4db6", "sha7") == "7e84fc7"
    assert (
        render.fmt("2026-12-09T21:46:02+00:00", "heure_ma")
        == "9 décembre 2026 à 22:46, heure marocaine (UTC+1)"
    )
    assert render.fmt(None, "heure_ma") == "inconnu"


def test_commit_time_of_an_unknown_commit_is_none():
    assert render.commit_time("0" * 40) is None
