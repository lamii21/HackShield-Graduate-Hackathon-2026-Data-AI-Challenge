"""Code freeze: the final split cannot be drawn early, with a used seed or without the new layouts.

No test here generates or reads the final split itself.
"""

import datetime as dt
import random

import pytest

from vericlaim import config
from vericlaim.eval import freeze, freeze_slots, generator


def test_refused_before_the_freeze_time():
    before = dt.datetime.fromisoformat(config.FREEZE_NOT_BEFORE) - dt.timedelta(minutes=1)
    with pytest.raises(freeze.FreezeRefused):
        freeze.check_time(before)
    freeze.check_time(before + dt.timedelta(minutes=2))


def test_dev_and_test_seeds_are_refused():
    for spec in (generator.SPLITS["dev"], generator.SPLITS["test"]):
        with pytest.raises(freeze.FreezeRefused):
            freeze.check_seed(config.SEED + spec["seed_offset"])
    freeze.check_seed(config.SEED + 7)


def test_unwritten_slot_is_refused(monkeypatch):
    def todo(facts):
        raise NotImplementedError

    monkeypatch.setattr(freeze_slots, "SLOTS", {"estimate_todo": todo})
    with pytest.raises(freeze.FreezeRefused):
        freeze.check_slots()


def test_slot_layout_is_rendered_from_the_true_facts(monkeypatch):
    def amount_first(facts):
        return [f"TOTAL {facts['amount']} EUR", f"le {facts['date'].isoformat()}", facts["zone"]]

    monkeypatch.setitem(freeze_slots.SLOTS, "estimate_amount_first", amount_first)
    case = generator.sample_case(random.Random(3), "CLM-T-0001", "POL-T-0001", "covered_clean")
    assert case.estimate is not None
    generator.perturb(random.Random(0), case, "estimate_amount_first", held_out=True)
    lines = generator.estimate_lines(case)
    assert lines[0] == f"TOTAL {case.estimate.amount} EUR"
    assert case.held_out and case.perturbation == "estimate_amount_first"


def test_new_layouts_never_reach_dev_or_test():
    for name in ("dev", "test"):
        pool = generator.SPLITS[name].get("held_out", generator.HELD_OUT_PERTURBATIONS)
        assert not set(pool) & set(freeze_slots.SLOTS)
        assert not set(generator.SEEN_PERTURBATIONS) & set(freeze_slots.SLOTS)
    assert set(freeze_slots.SLOTS) <= set(generator.SPLITS["final"]["held_out"])
