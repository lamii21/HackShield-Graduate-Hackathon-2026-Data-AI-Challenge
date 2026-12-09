"""Held-out estimate perturbations for the final test split (code freeze), written by Saadblkk.

Why a separate author: the document agent was written by lamii21, so new estimate layouts written
by the same person would be biased toward what the parser already reads. These two layouts are
never used in dev or in the current test split, and must be written without running the pipeline
on them.

Contract of a slot (see ``tests/test_freeze.py``):

- signature ``slot(facts: dict) -> list[str]``: the text lines of the estimate;
- ``facts`` holds the true values: ``ref`` (str), ``amount`` (int, EUR incl. VAT), ``date``
  (``datetime.date``), ``zone`` (str), ``parts``, ``labour``, ``paint`` (int, EUR);
- a careful human reader must be able to find the true total and the true date in the lines
  (the labels are computed from the facts, not from the rendering), and nothing else changes;
- deterministic: no randomness, no clock.

Rename the keys of ``SLOTS`` to say what each layout is (for example ``estimate_amount_in_words``);
the names appear in the metrics as perturbation types. Until a slot is written, ``make freeze``
refuses to run.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def _slot_one(facts: dict[str, Any]) -> list[str]:
    raise NotImplementedError("held-out estimate perturbation 1 (Saadblkk)")


def _slot_two(facts: dict[str, Any]) -> list[str]:
    raise NotImplementedError("held-out estimate perturbation 2 (Saadblkk)")


SLOTS: dict[str, Callable[[dict[str, Any]], list[str]]] = {
    "estimate_heldout_1": _slot_one,
    "estimate_heldout_2": _slot_two,
}
