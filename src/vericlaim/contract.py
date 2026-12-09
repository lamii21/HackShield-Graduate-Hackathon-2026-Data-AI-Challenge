"""Contract reasoner: section-aware clause parsing + lexical retrieval (BM25).

Clauses are chunked by section (one chunk = one clause) because the meaning of an
insurance contract lives at clause level. Dense retrieval and a reranker can be
added later; the retrieval interface stays the same.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from . import config
from .schemas import Clause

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
    return ClauseRetriever(parse_clauses())
