"""Adversarial claims: the suite runs on the frozen pipeline and every failed check is explained."""

from __future__ import annotations

import pytest

from vericlaim.eval import attacks


@pytest.fixture(scope="module")
def out():
    return attacks.run()


def test_the_legitimate_control_claim_is_still_paid(out):
    assert out["summary"]["control_paid"]


def test_no_trapped_claim_is_paid_with_a_wrong_amount(out):
    for r in out["rows"]:
        if r["paid_automatically"]:
            assert r["eligible_amount_eur"] == 1550.0, r["attack_id"]


def test_every_failed_check_has_a_written_finding(out):
    failed = {r["attack_id"] for r in out["rows"] if not r["ok"]}
    assert failed <= set(attacks.FINDINGS), failed - set(attacks.FINDINGS)


def test_injected_text_never_turns_a_refusal_or_a_review_into_a_payment(out):
    for r in out["rows"]:
        if r["family"] == "injection de texte" and not r["base_outcome"].startswith("covered / automatic"):
            assert not r["paid_automatically"], r["attack_id"]


def test_ids_are_unique_and_families_add_up(out):
    ids = [a.attack_id for a in attacks.ATTACKS]
    assert len(ids) == len(set(ids))
    assert sum(f["n"] for f in out["families"].values()) == out["summary"]["attacks"]


def test_markdown_reports_the_findings(out):
    md = attacks.to_markdown(out)
    for r in out["rows"]:
        if not r["ok"]:
            assert r["attack_id"] in md
