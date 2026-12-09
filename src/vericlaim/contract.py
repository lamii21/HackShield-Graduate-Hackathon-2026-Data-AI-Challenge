"""Contract reasoner: section-aware clause parsing + hybrid retrieval (BM25 + dense, offline fallback).

Clauses are chunked by section (one chunk = one clause) because the meaning of an
insurance contract lives at clause level. Retrieval runs *before* the arbiter:
``retrieve`` executes one tagged query per decision topic (plus a free query built
from the declared incident) and returns ``RetrievedClause`` objects. The arbiter
receives these clause texts, never the retriever or the contract file.

Scoring. BM25 always runs. When a dense embedder is available
(``VERICLAIM_RETRIEVAL=hybrid`` or ``auto`` with fastembed installed), each clause gets
``alpha * dense + (1 - alpha) * bm25``, both scores max-normalised over the clauses of
the contract. Without the embedder, or if it fails to load (offline, no cached model),
the retriever stays BM25-only: tests and the demo never need a download.

``python -m vericlaim.contract`` measures hit@1 and MRR of every available mode on a
small set of paraphrased probe queries and writes ``results/retrieval.json``.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np
from rank_bm25 import BM25Okapi

from . import config
from .schemas import Clause, EvidenceStore, RetrievedClause

log = logging.getLogger(__name__)

# One query per decision topic: clause ids are found by search, never hardcoded.
QUERIES: dict[str, str] = {
    "collision": "collision damage covered policy effective dates consistent",
    "exclusion": "mechanical failure excluded",
    "evidence": "missing evidence description damage human review",
    "fraud": "material contradictions fraud review",
    "deductible": "deductible subtracted eligible repair amount",
}
FREE_QUERY_HITS = 2

# Paraphrased probes for the retrieval benchmark: none of them reuses the wording of QUERIES.
# Written by hand from the contract; they measure retrieval only and never feed a decision.
PROBES: list[tuple[str, str]] = [
    ("my car hit another vehicle in a parking lot", "C-01"),
    ("accident between two cars during the contract period", "C-01"),
    ("is a crash covered if it happened before the policy started", "C-01"),
    ("the engine broke down on the highway without any accident", "C-02"),
    ("gearbox breakdown, no impact with anything", "C-02"),
    ("battery died and the car would not start", "C-02"),
    ("the customer did not send any photo or repair quote", "C-03"),
    ("what documents must the claimant provide", "C-03"),
    ("claim filed with no description of what happened", "C-03"),
    ("the repair quote is dated before the accident", "C-04"),
    ("the declared amount is five times the garage invoice", "C-04"),
    ("same photo was already used in a previous claim", "C-04"),
    ("how much will the insurer actually pay after excess", "C-05"),
    ("excess amount removed from the payout", "C-05"),
    ("customer pays the first 300 euros of the repair", "C-05"),
]

CLAUSE_HEADER = re.compile(r"^##\s+Clause\s+(?P<id>C-\d+)\s+-\s+(?P<title>.+)$", re.MULTILINE)
_TOKEN = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def parse_clauses(path: Path = config.CONTRACT_PATH) -> list[Clause]:
    """Split the Markdown contract into clauses using its section headers.

    Args:
        path: Markdown contract with ``## Clause C-xx - Title`` headers.

    Returns:
        One ``Clause`` per section, in document order.
    """
    text = path.read_text(encoding="utf-8")
    matches = list(CLAUSE_HEADER.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end() : end].strip()
        clauses.append(Clause(clause_id=m.group("id"), title=m.group("title").strip(), text=body))
    return clauses


class Embedder(Protocol):
    """Dense text encoder. Vectors are compared with the cosine similarity."""

    name: str

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        """Encode search queries, one row per text."""
        ...

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """Encode passages (clauses), one row per text."""
        ...


class FastEmbedder:
    """``fastembed`` ONNX encoder (bge-small by default), CPU only, no torch."""

    def __init__(self, model_name: str = config.DENSE_MODEL):
        from fastembed import TextEmbedding  # optional dependency

        self.name = f"fastembed:{model_name}"
        self._model = TextEmbedding(model_name=model_name)

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        """Encode search queries with the model's query prefix."""
        return np.array(list(self._model.query_embed(list(texts))))

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """Encode clauses with the model's passage prefix."""
        return np.array(list(self._model.passage_embed(list(texts))))


def load_embedder(mode: str = config.RETRIEVAL_MODE) -> Embedder | None:
    """Dense encoder for ``mode``, or None to stay BM25-only.

    Args:
        mode: ``bm25``, ``hybrid`` or ``auto`` (see config.RETRIEVAL_MODE).

    Returns:
        The encoder, or None when the mode is ``bm25``, fastembed is missing, or the
        model cannot be loaded (for example offline without a cached model).
    """
    if mode == "bm25":
        return None
    try:
        return FastEmbedder()
    except ImportError:
        if mode == "hybrid":
            log.warning("VERICLAIM_RETRIEVAL=hybrid but fastembed is not installed: BM25 only.")
        return None
    except Exception as exc:  # offline, corrupt cache, ...: retrieval must still work
        log.warning("Dense model unavailable (%s: %s): BM25 only.", type(exc).__name__, exc)
        return None


def _max_norm(x: np.ndarray) -> np.ndarray:
    top = float(np.max(x)) if x.size else 0.0
    return x / top if top > 0 else np.zeros_like(x)


class ClauseRetriever:
    """Hybrid retrieval over clauses (title + body): BM25, plus dense cosine when available."""

    def __init__(
        self, clauses: list[Clause], embedder: Embedder | None = None, alpha: float = config.HYBRID_ALPHA
    ):
        self.clauses = clauses
        self.embedder = embedder
        self.alpha = alpha
        docs = [f"{c.title} {c.text}" for c in clauses]
        self._bm25 = BM25Okapi([_tokens(d) for d in docs])
        self._passages: np.ndarray | None = None
        if embedder is not None:
            vecs = embedder.embed_passages(docs)
            self._passages = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)

    @property
    def mode(self) -> str:
        """``bm25``, ``dense:<encoder>`` (alpha = 1) or ``hybrid:<encoder>``, stored in every trace."""
        if self.embedder is None:
            return "bm25"
        return f"{'dense' if self.alpha >= 1 else 'hybrid'}:{self.embedder.name}"

    def scores(self, query: str) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
        """Raw BM25, raw dense (or None) and fused scores of every clause for ``query``."""
        bm25 = np.asarray(self._bm25.get_scores(_tokens(query)), dtype=float)
        if self._passages is None:
            return bm25, None, bm25
        q = self.embedder.embed_queries([query])[0]
        dense = self._passages @ (q / np.linalg.norm(q))
        fused = self.alpha * _max_norm(np.clip(dense, 0, None)) + (1 - self.alpha) * _max_norm(bm25)
        return bm25, dense, fused

    def search_scored(self, query: str, k: int = 3) -> list[tuple[Clause, float, float, float | None]]:
        """Top-k clauses as ``(clause, fused, bm25, dense)``; clauses with a zero score are dropped."""
        bm25, dense, fused = self.scores(query)
        order = np.argsort(-fused, kind="stable")[:k]
        return [
            (self.clauses[i], float(fused[i]), float(bm25[i]), None if dense is None else float(dense[i]))
            for i in order
            if fused[i] > 0
        ]

    def search(self, query: str, k: int = 3) -> list[tuple[Clause, float]]:
        """Top-k clauses with their fused score."""
        return [(c, s) for c, s, _, _ in self.search_scored(query, k)]

    def best(self, query: str) -> Clause | None:
        """Best clause for ``query``, or None if nothing matches."""
        hits = self.search(query, k=1)
        return hits[0][0] if hits else None

    def ids(self) -> set[str]:
        """Ids of every clause of the contract (level 2 of the citation validator)."""
        return {c.clause_id for c in self.clauses}


@lru_cache(maxsize=1)
def default_retriever() -> ClauseRetriever:
    """Retriever over the synthetic contract, built once per process with the configured mode."""
    return ClauseRetriever(parse_clauses(), embedder=load_embedder())


def _hits(retriever: ClauseRetriever, tag: str, query: str, k: int) -> list[RetrievedClause]:
    return [
        RetrievedClause(
            clause=clause,
            query_tag=tag,
            query=query,
            score=round(fused, 4),
            score_bm25=round(bm25, 4),
            score_dense=None if dense is None else round(dense, 4),
            rank=rank,
        )
        for rank, (clause, fused, bm25, dense) in enumerate(retriever.search_scored(query, k=k), start=1)
    ]


def retrieve(
    store: EvidenceStore, retriever: ClauseRetriever | None = None, k: int = 1
) -> list[RetrievedClause]:
    """Retrieve the clauses the arbiter may cite for this claim.

    Args:
        store: The validated EvidenceStore (used only to build the free query).
        retriever: Clause retriever; the default contract when None.
        k: Hits kept per tagged query.

    Returns:
        Tagged hits (collision, exclusion, evidence, fraud, deductible) and the
        ``free`` hits for the declared incident type and description.
    """
    retriever = retriever or default_retriever()
    hits = [h for tag, query in QUERIES.items() for h in _hits(retriever, tag, query, k)]
    itype, desc = store.first("incident_type"), store.first("incident_description")
    free = " ".join(
        [
            str(itype.attributes.get("incident_type", "")).replace("_", " ") if itype else "",
            str(desc.attributes.get("description", "")) if desc else "",
        ]
    ).strip()
    if free:
        hits += _hits(retriever, "free", free, FREE_QUERY_HITS)
    return hits


def benchmark(retriever: ClauseRetriever, probes: list[tuple[str, str]] = PROBES) -> dict[str, float]:
    """Hit@1 and mean reciprocal rank of ``retriever`` on the probe queries.

    Args:
        retriever: Retriever to measure.
        probes: ``(query, expected clause id)`` pairs.

    Returns:
        ``{"mode", "n", "hit_at_1", "mrr", "misses"}``.
    """
    rr, misses = [], []
    for query, expected in probes:
        ranked = [c.clause_id for c, _ in retriever.search(query, k=len(retriever.clauses))]
        rank = ranked.index(expected) + 1 if expected in ranked else None
        rr.append(1 / rank if rank else 0.0)
        if rank != 1:
            misses.append({"query": query, "expected": expected, "got": ranked[0] if ranked else None})
    return {
        "mode": retriever.mode,
        "n": len(probes),
        "hit_at_1": round(sum(r == 1.0 for r in rr) / len(rr), 3),
        "mrr": round(sum(rr) / len(rr), 3),
        "misses": misses,
    }


def main() -> None:
    """Benchmark BM25 and, when available, hybrid retrieval -> results/retrieval.json."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    clauses = parse_clauses()
    runs = [benchmark(ClauseRetriever(clauses))]
    embedder = load_embedder("auto")
    if embedder is not None:
        runs.append(benchmark(ClauseRetriever(clauses, embedder=embedder, alpha=1.0)))
        runs.append(benchmark(ClauseRetriever(clauses, embedder=embedder)))
    else:
        log.info("fastembed not available: only BM25 is measured (pip install fastembed for hybrid).")
    out = config.RESULTS_DIR / "retrieval.json"
    out.write_text(json.dumps({"probes": len(PROBES), "runs": runs}, indent=2), encoding="utf-8")
    for r in runs:
        log.info("%-40s hit@1=%.3f  MRR=%.3f", r["mode"], r["hit_at_1"], r["mrr"])
    log.info("Wrote %s", out)


if __name__ == "__main__":
    main()
