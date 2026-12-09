"""LLM rephrasing (approach C): bounded by the citation validator, never changes the decision."""

import json

import pytest

from vericlaim import explain, intake, pipeline
from vericlaim.contract import default_retriever


class Scripted:
    """Fake LLM: returns the next scripted answer (str) or raises (Exception)."""

    name = "fake:scripted"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        a = self.answers.pop(0) if self.answers else self.answers_default(prompt)
        if isinstance(a, Exception):
            raise a
        return a

    @staticmethod
    def answers_default(prompt):
        original = prompt.split("Phrase d'origine : ", 1)[1].split("\nReponds", 1)[0]
        return json.dumps({"text": "En clair : " + original})


@pytest.fixture(scope="module")
def case001():
    raw = intake.load_synthetic_claims()["CLM-SYN-001"]
    return pipeline.process(raw, explainer=None)


def _rewrite(case, client):
    return explain.rewrite(case["decision"], case["evidence_store"], default_retriever().ids(), client)


def test_valid_rewrites_are_accepted_and_decision_is_unchanged(case001):
    d0 = case001["decision"]
    d, stats = _rewrite(case001, Scripted())
    assert stats.accepted == stats.statements == len(d0.statements) and stats.fallbacks == 0
    assert all(s.text.startswith("En clair") for s in d.statements)
    for f in ("decision", "route", "eligible_amount_eur", "citations", "rule", "fraud_score"):
        assert getattr(d, f) == getattr(d0, f), f
    assert d0.statements[0].text.startswith("Le sinistre")  # original not mutated


def test_invented_number_is_rejected_then_regenerated(case001):
    bad = json.dumps({"text": "Montant eligible : 99999 EUR."})
    d, stats = _rewrite(case001, Scripted(bad))
    assert stats.rejected == 1 and stats.regenerations == 1
    assert "numbers" in stats.rejections[0]
    assert stats.accepted == stats.statements  # second attempt (default answer) accepted


def test_unsupported_sentence_falls_back_to_template(case001):
    d0 = case001["decision"]
    vague = json.dumps({"text": "Le dossier est en ordre."})
    d, stats = explain.rewrite(
        d0, case001["evidence_store"], default_retriever().ids(), Scripted(*[vague] * 10)
    )
    assert stats.accepted == 0 and stats.fallbacks == stats.statements
    assert [s.text for s in d.statements] == [s.text for s in d0.statements]


def test_malformed_json_counts_as_schema_error(case001):
    d, stats = _rewrite(case001, Scripted("not json", json.dumps({"txt": "x"})))
    assert stats.schema_errors == 2
    assert stats.fallbacks == 1 and stats.accepted == stats.statements - 1


def test_unreachable_server_keeps_every_template_sentence(case001):
    d0 = case001["decision"]
    client = Scripted(explain.LLMUnavailable("connection refused"))
    d, stats = _rewrite(case001, client)
    assert stats.unavailable and stats.llm_calls == 1 and stats.fallbacks == stats.statements
    assert d.statements == d0.statements


def test_prompt_contains_evidence_values_not_raw_files(case001):
    client = Scripted()
    _rewrite(case001, client)
    assert "1850" in "".join(client.prompts)
    assert "data/" not in "".join(client.prompts) and ".svg" not in "".join(client.prompts)


def test_pipeline_traces_the_explainer_stage():
    raw = intake.load_synthetic_claims()["CLM-SYN-001"]
    out = pipeline.process(raw, explainer=Scripted())
    stage = next(s for s in out["trace"].stages if s.stage == "explainer")
    assert stage.details["accepted"] == stage.details["statements"] > 0
    assert out["trace"].config["explainer"] == "fake:scripted"
    assert out["decision"].route == "automatic" and out["decision"].eligible_amount_eur == 1550
    assert "En clair" in out["decision"].letter


def test_explainer_is_off_by_default():
    assert explain.default_client("off") is None
    assert isinstance(explain.default_client("ollama"), explain.OllamaClient)


def test_ollama_client_reports_unreachable_server():
    client = explain.OllamaClient(url="http://127.0.0.1:9", timeout=0.5)
    with pytest.raises(explain.LLMUnavailable):
        client.generate("x")
