"""Blind arbiter, citation validator and EvidenceStore schema."""

import builtins
import json
from pathlib import Path

import jsonschema

from vericlaim import arbiter, config
from vericlaim.contract import default_retriever
from vericlaim.schemas import Decision, Statement


def test_evidence_store_matches_official_schema(results):
    schema = json.loads(config.SCHEMA_PATH.read_text(encoding="utf-8"))
    for r in results.values():
        jsonschema.validate(json.loads(r["evidence_store"].model_dump_json()), schema)


def test_every_cited_id_exists(results):
    clause_ids = default_retriever().ids()
    for r in results.values():
        store = r["evidence_store"]
        for c in r["decision"].citations:
            assert c in store.ids() or c in clause_ids, c


def test_blind_arbiter_decides_without_raw_files(results, monkeypatch):
    """Make every file under data/ unreadable, then run the arbiter on saved stores."""
    retriever = default_retriever()  # contract clauses loaded before blocking files
    data_dir = str(config.DATA_DIR.resolve())
    real_open = builtins.open

    def guarded_open(file, *args, **kwargs):
        if str(Path(str(file)).resolve()).startswith(data_dir):
            raise PermissionError(f"raw file access forbidden: {file}")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded_open)
    monkeypatch.setattr(
        Path, "read_text", lambda *a, **k: (_ for _ in ()).throw(PermissionError("raw file access forbidden"))
    )
    for cid, r in results.items():
        decision, _, _ = arbiter.arbitrate(r["evidence_store"], retriever)
        assert decision.route == r["decision"].route or r["decision"].errors, cid


def test_invented_citation_is_rejected(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()

    def bad_generator(s, r):
        return Decision(
            claim_id=s.claim_id,
            decision="covered",
            route="automatic",
            fraud_score=0.0,
            fraud_risk="low",
            confidence=0.9,
            needs_human_review=False,
            explanation="x",
            statements=[Statement(text="Couvert.", citations=["ev-invented-id", "C-99"])],
        )

    decision, rejected, attempts = arbiter.arbitrate(store, retriever, generator=bad_generator)
    assert decision.route == "human_review"
    assert attempts == 2
    assert {e.state.value for e in rejected} == {"citation_invalid"}
    assert any("L1" in e.message for e in rejected) and any("L2" in e.message for e in rejected)


def test_unsupported_citation_is_rejected(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    d = Decision(
        claim_id=store.claim_id,
        decision="covered",
        route="automatic",
        fraud_score=0,
        fraud_risk="low",
        confidence=0.9,
        needs_human_review=False,
        explanation="x",
        statements=[Statement(text="Le montant est de 99999 EUR.", citations=["ev-doc1-amount"])],
    )
    errors = arbiter.validate_citations(d, store, default_retriever().ids())
    assert errors and "L3" in errors[0].message


def test_clauses_are_found_by_retrieval():
    r = default_retriever()
    assert r.best(arbiter.Q_EXCLUSION).clause_id == "C-02"
    assert r.best(arbiter.Q_EVIDENCE).clause_id == "C-03"
    assert r.best(arbiter.Q_FRAUD).clause_id == "C-04"
    assert r.best(arbiter.Q_DEDUCTIBLE).clause_id == "C-05"
    assert r.best(arbiter.Q_COLLISION).clause_id == "C-01"
