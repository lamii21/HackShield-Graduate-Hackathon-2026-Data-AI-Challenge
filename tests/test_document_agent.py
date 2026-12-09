"""Document agent: real-world estimate conventions (French and English), written for these tests.

The examples follow common garage estimate and invoice layouts; none is taken from the case
generator, so they do not reuse the evaluation's held-out templates.
"""

from pathlib import Path

import pymupdf
import pytest

from vericlaim import arbiter
from vericlaim.agents import document_agent as da
from vericlaim.schemas import Attachment

FR_TABLE = """GARAGE DU CENTRE - CARROSSERIE PEINTURE
DEVIS N° D-2026-0412
Établi le 12 novembre 2026
Véhicule : Peugeot 208 - AB-123-CD
Zone endommagée : pare-chocs arrière, hayon

Désignation              Qté     P.U. HT      Montant HT
Pare-chocs arrière        1      420,00 €      420,00 €
Main d'œuvre (h)          6       65,00 €      390,00 €
Peinture                  1      731,67 €      731,67 €
Total pièces                                   420,00 €
Total HT                                     1 541,67 €
TVA 20 %                                       308,33 €
Net à payer                                  1 850,00 €
Validité du devis : 30 jours
"""

FR_INCIDENT_DATE_FIRST = """Devis de réparation
Date du sinistre : 03/11/2026
Date : 05/11/2026
Montant TTC : 12.450,00 EUR
"""

EN_UK = """ACME BODYSHOP LTD - REPAIR ESTIMATE
Estimate No. EST-7781
Date of issue: 12 November 2026
Vehicle: Ford Focus
Damaged area: rear bumper and tailgate
Subtotal: €1,541.67
VAT (20%): €308.33
Total (incl. VAT): €1,850.00
Valid until: 12 December 2026
"""

EN_US_DATE = """Repair estimate
Date: 11/25/2026
Amount due: EUR 2,340.50
"""

LABEL_NEXT_LINE = """Devis
Date du devis
2026-11-18
Total TTC
1 850,00 €
"""

SUBTOTALS = """Devis du 01/12/2026
Sous-total : 1 000,00
Total pièces : 600,00
TVA (20%) : 200,00
Total : 1 200,00
"""


def _attachment(folder: Path, text: str) -> Attachment:
    path = folder / "devis.txt"
    path.write_text(text, encoding="utf-8")
    return Attachment(ref="devis.txt", path=path, kind="document")


def test_official_sample_unchanged():
    text = (Path(__file__).resolve().parents[1] / "data/sample-claim/repair-estimate.txt").read_text()
    out = da.extract(text).fields
    assert out["amount_eur"].value == 1850 and out["amount_eur"].label == "Montant total TTC"
    assert out["estimate_date"].value == "2026-11-18" and out["estimate_date"].label == "Date du devis"
    assert out["zone"].value == "aile avant gauche et portiere avant gauche"
    assert out["reference"].value == "DEV-001"


def test_french_table_with_ht_tva_and_textual_date():
    out = da.extract(FR_TABLE).fields
    assert out["amount_eur"].value == 1850.0
    assert out["amount_eur"].label == "Net à payer"
    assert out["amount_eur"].details["totals_consistent"] is True
    assert out["estimate_date"].value == "2026-11-12"
    assert out["zone"].value == "pare-chocs arrière, hayon"
    assert out["reference"].value == "D-2026-0412"


def test_incident_date_is_not_the_estimate_date_and_dot_thousands():
    out = da.extract(FR_INCIDENT_DATE_FIRST).fields
    assert out["estimate_date"].value == "2026-11-05"
    assert out["amount_eur"].value == 12450.0


def test_english_uk_estimate():
    out = da.extract(EN_UK).fields
    assert out["amount_eur"].value == 1850.0 and out["amount_eur"].details["totals_consistent"] is True
    assert out["estimate_date"].value == "2026-11-12"  # not the "valid until" date
    assert out["zone"].value == "rear bumper and tailgate"
    assert out["reference"].value == "EST-7781"


def test_month_first_date_only_when_the_day_cannot_be_a_month():
    out = da.extract(EN_US_DATE).fields
    assert out["estimate_date"].value == "2026-11-25"
    assert out["estimate_date"].details["format"] == "month-first"
    assert out["amount_eur"].value == 2340.5
    ambiguous = da.extract("Repair estimate\nDate: 04/11/2026\nAmount due: EUR 900.00").fields
    assert ambiguous["estimate_date"].value == "2026-11-04"  # day first, flagged
    assert ambiguous["estimate_date"].details["ambiguous"] and ambiguous["estimate_date"].confidence == 0.8
    french = da.extract("Devis\nDate : 04/11/2026\nTotal TTC : 900 €").fields
    assert not french["estimate_date"].details["ambiguous"]
    assert french["estimate_date"].confidence == 0.9  # generic "Date" label


def test_value_on_the_next_line():
    out = da.extract(LABEL_NEXT_LINE).fields
    assert out["amount_eur"].value == 1850.0 and out["estimate_date"].value == "2026-11-18"


def test_total_is_computed_from_ht_and_tva_with_lower_confidence():
    out = da.extract("Devis du 01/12/2026\nTotal HT : 1 000,00 €\nTVA 20 % : 200,00 €").fields
    assert out["amount_eur"].value == 1200.0
    assert out["amount_eur"].details["amount_kind"] == "computed_ht_plus_tax"
    assert out["amount_eur"].confidence == 0.85


def test_subtotals_partials_and_percentages_are_not_the_total():
    out = da.extract(SUBTOTALS).fields
    assert out["amount_eur"].value == 1200.0
    assert out["amount_eur"].details["amount_kind"] == "total"
    assert out["amount_eur"].details["totals_consistent"] is True
    assert out["amount_eur"].confidence == 0.9  # 0.95 when consistent, capped: no currency written
    pre_tax_total = da.extract(
        "Devis du 01/12/2026\nTotal HT : 1 000,00 €\nTotal : 1 000,00 €\nTVA : 200,00 €"
    )
    assert pre_tax_total.fields["amount_eur"].value == 1200.0


def test_other_currency_is_rejected_not_converted():
    ext = da.extract("Repair estimate\nDate of issue: 2026-11-12\nTotal due: $1,850.00")
    assert "amount_eur" not in ext.fields
    assert ext.problems and "currency" in ext.problems[0]


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1 850,00", 1850.0),
        ("1.850,00", 1850.0),
        ("1,850.00", 1850.0),
        ("1850", 1850.0),
        ("1'850.50", 1850.5),
    ],
)
def test_parse_number(raw, value):
    assert da.parse_number(raw) == value


def test_invalid_values_are_dropped():
    out = da.extract("Devis\nDate du devis : 31/02/2026\nTotal TTC : 0,00 €").fields
    assert "estimate_date" not in out and "amount_eur" not in out


def test_agent_on_a_pdf_table(tmp_path):
    pdf = tmp_path / "devis-garage.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for left, right in [
        ("DEVIS N° D-2026-0412", ""),
        ("Établi le 12/11/2026", ""),
        ("Zone endommagée : aile avant droite", ""),
        ("Total HT", "1 541,67 €"),
        ("TVA 20 %", "308,33 €"),
        ("Net à payer", "1 850,00 €"),
    ]:
        page.insert_text((72, y), left, fontname="helv")
        if right:
            page.insert_text((400, y), right, fontname="helv")
        y += 20
    doc.save(pdf)
    res = da._analyse(Attachment(ref="devis-garage.pdf", path=pdf, kind="document"), "devis-garage")
    assert not res.errors
    by_field = {e.attributes["field"]: e for e in res.evidences}
    assert by_field["estimate_amount"].attributes["amount_eur"] == 1850.0
    assert by_field["estimate_amount"].source_ref == "devis-garage.pdf#Net à payer"
    assert by_field["estimate_date"].attributes["estimate_date"] == "2026-11-12"
    assert by_field["estimate_zone"].attributes["zone"] == "aile avant droite"


def test_extraction_details_are_not_citation_support(tmp_path):
    """Metadata such as the currency must not let a wrong statement pass the L3 check."""
    text = "Devis\nDate du devis : 2026-11-18\nTotal TTC : 1 850,00 EUR"
    evidences = da._analyse(_attachment(tmp_path, text), "devis").evidences
    ev = next(e for e in evidences if e.attributes["field"] == "estimate_amount")
    assert ev.attributes["extraction"]["currency"] == "EUR"
    assert "EUR" not in arbiter.support_values(ev)
    assert "1850" in arbiter.support_values(ev)


def test_missing_total_names_the_reason(tmp_path):
    errors = da._analyse(_attachment(tmp_path, "Devis du 01/12/2026\nTotal HT : 1 000,00 €"), "x").errors
    assert errors and "only a total before tax" in errors[0].message
