"""Duplicate-photo signal: exact reuse of a photo from an earlier claim (C-04, history)."""

from datetime import timedelta

from vericlaim import config, fraud, history, intake, pipeline
from vericlaim.agents import image_agent

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700">'
    '<rect width="1200" height="700" fill="#eef2f5"/>{marker}<text x="50" y="80">{caption}</text></svg>'
)


def test_only_the_later_claim_reusing_a_photo_is_flagged(results):
    flagged = {cid for cid, r in results.items() if r["evidence_store"].find("image_duplicate")}
    assert flagged == {"CLM-SYN-003"}
    dup = results["CLM-SYN-003"]["evidence_store"].first("image_duplicate")
    assert dup.attributes["matched_claim_id"] == "CLM-SYN-001"
    signal = next(
        s for s in results["CLM-SYN-003"]["evidence_store"].fraud.details if s.code == "duplicate_image"
    )
    assert signal.material and dup.evidence_id in signal.evidence_ids


def test_duplicate_citation_is_valid_and_route_unchanged(results):
    d = results["CLM-SYN-003"]["decision"]
    assert (d.decision, d.route, d.fraud_risk) == ("undetermined", "fraud_review", "high")
    assert d.citation_report.rejected_attempts == 0


def test_high_label_of_003_no_longer_rests_on_one_signal(results):
    signals = results["CLM-SYN-003"]["evidence_store"].fraud.details
    without_severity = [s for s in signals if s.code != "severity_mismatch"]
    assert fraud.risk_level(fraud.score(without_severity)) == "high"


def test_demo_copy_is_not_in_the_history_and_is_not_flagged():
    assert "CLM-DEMO-001" in config.HISTORY_EXCLUDE
    assert all(e.claim_id != "CLM-DEMO-001" for e in history.image_history())
    store = pipeline.process(intake.load_sample_claim())["evidence_store"]
    assert not store.find("image_duplicate")


def test_only_strictly_earlier_claims_are_compared():
    entry = next(e for e in history.image_history() if e.claim_id == "CLM-SYN-001")
    assert history.earlier_reuse(entry.pixel_sha, "CLM-X", entry.incident_date) == []
    later = entry.incident_date + timedelta(days=1)
    assert [e.claim_id for e in history.earlier_reuse(entry.pixel_sha, "CLM-X", later)][0] == "CLM-SYN-001"


def test_fingerprint_ignores_svg_text_but_not_content(tmp_path):
    marker = '<rect x="400" y="300" width="200" height="100" fill="#dc4b4b"/>'
    paths = {}
    for name, m, caption in (("a", marker, "Photo 1"), ("b", marker, "Autre legende"), ("c", "", "Photo 1")):
        paths[name] = tmp_path / f"{name}.svg"
        paths[name].write_text(SVG.format(marker=m, caption=caption), encoding="utf-8")
    sha = {k: history.pixel_sha(image_agent.load_rgb(p)) for k, p in paths.items()}
    assert sha["a"] == sha["b"]  # renamed caption: same picture
    assert sha["a"] != sha["c"]  # different content


def test_perceptual_distance_helper():
    assert history.distance("ff", "ff") == 0
    assert history.distance("f0", "0f") == 8
