"""Hybrid contract retrieval: fusion, offline fallback and traceability. No model download."""

import builtins

import numpy as np

from vericlaim import contract, intake, pipeline
from vericlaim.contract import ClauseRetriever, load_embedder, parse_clauses


class KeywordEmbedder:
    """Deterministic stand-in for a dense encoder: one dimension per concept keyword."""

    name = "fake:keywords"
    VOCAB = ["crash", "engine", "photo", "contradiction", "excess"]
    SYNONYMS = {
        "crash": ["collision", "crash", "hit"],
        "engine": ["mechanical", "engine", "gearbox"],
        "photo": ["evidence", "photo", "quote"],
        "contradiction": ["contradictions", "fraud", "dated before"],
        "excess": ["deductible", "excess"],
    }

    def _vec(self, text: str) -> np.ndarray:
        t = text.lower()
        v = np.array([sum(w in t for w in self.SYNONYMS[k]) for k in self.VOCAB], dtype=float)
        return v + 1e-3  # never a zero vector

    def embed_queries(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_passages(self, texts):
        return np.stack([self._vec(t) for t in texts])


def test_contract_is_chunked_by_clause():
    ids = [c.clause_id for c in parse_clauses()]
    assert ids == ["C-01", "C-02", "C-03", "C-04", "C-05"]


def test_bm25_is_the_offline_default():
    assert load_embedder("bm25") is None
    r = ClauseRetriever(parse_clauses())
    assert r.mode == "bm25"
    clause, fused, bm25, dense = r.search_scored(contract.QUERIES["deductible"], k=1)[0]
    assert clause.clause_id == "C-05" and dense is None and fused == bm25


def test_hybrid_fuses_dense_and_bm25_scores():
    r = ClauseRetriever(parse_clauses(), embedder=KeywordEmbedder(), alpha=0.5)
    assert r.mode == "hybrid:fake:keywords"
    hits = r.search_scored("mechanical breakdown of the gearbox", k=5)
    assert hits[0][0].clause_id == "C-02"
    assert all(d is not None for _, _, _, d in hits)
    assert all(0 <= f <= 1 for _, f, _, _ in hits)  # both parts are max-normalised


def test_dense_rescues_a_paraphrase_that_bm25_misses():
    clauses = parse_clauses()
    query = "gearbox breakdown, no impact with anything"
    assert ClauseRetriever(clauses).best(query).clause_id != "C-02"
    assert ClauseRetriever(clauses, embedder=KeywordEmbedder(), alpha=1.0).best(query).clause_id == "C-02"


def test_missing_fastembed_falls_back_to_bm25(monkeypatch):
    real_import = builtins.__import__

    def no_fastembed(name, *args, **kwargs):
        if name.startswith("fastembed"):
            raise ImportError("fastembed not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_fastembed)
    assert load_embedder("hybrid") is None
    assert load_embedder("auto") is None


def test_failing_dense_model_falls_back_to_bm25(monkeypatch):
    def broken(*a, **k):
        raise OSError("offline: model not in cache")

    monkeypatch.setattr(contract, "FastEmbedder", broken)
    assert load_embedder("hybrid") is None


def test_retrieved_clauses_carry_both_scores_and_mode_is_traced(results):
    store = results["CLM-SYN-001"]["evidence_store"]
    r = ClauseRetriever(parse_clauses(), embedder=KeywordEmbedder())
    hits = contract.retrieve(store, r)
    assert {h.query_tag for h in hits} >= {"collision", "exclusion", "evidence", "fraud", "deductible"}
    assert all(h.score_bm25 is not None and h.score_dense is not None for h in hits)
    out = pipeline.process(intake.load_synthetic_claims()["CLM-SYN-001"], retriever=r)
    assert out["trace"].config["retrieval"] == "hybrid:fake:keywords"
    assert out["decision"].rule == "R7-covered"


def test_benchmark_reports_hit_rate_and_mrr():
    res = contract.benchmark(ClauseRetriever(parse_clauses()), probes=[("deductible excess", "C-05")])
    assert res["n"] == 1 and res["hit_at_1"] == 1.0 and res["mrr"] == 1.0 and res["misses"] == []
