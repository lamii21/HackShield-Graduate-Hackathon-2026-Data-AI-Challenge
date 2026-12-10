"""Fault injection: a switched-off agent never leads to an automatic payment."""

from __future__ import annotations

import pytest

from vericlaim import pipeline
from vericlaim.eval import faults, generator


@pytest.fixture(scope="module")
def small_split(tmp_path_factory):
    out = tmp_path_factory.mktemp("faults") / "dev"
    generator.generate_split("dev", out, 24, 7)
    return out


def test_reference_run_has_automatic_decisions(small_split):
    rows = faults.run_split(small_split, "none")
    assert faults.summarise(rows)["automatic_decisions"] > 0


@pytest.mark.parametrize("agent", ["form_agent", "document_agent", "image_agent"])
def test_an_agent_down_sends_every_claim_to_review(small_split, agent):
    rows = faults.run_split(small_split, agent)
    summary = faults.summarise(rows)
    assert summary["automatic_decisions"] == 0
    assert summary["unsafe_automatic_payments"] == []
    assert all(r["route"] in {"human_review", "fraud_review"} for r in rows)


def test_specialists_are_restored_after_a_fault(small_split):
    before = dict(pipeline.SPECIALISTS)
    faults.run_split(small_split, "document_agent")
    assert pipeline.SPECIALISTS == before


def test_unsafe_payment_definition():
    paid = {"route": "automatic", "decision": "covered"}
    assert faults.unsafe_payment({**paid, "expected_decision": "not_covered", "expected_route": "automatic"})
    assert faults.unsafe_payment(
        {**paid, "expected_decision": "undetermined", "expected_route": "fraud_review"}
    )
    assert not faults.unsafe_payment({**paid, "expected_decision": "covered", "expected_route": "automatic"})
    assert not faults.unsafe_payment(
        {
            "route": "human_review",
            "decision": "undetermined",
            "expected_decision": "covered",
            "expected_route": "automatic",
        }
    )


def test_markdown_lists_every_fault():
    run = {
        "outcome_accuracy": 1.0,
        "automatic_decisions": 0,
        "automatic_precision": None,
        "unsafe_automatic_payments": [],
    }
    out = {
        "protocol": {"n": 2, "seed": 1, "frozen_commit": "abc"},
        "reference_check": {"differences": []},
        "runs": {f: run for f in faults.FAULTS},
    }
    md = faults.to_markdown(out)
    assert all(faults.LABELS[f] in md for f in faults.FAULTS)
