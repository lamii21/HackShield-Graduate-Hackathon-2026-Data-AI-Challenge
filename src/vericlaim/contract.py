"""Contract reasoner: section-aware clause parsing + lexical retrieval (BM25).

Clauses are chunked by section (one chunk = one clause) because the meaning of an
insurance contract lives at clause level. Retrieval runs *before* the arbiter:
``retrieve`` executes one tagged query per decision topic (plus a free query built
from the declared incident) and returns ``RetrievedClause`` objects. The arbiter
receives these clause texts, never the retriever or the contract file. Dense
retrieval and a reranker can be added behind the same interface.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from . import config
from .schemas import Clause, EvidenceStore, RetrievedClause

# One query per decision topic: clause ids are found by search, never hardcoded.
QUERIES: dict[str, str] = {
    "collision": "collision damage covered policy effective dates consistent",
    "exclusion": "mechanical failure excluded",
    "evidence": "missing evidence description damage human review",
    "fraud": "material contradictions fraud review",
    "deductible": "deductible subtracted eligible repair amount",
}
FREE_QUERY_HITS = 2

CLAUSE_HEADER = re.compile(r"^##\s+Clause\s+(?P<id>C-\d+)\s+-\s+(?P<title>.+)$", re.MULTILINE)
_TOKEN = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def parse_clauses(path: Path = config.CONTRACT_PATH) -> list[Clause]:
    """Split the Markdown contract into clauses using its section headers."""
    text = path.read_text(encoding="utf-8")
    matches = list(CLAUSE_HEADER.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end() : end].strip()
        clauses.append(Clause(clause_id=m.group("id"), title=m.group("title").strip(), text=body))
    return clauses


class ClauseRetriever:
    """BM25 retrieval over clauses (title + body)."""

    def __init__(self, clauses: list[Clause]):
        self.clauses = clauses
        self._bm25 = BM25Okapi([_tokens(f"{c.title} {c.text}") for c in clauses])

    def search(self, query: str, k: int = 3) -> list[tuple[Clause, float]]:
        scores = self._bm25.get_scores(_tokens(query))
        ranked = sorted(zip(self.clauses, scores, strict=True), key=lambda x: x[1], reverse=True)
        return [(c, float(s)) for c, s in ranked[:k] if s > 0]

    def best(self, query: str) -> Clause | None:
        hits = self.search(query, k=1)
        return hits[0][0] if hits else None

    def ids(self) -> set[str]:
        return {c.clause_id for c in self.clauses}


@lru_cache(maxsize=1)
def default_retriever() -> ClauseRetriever:
    """Retriever over the synthetic contract, built once per process."""
    return ClauseRetriever(parse_clauses())


def _hits(retriever: ClauseRetriever, tag: str, query: str, k: int) -> list[RetrievedClause]:
    return [
        RetrievedClause(
            clause=clause, query_tag=tag, query=query, score=round(s, 4), score_bm25=round(s, 4), rank=rank
        )
        for rank, (clause, s) in enumerate(retriever.search(query, k=k), start=1)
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
