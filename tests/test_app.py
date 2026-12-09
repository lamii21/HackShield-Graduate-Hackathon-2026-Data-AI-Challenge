"""Demo smoke tests: every page renders without exception, offline, on every official case."""

from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def _app():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_claim_view_renders_the_default_claim():
    at = _app()
    assert any("CLM-SYN-001" in m.value for m in at.markdown)
    assert at.metric[0].label == "Décision" and at.metric[0].value == "covered"


@pytest.mark.parametrize("claim", ["CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_claim_view_renders_every_official_case(claim):
    at = _app()
    at.sidebar.selectbox[0].select(claim).run()
    assert not at.exception, at.exception
    assert any(claim in m.value for m in at.markdown)


def test_degraded_case_shows_an_error_state():
    at = _app()
    at.sidebar.selectbox[1].select("corrupt_estimate").run()
    assert not at.exception, at.exception
    assert any("CLM-SYN-001-corrupt-estimate" in m.value for m in at.markdown)
    assert any("extraction_failed" in w.value for w in at.warning)
    assert at.metric[0].value == "undetermined"


def _view_script(module: str, app_dir: str) -> None:
    """Runs inside AppTest: its source is copied, so everything is imported here."""
    import importlib
    import sys
    from pathlib import Path

    sys.path[:0] = [app_dir, str(Path(app_dir).parent / "src")]
    importlib.import_module(f"views.{module}").page()


def _render_view(module: str):
    at = AppTest.from_function(_view_script, args=(module, str(Path(APP).parent)), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_review_portal_lists_claims_waiting_for_a_human():
    at = _render_view("review_view")
    assert at.metric[0].label == "En attente" and int(at.metric[0].value) >= 2  # CLM-SYN-002 and 003
    assert any("CLM-SYN-003" in e.label for e in at.expander)
    assert not any("CLM-GEN-" in e.label for e in at.expander)  # test-split traces stay out of the demo


def test_eval_dashboard_reads_results():
    at = _render_view("eval_view")
    assert any("Évaluation" in m.value for m in at.markdown)
    assert at.dataframe  # headline table built from results/metrics.json


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "models" / "vehide-yolo.onnx").is_file()
    or not (Path(__file__).resolve().parents[1] / "models" / "vehide-samples" / "images").is_dir(),
    reason="real-photo cases need the ONNX model and the local VehiDE samples",
)
def test_real_photo_case_runs_with_onnx_and_official_cases_keep_the_default():
    from vericlaim import config

    before = config.IMAGE_BACKEND
    at = _app()
    real = [o for o in at.sidebar.selectbox[0].options if "photo réelle" in o]
    assert real, "real-photo cases are listed"
    at.sidebar.selectbox[0].select(real[0]).run()
    assert not at.exception, at.exception
    assert any("yolo-vehide-onnx" in str(getattr(e, "value", "")) for e in at.main), "onnx backend used"
    at.sidebar.selectbox[0].select("CLM-SYN-001").run()
    assert at.metric[0].value == "covered"
    assert config.IMAGE_BACKEND == before
