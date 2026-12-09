"""Zone consistency (D-15): declared photo views, zone words, and the ``zone_mismatch`` signal."""

import copy
import json
import logging

import pytest

from vericlaim import intake, pipeline, zones
from vericlaim.eval import generator


@pytest.fixture(scope="module")
def official():
    return intake.load_synthetic_claims()


def _with_view(raw: dict, view: str | None, **changes) -> dict:
    """Official claim with its first (photo) attachment declared with ``view``."""
    rec = copy.deepcopy(raw)
    first, *rest = rec["attachments"]
    rec["attachments"] = [{"type": "image", "path": first, "view": view}, *rest]
    for key, value in changes.items():
        if key == "description":
            rec["incident"]["description"] = value
        else:
            rec[key] = value
    return rec


def _zone_signal(result):
    return next((s for s in result["evidence_store"].fraud.details if s.code == "zone_mismatch"), None)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pare-chocs arriere et hayon", {"rear"}),
        ("Un vehicule m'a percute par l'arriere a un feu rouge, pare-chocs arriere endommage", {"rear"}),
        ("aile avant gauche et portiere avant gauche", {"front", "side"}),
        ("Lateral impact while parking.", {"side"}),
        ("pare-chocs", set()),  # a bumper alone does not tell front from rear
        ("Engine failure without a collision.", {"engine"}),
    ],
)
def test_zones_in(text, expected):
    assert zones.zones_in(text) == expected


def test_view_synonyms():
    assert zones.normalise_view("Arrière") == "rear"
    assert zones.normalise_view("left") == "side"
    assert zones.normalise_view("roof") is None and zones.normalise_view(3) is None


def test_intake_reads_the_optional_view(official, caplog):
    claim = intake.normalise(_with_view(official["CLM-SYN-001"], "arrière"))
    assert claim.attachments[0].view == "rear"
    assert claim.attachments[1].view is None  # plain path: no view
    with caplog.at_level(logging.WARNING):
        claim = intake.normalise(_with_view(official["CLM-SYN-001"], "roof"))
    assert claim.attachments[0].view is None and "unknown photo view" in caplog.text


def test_description_bumper_is_not_read_as_front(official):
    raw = _with_view(official["CLM-SYN-001"], None, description="Choc par l'arriere, pare-chocs arriere.")
    store = pipeline.process(raw)["evidence_store"]
    assert store.first("incident_description").attributes["declared_zones"] == ["rear"]


def test_official_cases_never_fire(official):
    for raw in official.values():
        assert _zone_signal(pipeline.process(raw)) is None


def test_matching_view_gives_no_signal(official):
    result = pipeline.process(_with_view(official["CLM-SYN-001"], "side"))
    assert _zone_signal(result) is None and result["decision"].route == "automatic"


def test_wrong_view_alone_gives_human_review_not_fraud_review(official):
    result = pipeline.process(_with_view(official["CLM-SYN-001"], "rear"))
    signal = _zone_signal(result)
    assert signal is not None and not signal.material
    assert "vue rear" in signal.reason
    assert result["evidence_store"].fraud.score == 0.3 and result["decision"].fraud_risk == "medium"
    assert result["decision"].route == "human_review"


def test_wrong_view_with_a_material_contradiction_gives_fraud_review(official):
    raw = _with_view(official["CLM-SYN-001"], "rear", estimated_amount_eur=9800)
    result = pipeline.process(raw)
    assert _zone_signal(result) is not None
    assert result["decision"].route == "fraud_review"


def test_estimate_zone_contradicting_the_declaration(official):
    raw = _with_view(official["CLM-SYN-001"], None, description="Choc a l'arriere sur un parking.")
    signal = _zone_signal(pipeline.process(raw))
    assert signal is not None and "devis" in signal.reason
    assert any(e.endswith("-zone") for e in signal.evidence_ids)


def test_mechanical_failure_is_out_of_scope(official):
    assert _zone_signal(pipeline.process(_with_view(official["CLM-SYN-004"], "rear"))) is None


def test_generator_declares_photo_views(tmp_path):
    generator.generate_split("dev", tmp_path / "dev", n=4)
    claims = json.loads((tmp_path / "dev" / "claims.json").read_text(encoding="utf-8"))
    photos = [a for c in claims for a in c["attachments"] if isinstance(a, dict)]
    assert photos and all(a["view"] in zones.VIEWS and a["type"] == "image" for a in photos)
