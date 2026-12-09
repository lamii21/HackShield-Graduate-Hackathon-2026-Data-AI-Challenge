"""Blind arbiter, citation validator and EvidenceStore schema."""

import builtins
import json
from pathlib import Path

import jsonschema
import pytest

from vericlaim import arbiter, config, contract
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
    """Retrieve clauses, make every file under data/ unreadable by every route the agents use
    (open, Path.open/read_text/read_bytes, pymupdf.open, PIL.Image.open), then run the arbiter."""
    import pymupdf
    from PIL import Image

    retriever = default_retriever()
    clauses = {cid: contract.retrieve(r["evidence_store"], retriever) for cid, r in results.items()}
    data_dir = str(config.DATA_DIR.resolve())

    def forbid(real):
        def guarded(file=None, *args, **kwargs):
            target = file if file is not None else kwargs.get("filename", "")
            if isinstance(target, (str, Path)) and str(Path(str(target)).resolve()).startswith(data_dir):
                raise PermissionError(f"raw file access forbidden: {target}")
            return real(file, *args, **kwargs)

        return guarded

    def forbid_path(real):
        def guarded(self, *args, **kwargs):
            if str(self.resolve()).startswith(data_dir):
                raise PermissionError(f"raw file access forbidden: {self}")
            return real(self, *args, **kwargs)

        return guarded

    monkeypatch.setattr(builtins, "open", forbid(builtins.open))
    monkeypatch.setattr(pymupdf, "open", forbid(pymupdf.open))
    monkeypatch.setattr(Image, "open", forbid(Image.open))
    for name in ("open", "read_text", "read_bytes"):
        monkeypatch.setattr(Path, name, forbid_path(getattr(Path, name)))

    sample = config.SYNTHETIC_DIR / "claims.json"  # the guard itself must bite
    for read in (lambda: open(sample), sample.read_text, sample.read_bytes, lambda: pymupdf.open(sample)):
        with pytest.raises(PermissionError):
            read()

    for cid, r in results.items():
        decision, _, _ = arbiter.arbitrate(r["evidence_store"], clauses[cid], retriever.ids())
        assert decision.route == r["decision"].route or r["decision"].errors, cid
        assert decision.rule == r["decision"].rule, cid


def test_invented_citation_is_rejected(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    retriever = default_retriever()

    def bad_generator(s, clauses):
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

    decision, rejected, attempts = arbiter.arbitrate(
        store, contract.retrieve(store, retriever), retriever.ids(), generator=bad_generator
    )
    assert decision.route == "human_review"
    assert attempts == 2
    assert {e.state.value for e in rejected} == {"citation_invalid"}
    assert any("L1" in e.message for e in rejected) and any("L2" in e.message for e in rejected)
    assert decision.citation_report.rejected_attempts == 2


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
        statements=[
            Statement(text="Le montant est de 99999 EUR.", citations=["ev-pdf-repair-estimate-amount"])
        ],
    )
    errors = arbiter.validate_citations(d, store, default_retriever().ids())
    assert errors and "L3" in errors[0].message


def test_clauses_are_found_by_retrieval():
    r = default_retriever()
    expected = {
        "exclusion": "C-02",
        "evidence": "C-03",
        "fraud": "C-04",
        "deductible": "C-05",
        "collision": "C-01",
    }
    for tag, clause_id in expected.items():
        assert r.best(contract.QUERIES[tag]).clause_id == clause_id, tag
