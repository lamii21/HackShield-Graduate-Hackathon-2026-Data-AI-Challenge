"""Hand-labelled cases: label validation, agreement, kappa, pre-registration, final draft."""

import json

import pytest

from vericlaim import intake, pipeline
from vericlaim.eval import handlabel as h


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    h.write_labels(path, rows)


def _row(cid, decision="covered", route="automatic", cites=("C-01", "C-05")):
    return {"claim_id": cid, "decision": decision, "route": route, "required_citations": list(cites)}


def test_cohen_kappa():
    assert h.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert h.cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == 0.0
    assert h.cohen_kappa([], []) is None


def test_read_labels_validates_values(tmp_path):
    path = tmp_path / "labels.csv"
    _write(path, [_row("A"), {"claim_id": "B"}])
    labels = h.read_labels(path)
    assert list(labels) == ["A"]  # empty rows are not labelled yet
    assert labels["A"]["required_citations"] == ["C-01", "C-05"]
    _write(path, [_row("A", decision="fraud")])
    with pytest.raises(ValueError):
        h.read_labels(path)


def test_hash_ignores_line_endings(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_bytes(b"claim_id,decision\nX,covered\n")
    b.write_bytes(b"claim_id,decision\r\nX,covered\r\n")
    assert h.sha256(a) == h.sha256(b)


def test_agree_reports_disagreements_and_drafts_final(tmp_path):
    hand = tmp_path / "hand"
    (hand / "labels").mkdir(parents=True)
    (hand / "authors.json").write_text(json.dumps({"A": "alice", "B": "alice", "C": "bob"}), encoding="utf-8")
    _write(
        hand / "labels" / "author-alice.csv", [_row("A"), _row("B", "undetermined", "fraud_review", ["C-04"])]
    )
    _write(hand / "labels" / "author-bob.csv", [_row("C")])
    (hand / "labels" / "author-alice.sha256").write_text(
        h.sha256(hand / "labels" / "author-alice.csv") + "  x\n"
    )
    _write(
        hand / "labels" / "blind-bob.csv", [_row("A"), _row("B", "undetermined", "human_review", ["C-04"])]
    )
    _write(hand / "labels" / "blind-alice.csv", [_row("C")])

    report = h.cmd_agree(hand, tmp_path)
    assert report["preregistration"] == {"alice": True}
    assert report["pairs"]["alice->bob"]["fields"]["route"]["agreement"] == 0.5
    assert report["overall"]["n"] == 3
    assert [d["claim_id"] for d in report["overall"]["disagreements"]] == ["B"]
    final = h.read_labels(hand / "labels" / "final.csv")
    assert set(final) == {"A", "C"}  # B is left empty for adjudication


def test_citation_jaccard():
    assert h.citation_jaccard([], []) == 1.0
    assert h.citation_jaccard(["C-01", "C-05"], ["C-01"]) == 0.5
    assert h.citation_jaccard(["C-03"], ["C-04"]) == 0.0


def test_agree_compares_the_pipeline_with_each_labeller_without_drafting_final(tmp_path):
    hand = tmp_path / "hand"
    (hand / "labels").mkdir(parents=True)
    (hand / "authors.json").write_text(json.dumps({"A": "alice", "B": "alice"}), encoding="utf-8")
    _write(
        hand / "labels" / "author-alice.csv", [_row("A"), _row("B", "undetermined", "human_review", ["C-03"])]
    )
    _write(hand / "labels" / "blind-bob.csv", [_row("A"), _row("B", "covered", "automatic", ["C-01"])])
    pipe = {
        "A": {**_row("A"), "rule": "R7-covered"},
        "B": {**_row("B", "undetermined", "human_review", ["C-03"]), "rule": "R4-missing-evidence"},
    }

    report = h.cmd_agree(hand, tmp_path, pipe=pipe, draft_final=False)
    assert report["pipeline_vs"]["author-alice"]["fields"]["decision"]["agreement"] == 1.0
    assert report["pipeline_vs"]["blind-bob"]["fields"]["route"]["agreement"] == 0.5
    assert report["pipeline_vs"]["blind-bob"]["required_citations_included"] == 0.5
    assert report["overall"]["fields"]["required_citations"]["jaccard_mean"] == 0.5
    assert report["automatic_disputed_by_every_labeller"] == []
    assert report["labels"]["blind-bob"]["B"]["route"] == "automatic"
    assert report["final_labels_present"] is False
    assert not (hand / "labels" / "final.csv").exists()
    assert (tmp_path / "hand-labelled-agreement.json").is_file()


def test_sheet_lists_only_the_other_authors_cases(tmp_path):
    hand = tmp_path / "hand"
    hand.mkdir()
    (hand / "authors.json").write_text(json.dumps({"A": "alice", "C": "bob"}), encoding="utf-8")
    path = h.cmd_sheet("bob", hand)
    assert path.read_text(encoding="utf-8").splitlines()[1:] == ["A,,,,,"]


def test_hand_labelled_cases_run_through_the_pipeline():
    raws = intake.load_synthetic_claims(h.HAND_DIR / "claims.json", h.HAND_DIR / "policies.json")
    assert len(raws) >= 8
    assert set(raws) == set(h.authors())
    for raw in raws.values():
        d = pipeline.process(raw)["decision"]
        assert d.citation_report is not None and d.citation_report.rejected_attempts == 0
