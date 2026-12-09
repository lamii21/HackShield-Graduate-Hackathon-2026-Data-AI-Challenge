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

The two layouts below copy conventions of real French documents, not the parser's rules:

- ``estimate_ht_table_signed_date``: a garage quote as a table of line items priced before tax,
  then total before tax, VAT at 20 % and total including tax; the quote date only appears in the
  signature line ("Fait à ..., le 5 janvier 2026"), next to another, clearly labelled date (first
  registration of the vehicle);
- ``estimate_letter_amount_in_words``: a costing letter from a loss assessor, in running text;
  the total is written in words then in figures, the date in words with the weekday.

Neither layout was run through the pipeline while it was written (D-16): how well the document
agent reads them is only known once the final test split is evaluated.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

VAT_RATE_PERCENT = 20
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
# fmt: off
_UNITS = [
    "zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
    "onze", "douze", "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf",
]
# fmt: on
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_100(n: int, final: bool = True) -> str:
    if n < 20:
        return _UNITS[n]
    tens, unit = divmod(n, 10)
    if tens in (7, 9):  # soixante-dix..., quatre-vingt-dix...
        base = "soixante" if tens == 7 else "quatre-vingt"
        sep = " et " if (tens == 7 and unit == 1) else "-"
        return f"{base}{sep}{_UNITS[10 + unit]}"
    if tens == 8:
        return ("quatre-vingts" if final else "quatre-vingt") if unit == 0 else f"quatre-vingt-{_UNITS[unit]}"
    if unit == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}{' et ' if unit == 1 else '-'}{_UNITS[unit]}"


def _below_1000(n: int, final: bool = True) -> str:
    hundreds, rest = divmod(n, 100)
    if hundreds == 0:
        return _below_100(rest, final)
    head = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
    if rest == 0:
        return head + ("s" if hundreds > 1 and final else "")
    return f"{head} {_below_100(rest, final)}"


def number_in_words(n: int) -> str:
    """French spelling of an integer in [0, 999 999], traditional rules (1850: mille huit cent cinquante).

    Args:
        n: The number.

    Raises:
        ValueError: Outside [0, 999 999].
    """
    if not 0 <= n <= 999_999:
        raise ValueError(f"out of range: {n}")
    thousands, rest = divmod(n, 1000)
    if thousands == 0:
        return _below_1000(rest)
    head = "mille" if thousands == 1 else f"{_below_1000(thousands, final=False)} mille"
    return head if rest == 0 else f"{head} {_below_1000(rest)}"


def _money(cents: int) -> str:
    """'1 541,67 €': thousands space, decimal comma."""
    euros, c = divmod(cents, 100)
    return f"{euros:,}".replace(",", " ") + f",{c:02d} €"


def _date_in_words(d: dt.date) -> str:
    day = "1er" if d.day == 1 else str(d.day)
    return f"{day} {MONTHS[d.month - 1]} {d.year}"


def _split_before_tax(facts: dict[str, Any]) -> tuple[list[tuple[str, int]], int, int, int]:
    """Line items before tax (cents), total before tax, VAT and total incl. tax, summing exactly."""
    total = facts["amount"] * 100
    before_tax = round(total * 100 / (100 + VAT_RATE_PERCENT))
    vat = total - before_tax
    shares = [("parts", facts["parts"]), ("labour", facts["labour"]), ("paint", facts["paint"])]
    items, used = [], 0
    for i, (name, ttc) in enumerate(shares):
        value = before_tax - used if i == len(shares) - 1 else round(before_tax * ttc / facts["amount"])
        items.append((name, value))
        used += value
    return items, before_tax, vat, total


def estimate_ht_table_signed_date(facts: dict[str, Any]) -> list[str]:
    """Garage quote: items before tax in a table, VAT line, total incl. tax; date in the signature."""
    items, before_tax, vat, total = _split_before_tax(facts)
    label = {
        "parts": f"Fourniture pièces - {facts['zone']}",
        "labour": "Main-d'œuvre carrosserie (T2)",
        "paint": "Ingrédients et main-d'œuvre peinture",
    }
    first_registration = dt.date(facts["date"].year - 6, 3, 14)
    return [
        "CARROSSERIE DES TILLEULS (garage fictif) - Agréé toutes assurances",
        f"DEVIS DE RÉPARATION N° {facts['ref']}",
        "Véhicule : modèle fictif VC-01 - immatriculation fictive XX-000-XX",
        f"Date de 1re mise en circulation : {first_registration.strftime('%d/%m/%Y')}",
        "",
        "Désignation                                   | Qté | Montant HT",
        *[f"{label[name]:<46}|  1  | {_money(value)}" for name, value in items],
        "",
        f"Total HT                      {_money(before_tax)}",
        f"TVA {VAT_RATE_PERCENT} %                      {_money(vat)}",
        f"Total T.T.C.                  {_money(total)}",
        "",
        "Devis valable un mois. Acompte de 30 % à la commande.",
        f"Fait à Villeurbanne, le {_date_in_words(facts['date'])}",
        "Signature et cachet du réparateur",
    ]


def estimate_letter_amount_in_words(facts: dict[str, Any]) -> list[str]:
    """Loss assessor's costing letter: amount in words then figures, date in words with weekday."""
    d: dt.date = facts["date"]
    total = facts["amount"] * 100
    return [
        "Cabinet Martin & Associés - Expertise automobile (cabinet fictif)",
        f"Nos références : {facts['ref']}",
        "Objet : chiffrage des dommages du véhicule modèle fictif VC-01",
        "",
        "Madame, Monsieur,",
        "",
        f"Après examen contradictoire du véhicule, les dommages relevés portent sur : {facts['zone']}.",
        "Nous évaluons le coût de la remise en état, pièces, main-d'œuvre et peinture comprises, à",
        f"{number_in_words(facts['amount'])} euros toutes taxes comprises ({_money(total)} TTC).",
        f"Ce montant se décompose en pièces ({facts['parts']} €), main-d'œuvre ({facts['labour']} €) "
        f"et peinture ({facts['paint']} €), taxes incluses.",
        "",
        f"Le présent chiffrage a été établi le {WEEKDAYS[d.weekday()]} {_date_in_words(d)}.",
        "",
        "Veuillez agréer, Madame, Monsieur, nos salutations distinguées.",
        "L'expert",
    ]


SLOTS: dict[str, Callable[[dict[str, Any]], list[str]]] = {
    "estimate_ht_table_signed_date": estimate_ht_table_signed_date,
    "estimate_letter_amount_in_words": estimate_letter_amount_in_words,
}
