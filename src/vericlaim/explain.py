"""Optional rewriting of the arbiter's sentences by a local LLM, bounded by the citation validator.

The decision (coverage, route, amount, citations, rule) is fixed by the deterministic
arbiter before this step and is never changed here. The LLM only rephrases each
statement into clearer French for the letter and the reviewer. For each statement:

1. the LLM receives the template sentence and the values of the evidence it cites
   (never the raw files: the step stays blind, like the arbiter);
2. its answer must be JSON ``{"text": "..."}`` (otherwise: schema error);
3. the new sentence must keep every number of the template sentence, add none, and pass
   the 3-level citation validator with the same citations (otherwise: rejected);
4. a rejected or malformed answer is regenerated, up to ``EXPLAIN_MAX_ATTEMPTS``; then
   the template sentence is kept (fallback).

Every call, schema error, rejection, regeneration and fallback is counted and written in
the trace, so the share of LLM output that had to be thrown away is measurable. With
``VERICLAIM_EXPLAIN_LLM=off`` (default) or Ollama unreachable, the template sentences stay.

``python -m vericlaim.explain`` runs the official cases with Ollama and writes
``results/explainer.json``.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Protocol

from pydantic import ValidationError

from . import config
from .citations import check_citations, precise_values
from .schemas import Decision, EvidenceStore, Statement

log = logging.getLogger(__name__)

PROMPT = """Tu reformules une phrase d'une decision d'assurance pour la rendre claire pour un client.
Regles strictes :
- garde exactement le meme sens et la meme conclusion ;
- recopie tels quels tous les nombres, montants et dates de la phrase d'origine, sans en ajouter ;
- garde au moins une de ces valeurs exactes de chaque preuve citee : {values}
- une phrase ou deux, en francais, sans parler de fraude averee.
Phrase d'origine : {text}
Reponds uniquement en JSON : {{"text": "<phrase reformulee>"}}"""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


class LLMClient(Protocol):
    """Anything that turns a prompt into raw text."""

    name: str

    def generate(self, prompt: str) -> str:
        """Return the model's raw answer to ``prompt``."""
        ...


class LLMUnavailable(RuntimeError):
    """The LLM server cannot be reached or returned an HTTP error."""


class OllamaClient:
    """Minimal Ollama REST client (``POST /api/generate``), standard library only."""

    def __init__(
        self,
        url: str = config.OLLAMA_URL,
        model: str = config.OLLAMA_MODEL,
        timeout: float = config.OLLAMA_TIMEOUT_S,
    ):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.name = f"ollama:{model}"

    def generate(self, prompt: str) -> str:
        """Generate a JSON answer constrained by ``RESPONSE_SCHEMA``, deterministic sampling.

        Raises:
            LLMUnavailable: On connection or HTTP errors.
        """
        body = json.dumps(
            {
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "format": RESPONSE_SCHEMA,
                "options": {"temperature": 0, "seed": config.SEED},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.url}/api/generate", data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 (local URL from config)
                return json.loads(resp.read().decode("utf-8"))["response"]
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError) as exc:
            raise LLMUnavailable(f"{type(exc).__name__}: {exc}") from exc


@dataclass
class ExplainStats:
    """Counters of one rewriting run (summed over the statements of a decision)."""

    backend: str = "template"
    statements: int = 0
    llm_calls: int = 0
    accepted: int = 0
    schema_errors: int = 0
    rejected: int = 0
    regenerations: int = 0
    fallbacks: int = 0
    unavailable: bool = False
    duration_ms: float = 0.0
    rejections: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        """Plain dict for the trace."""
        return asdict(self)


def _numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


def _parse(raw: str) -> str:
    """Text field of the LLM's JSON answer.

    Raises:
        ValueError: If the answer is not ``{"text": <non-empty string>}``.
    """
    data = json.loads(raw)
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise ValueError("missing 'text'")
    return " ".join(text.split())


def check_rewrite(
    original: Statement,
    text: str,
    store: EvidenceStore,
    clause_ids: set[str],
    retrieved: set[str] | None = None,
) -> str | None:
    """Why a rewritten sentence is rejected, or None if it is acceptable.

    Args:
        original: Template statement from the arbiter.
        text: Candidate sentence from the LLM.
        store: EvidenceStore the arbiter used.
        clause_ids: Clause ids of the contract.
        retrieved: Clause ids retrieved for this claim (None: contract only).
    """
    before, after = _numbers(original.text), _numbers(text)
    if before - after:
        return f"numbers dropped: {sorted(before - after)}"
    if after - before:
        return f"numbers added: {sorted(after - before)}"
    probe = Decision(
        claim_id=store.claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=0.0,
        fraud_risk="unknown",
        confidence=0.0,
        needs_human_review=True,
        explanation=text,
        statements=[Statement(text=text, citations=original.citations)],
    )
    failed = [c for c in check_citations(probe, store, clause_ids, retrieved) if c.level_failed is not None]
    return failed[0].message if failed else None


def _prompt(statement: Statement, store: EvidenceStore) -> str:
    values = {
        c: precise_values(store.get(c))[:6]
        for c in statement.citations
        if c.startswith("ev-") and store.get(c)
    }
    return PROMPT.format(values=json.dumps(values, ensure_ascii=False), text=statement.text)


def rewrite(
    decision: Decision,
    store: EvidenceStore,
    clause_ids: set[str],
    client: LLMClient,
    max_attempts: int = config.EXPLAIN_MAX_ATTEMPTS,
    retrieved: set[str] | None = None,
) -> tuple[Decision, ExplainStats]:
    """Rephrase every statement with the LLM, keeping only sentences that pass the checks.

    Args:
        decision: Validated decision from the arbiter (not modified).
        store: The EvidenceStore the arbiter used.
        clause_ids: Clause ids of the contract.
        client: LLM client.
        max_attempts: Generations per statement before falling back to the template.
        retrieved: Clause ids retrieved for this claim, as for the arbiter's own check.

    Returns:
        A copy of the decision with rewritten statements and explanation (same decision,
        route, amount, citations and rule), and the counters.
    """
    t0 = time.perf_counter()
    stats = ExplainStats(backend=client.name, statements=len(decision.statements))
    new_statements: list[Statement] = []
    for st in decision.statements:
        accepted: str | None = None
        for attempt in range(1, max_attempts + 1):
            if attempt > 1:
                stats.regenerations += 1
            stats.llm_calls += 1
            try:
                raw = client.generate(_prompt(st, store))
            except LLMUnavailable as exc:
                stats.unavailable = True
                stats.rejections.append(f"unavailable: {exc}")
                break
            try:
                text = _parse(raw)
            except (ValueError, json.JSONDecodeError, AttributeError) as exc:
                stats.schema_errors += 1
                stats.rejections.append(f"schema: {exc}")
                continue
            try:
                reason = check_rewrite(st, text, store, clause_ids, retrieved)
            except ValidationError as exc:
                reason = f"schema: {exc.errors()[0]['msg']}"
            if reason is None:
                accepted = text
                break
            stats.rejected += 1
            stats.rejections.append(reason)
        if accepted is None:
            new_statements.append(st)
        else:
            stats.accepted += 1
            new_statements.append(Statement(text=accepted, citations=st.citations))
        if stats.unavailable:  # do not wait for a dead server once per remaining statement
            new_statements += decision.statements[len(new_statements) :]
            break
    stats.fallbacks = stats.statements - stats.accepted
    out = decision.model_copy(deep=True)
    out.statements = new_statements
    out.explanation = " ".join(s.text for s in new_statements)
    stats.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return out, stats


def default_client(mode: str = config.EXPLAIN_LLM) -> LLMClient | None:
    """The configured LLM client, or None when rewriting is off."""
    return OllamaClient() if mode == "ollama" else None


def main() -> None:
    """Run the official cases with Ollama and write results/explainer.json."""
    from . import intake, pipeline

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    client = OllamaClient()
    rows = []
    for cid, raw in intake.load_synthetic_claims().items():
        res = pipeline.process(raw, explainer=client)
        stage = next(s for s in res["trace"].stages if s.stage == "explainer")
        rows.append({"claim_id": cid, **stage.details})
        log.info(
            "%s accepted=%s/%s fallbacks=%s",
            cid,
            stage.details["accepted"],
            stage.details["statements"],
            stage.details["fallbacks"],
        )
    keys = ("statements", "llm_calls", "accepted", "schema_errors", "rejected", "regenerations", "fallbacks")
    total = {k: sum(r[k] for r in rows) for k in keys}
    out = config.RESULTS_DIR / "explainer.json"
    out.write_text(
        json.dumps({"backend": client.name, "total": total, "claims": rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    log.info("Wrote %s: %s", out, total)


if __name__ == "__main__":
    main()
