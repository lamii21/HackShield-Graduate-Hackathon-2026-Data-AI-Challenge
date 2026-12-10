"""Online claim form: form checks, safe file handling, end-to-end runs and the customer-facing status."""

import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from views.submission import (  # noqa: E402
    ClaimForm,
    Upload,
    build_claim,
    check,
    customer_status,
    load_policies,
)

from vericlaim import config, pipeline  # noqa: E402

SAMPLE = config.SAMPLE_DIR
TODAY = dt.date(2026, 11, 18)
POLICIES = load_policies()


def _form(**kw) -> ClaimForm:
    base = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": dt.date(2026, 11, 17),
        "incident_type": "collision",
        "description": "Lateral impact while parking.",
        "amount_eur": 1850.0,
        "estimate": Upload("devis.txt", (SAMPLE / "repair-estimate.txt").read_bytes()),
        "photos": [Upload("IMG_001.svg", (SAMPLE / "damage-left-side.svg").read_bytes())],
        "photo_view": "side",
        "certified": True,
    }
    return ClaimForm(**{**base, **kw})


def _run(form: ClaimForm, tmp_path: Path, claim_id: str = "CLM-WEB-TEST-1") -> dict:
    assert check(form, POLICIES, TODAY) == []
    return pipeline.process(build_claim(form, POLICIES, tmp_path / claim_id, TODAY, claim_id))


def test_a_complete_form_has_no_problem():
    assert check(_form(), POLICIES, TODAY) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"policy_id": "POL-UNKNOWN"}, "contrat"),
        ({"incident_date": TODAY + dt.timedelta(days=1)}, "futur"),
        ({"description": "choc"}, "Décrivez"),
        ({"amount_eur": 0.0}, "montant"),
        ({"certified": False}, "certifie"),
        ({"estimate": Upload("devis.exe", b"x")}, "devis"),
        ({"photos": [Upload("photo.gif", b"x")]}, "photo.gif"),
        ({"photos": [Upload(f"p{i}.png", b"x") for i in range(7)]}, "6 photos"),
        ({"photos": [Upload("big.png", b"x" * (10 * 1024 * 1024 + 1))]}, "trop lourd"),
    ],
)
def test_form_checks_stop_an_incomplete_or_unsafe_declaration(change, expected):
    problems = check(_form(**change), POLICIES, TODAY)
    assert any(expected in p for p in problems), problems


def test_uploads_are_saved_under_server_chosen_names_only(tmp_path):
    form = _form(
        estimate=Upload("../../../evil.txt", b"estimate"),
        photos=[Upload("..\\..\\x.png", b"img"), Upload("a/b/c.jpg", b"img")],
    )
    raw = build_claim(form, POLICIES, tmp_path / "claim", TODAY, "CLM-WEB-X")
    assert sorted(p.name for p in (tmp_path / "claim").iterdir()) == [
        "devis.txt",
        "photo-1.png",
        "photo-2.jpg",
    ]
    assert not list(tmp_path.glob("*.txt")) and not (tmp_path.parent / "evil.txt").exists()
    assert raw["_policy"] == POLICIES["POL-SYN-AUTO-001"] and raw["reported_by"] == "policyholder"


def test_an_online_declaration_of_official_case_001_gets_the_same_decision(tmp_path):
    """Same facts and files as CLM-SYN-001, typed in the form: covered, automatic, 1850 - 300 EUR."""
    d = _run(_form(), tmp_path)["decision"]
    assert (d.decision, d.route, d.eligible_amount_eur) == ("covered", "automatic", 1550)
    title, _, tone = customer_status(d)
    assert tone == "ok" and "pris en charge" in title


def test_a_mechanical_failure_declared_online_is_not_covered(tmp_path):
    d = _run(
        _form(incident_type="mechanical_failure", description="Engine failure on the highway."), tmp_path
    )["decision"]
    assert (d.decision, d.route) == ("not_covered", "automatic")
    assert customer_status(d)[2] == "no"


def test_a_declaration_without_documents_goes_to_a_human(tmp_path):
    d = _run(_form(estimate=None, photos=[]), tmp_path)["decision"]
    assert d.route != "automatic"
    assert customer_status(d)[2] == "pending"


def test_the_customer_never_reads_fraud_review(tmp_path):
    human = customer_status(_run(_form(estimate=None, photos=[]), tmp_path, "CLM-WEB-H")["decision"])
    fraud = _run(
        _form(
            estimate=Upload("devis.txt", (SAMPLE / "repair-estimate.txt").read_bytes()),
            amount_eur=9000.0,
            incident_date=dt.date(2026, 11, 17),
            description="Front collision on the motorway, heavy damage.",
            photo_view="front",
        ),
        tmp_path,
        "CLM-WEB-F",
    )["decision"]
    assert fraud.route == "fraud_review"  # declared 9000 EUR against a 1850 EUR estimate
    assert customer_status(fraud) == human
    for text in customer_status(fraud)[:2]:
        assert "fraud" not in text.lower()


AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


def _submit_script(app_dir: str) -> None:
    """Runs inside AppTest: its source is copied, so everything is imported here."""
    import sys
    from pathlib import Path

    sys.path[:0] = [app_dir, str(Path(app_dir).parent / "src")]
    from views import submit_view

    submit_view.page()


def _page():
    at = AppTest.from_function(_submit_script, args=(str(ROOT / "app"),), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_the_form_page_refuses_an_empty_declaration():
    at = _page()
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert at.error and "certifie" in at.error[0].value


def test_the_form_page_acknowledges_a_declaration():
    at = _page()
    # Form widgets are sent together with the submit button, as in a browser: no run() in between.
    at.text_area[0].input("En reculant sur un parking, j'ai heurté un poteau.")
    at.number_input[0].set_value(1200.0)
    at.checkbox[0].check()
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert not at.error
    assert any("Accusé de réception" in m.value and "CLM-WEB-" in m.value for m in at.markdown)
    assert any("en cours d'examen" in m.value for m in at.markdown)  # no estimate, no photo
    assert len(at.session_state["submitted"]) == 1


def _claim_view_script(app_dir: str) -> None:
    import sys
    from pathlib import Path

    sys.path[:0] = [app_dir, str(Path(app_dir).parent / "src")]
    from views import claim_view

    claim_view.page()


def test_an_online_claim_is_listed_and_analysed_in_the_insurer_claim_view(tmp_path):
    raw = build_claim(_form(), POLICIES, tmp_path / "CLM-WEB-VIEW-1", TODAY, "CLM-WEB-VIEW-1")
    at = AppTest.from_function(_claim_view_script, args=(str(ROOT / "app"),), default_timeout=120)
    at.session_state["submitted"] = {"CLM-WEB-VIEW-1": {"raw": raw, "result": pipeline.process(raw)}}
    at.run()
    label = "CLM-WEB-VIEW-1 (déclaré en ligne)"
    assert label in at.sidebar.selectbox[0].options
    at.sidebar.selectbox[0].select(label).run()
    assert not at.exception, at.exception
    assert any("CLM-WEB-VIEW-1" in m.value for m in at.markdown)
    assert at.metric[0].value == "covered" and at.metric[2].value == "1550 EUR"
