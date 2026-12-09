"""Document agent: extracts structured fields from repair estimates (.txt or .pdf).

Rule-based extraction driven by labels, written from common estimate and invoice conventions
(French and English), not from any particular template:

- text is cut into segments (lines, then columns separated by tabs, ``|`` or wide spaces), so a
  label is only read together with the value next to it (or in the next segment);
- amounts: the total including tax ("Total TTC", "Net à payer", "Amount due", "Total incl. VAT")
  wins over a generic "Total"; sub-totals, partial totals (parts, labour), totals before tax and
  tax lines are never taken as the total; when only the total before tax and the tax are given,
  the total is their sum, with a lower confidence. European and English number formats are read
  ("1 850,00", "1.850,00", "1,850.00"); an amount in another currency is rejected, never converted;
- dates: the estimate's own date ("Date du devis", "Établi le", "Date of issue"...), never the
  incident, validity, due or registration date; ISO, numeric day-first (month-first only when
  the day cannot be a month) and textual dates in French or English;
- a value that does not validate (impossible date, zero amount) is dropped, not guessed.

Every evidence records the label it was read from in ``source_ref``, so a reviewer can find it
in the document. How the value was read (label, kind of total, currency, date format, ambiguity)
goes in the nested ``attributes["extraction"]``: nested values are deliberately not support
values for the citation validator (level 3), only the extracted facts are. An optional local
LLM extractor can be plugged in later, behind the same validation and fallback.

Evidence ids: ``ev-pdf-<document-slug>-amount|date|zone``; fields: ``estimate_amount``,
``estimate_date``, ``estimate_zone``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..schemas import AgentResult, Attachment, ClaimFile, ErrorState, Evidence, PipelineError
from .ids import unique_slugs

BACKEND = "rules-v2"
REQUIRED_FIELDS = ("amount_eur", "estimate_date")
MAX_AMOUNT_EUR = 1_000_000


def _rx(*parts: str) -> re.Pattern[str]:
    """Case-insensitive alternation of the given regex parts."""
    return re.compile("|".join(parts), re.IGNORECASE)


# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #
TOTAL_TTC = _rx(
    r"montant\s+total\s+(?:ttc|toutes\s+taxes\s+comprises)",
    r"total\s+(?:ttc|toutes\s+taxes\s+comprises)",
    r"montant\s+ttc",
    r"(?:net|total|montant|reste)\s+[àa]\s+payer",
    r"total\s+(?:amount\s+)?(?:due|payable)",
    r"amount\s+(?:due|payable)",
    r"balance\s+due",
    r"grand\s+total",
    r"total\s*\(?\s*inc(?:l|luding|\.)?\.?\s*(?:vat|tax(?:es)?)\s*\)?",
)
TOTAL_HT = _rx(
    r"sous[\s-]*total",
    r"sub[\s-]*total",
    r"total\s*\(?\s*(?:ht|hors\s+taxes?|net\s+ht|excl(?:uding|\.)?)",
    r"montant\s+(?:ht|hors\s+taxes?)",
    r"net\s+amount",
)
TAX = _rx(r"\b(?:tva|t\.v\.a\.?|vat|sales\s+tax|taxes?)\b")
TOTAL_GENERIC = _rx(r"montant\s+total", r"total\s+g[ée]n[ée]ral", r"\btotal\b")
PARTIAL_TOTAL = _rx(
    r"pi[èe]ces?", r"main[\s-]+d['’]?\s*[œo]e?uvre", r"labou?r", r"parts", r"peinture", r"paint"
)

DATE_LABEL = _rx(
    r"date\s+du\s+devis",
    r"date\s+d['’]?\s*(?:[ée]mission|[ée]tablissement)",
    r"date\s+de\s+r[ée]daction",
    r"(?:[ée]tabli|fait|[ée]mis|r[ée]dig[ée])\s+le",
    r"devis\s+du",
    r"(?:estimate|quote|quotation|invoice)\s+date",
    r"date\s+of\s+(?:issue|estimate|quote)",
    r"issue\s+date",
    r"issued(?:\s+on)?",
    r"dated",
)
DATE_GENERIC = _rx(r"\bdate\b", r"(?:^|,\s*)le\b")
DATE_EXCLUDE = _rx(
    r"sinistre",
    r"accident",
    r"incident",
    r"\bloss\b",
    r"naissance",
    r"birth",
    r"validit",
    r"\bvalid",
    r"expir",
    r"[ée]ch[ée]ance",
    r"\bdue\b",
    r"circulation",
    r"registration",
    r"immatricul",
    r"livraison",
    r"delivery",
    r"rendez",
    r"appointment",
    r"paiement",
    r"payment",
    r"intervention",
    r"entr[ée]e",
    r"sortie",
)
ZONE_LABEL = _rx(
    r"zones?(?:\s+(?:endommag[ée]e?s?|du\s+choc|concern[ée]e?s?|sinistr[ée]e?s?|[àa]\s+r[ée]parer))?",
    r"parties?\s+(?:endommag[ée]e?s?|concern[ée]e?s?|[àa]\s+r[ée]parer)",
    r"(?:emplacement|localisation)\s+du\s+dommage",
    r"damaged?\s+(?:area|part|zone|panel)s?",
    r"(?:area|location)\s+of\s+damage",
    r"damage\s+location",
    r"impact\s+(?:area|zone|point)",
)
REFERENCE_LABEL = _rx(
    r"r[ée]f[ée]rence",
    r"r[ée]f\.",
    r"n[°ºo]\s*(?:de\s+)?devis",
    r"devis\s+n[°ºo]\.?",
    r"(?:quote|estimate|quotation)\s+(?:no\.?|number|#|ref\.?)",
)
VEHICLE_LABEL = _rx(r"v[ée]hicule", r"vehicle", r"mod[èe]le", r"model")

CURRENCY_EUR = _rx(r"€", r"\beur\b", r"\beuros?\b")
CURRENCY_OTHER = _rx(r"\$", r"£", r"¥", r"\b(?:usd|gbp|chf|mad|dhs?|dirhams?|dollars?|pounds?)\b")
NUMBER = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:[ .,']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\w%])(?!\s*%)"
)
WORDS = re.compile(r"[A-Za-zÀ-ÿ]{3,}")

MONTHS = {
    "janvier": 1, "janv": 1, "january": 1, "jan": 1,
    "février": 2, "fevrier": 2, "févr": 2, "fevr": 2, "fév": 2, "fev": 2, "february": 2, "feb": 2,
    "mars": 3, "march": 3, "mar": 3,
    "avril": 4, "avr": 4, "april": 4, "apr": 4,
    "mai": 5, "may": 5,
    "juin": 6, "june": 6, "jun": 6,
    "juillet": 7, "juil": 7, "july": 7, "jul": 7,
    "août": 8, "aout": 8, "august": 8, "aug": 8,
    "septembre": 9, "sept": 9, "september": 9, "sep": 9,
    "octobre": 10, "oct": 10, "october": 10,
    "novembre": 11, "nov": 11, "november": 11,
    "décembre": 12, "decembre": 12, "déc": 12, "dec": 12, "december": 12,
}  # fmt: skip
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_ISO = re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")
DATE_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})\b")
DATE_DAY_MONTH = re.compile(rf"\b(1er|\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\.?,?\s+(\d{{4}})\b", re.I)
DATE_MONTH_DAY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
ENGLISH_HINTS = _rx(
    r"\bestimate\b", r"\bquote\b", r"\bamount\b", r"\bvehicle\b", r"\bdamage\b", r"\bdate\s+of\b"
)


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
@dataclass
class Found:
    """One extracted value, with the label it was read from and how sure the reading is."""

    value: Any
    label: str
    confidence: float
    details: dict[str, Any] = field(default_factory=dict)


def normalise(text: str) -> str:
    """Unicode-normalise and unify the spaces and apostrophes that PDFs and word processors produce."""
    text = unicodedata.normalize("NFKC", text)
    for ch in (" ", " ", " ", " "):
        text = text.replace(ch, " ")
    return text.replace("’", "'").replace("\r\n", "\n").replace("\r", "\n")


def segments(text: str) -> list[str]:
    """Lines, each cut into columns at tabs, ``|`` and runs of three or more spaces."""
    return [
        s.strip() for line in text.split("\n") for s in re.split(r"\t+|\s*\|\s*|\s{3,}", line) if s.strip()
    ]


def parse_number(raw: str) -> float | None:
    """Read a number written with European or English separators; None if it is ambiguous."""
    s = re.sub(r"[ ']", "", raw)
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        head, *rest = s.split(sep)
        if len(rest) == 1 and len(rest[0]) in (1, 2):
            s = f"{head}.{rest[0]}"
        elif rest and all(len(p) == 3 for p in rest):
            s = head + "".join(rest)
        else:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def money_in(text: str) -> tuple[float, str | None] | None:
    """The last amount in ``text`` (percentages excluded) and its currency: ``EUR``, ``other`` or None."""
    for m in reversed(list(NUMBER.finditer(text))):
        value = parse_number(m.group(1))
        if value is not None:
            currency = (
                "other" if CURRENCY_OTHER.search(text) else "EUR" if CURRENCY_EUR.search(text) else None
            )
            return value, currency
    return None


def _only_value(seg: str) -> bool:
    """True when a segment holds a value and no words (currency names aside)."""
    return not WORDS.search(CURRENCY_OTHER.sub("", CURRENCY_EUR.sub("", seg)))


def _valid_date(y: int, m: int, d: int) -> date | None:
    try:
        value = date(y, m, d)
    except ValueError:
        return None
    return value if 1990 <= value.year <= 2100 else None


def parse_date(text: str, english: bool = False) -> tuple[date, dict[str, Any], int] | None:
    """The first date in ``text``, how it was read, and where it starts.

    Numeric dates are read day first (European use) unless the first number cannot be a month
    being second; a day-first reading of an English document with both numbers <= 12 is flagged
    as ambiguous.
    """
    candidates = []
    if m := DATE_ISO.search(text):
        if d := _valid_date(int(m[1]), int(m[2]), int(m[3])):
            candidates.append((m.start(), d, {"format": "iso", "raw": m[0], "ambiguous": False}))
    if m := DATE_DAY_MONTH.search(text):
        day = 1 if m[1].lower() == "1er" else int(m[1])
        if d := _valid_date(int(m[3]), MONTHS[m[2].lower()], day):
            candidates.append((m.start(), d, {"format": "day-month-text", "raw": m[0], "ambiguous": False}))
    if m := DATE_MONTH_DAY.search(text):
        if d := _valid_date(int(m[3]), MONTHS[m[1].lower()], int(m[2])):
            candidates.append((m.start(), d, {"format": "month-day-text", "raw": m[0], "ambiguous": False}))
    if m := DATE_NUMERIC.search(text):
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        y = y + 2000 if y < 100 else y
        day_first = a > 12 or b <= 12
        d = _valid_date(y, b, a) if day_first else _valid_date(y, a, b)
        if d:
            ambiguous = english and a <= 12 and b <= 12 and a != b
            fmt = "day-first" if day_first else "month-first"
            candidates.append((m.start(), d, {"format": fmt, "raw": m[0], "ambiguous": ambiguous}))
    if not candidates:
        return None
    start, d, details = min(candidates, key=lambda c: c[0])
    return d, details, start


def _value_text(seg: str, label: re.Match[str]) -> str | None:
    """Text after a ``label: value`` separator, or None when the label is not used as a field name."""
    m = re.match(r"\s*(?:[:=]|[-–]\s|\s{1,2}(?=[A-Za-z0-9À-ÿ]))\s*(.+)", seg[label.end() :])
    return m[1].strip() if m and m[1].strip() else None


# --------------------------------------------------------------------------- #
# Field extraction
# --------------------------------------------------------------------------- #
def _amount(segs: list[str]) -> tuple[Found | None, str | None]:
    """The estimate total, or None with the reason why it could not be read."""
    found: dict[str, list[tuple[float, str, str | None]]] = {"ttc": [], "ht": [], "tax": [], "total": []}
    for i, seg in enumerate(segs):
        for kind, pattern in (("ttc", TOTAL_TTC), ("ht", TOTAL_HT), ("tax", TAX), ("total", TOTAL_GENERIC)):
            m = pattern.search(seg)
            if not m:
                continue
            if kind == "total" and PARTIAL_TOTAL.search(seg):
                break
            money = money_in(seg[m.end() :])
            if money is None and i + 1 < len(segs) and _only_value(segs[i + 1]):
                money = money_in(segs[i + 1])  # value in the next column or line
            if money is not None and money[0] > 0:
                found[kind].append((money[0], m[0].strip(), money[1]))
            break
    doc_currency = "EUR" if any(c == "EUR" for v in found.values() for _, _, c in v) else None

    def pick(kind: str, confidence: float) -> tuple[Found | None, str | None]:
        value, label, currency = found[kind][-1]  # totals come last in an estimate
        if currency == "other":
            return None, f"amount in a currency other than EUR ({label})"
        if value > MAX_AMOUNT_EUR:
            return None, f"implausible amount {value:g} ({label})"
        details: dict[str, Any] = {
            "amount_kind": kind,
            "currency": currency or doc_currency or "EUR (assumed)",
        }
        if found["ht"] and found["tax"]:
            details["totals_consistent"] = abs(found["ht"][-1][0] + found["tax"][-1][0] - value) <= 1.0
            confidence = 0.95 if kind == "total" and details["totals_consistent"] else confidence
            if not details["totals_consistent"]:
                confidence = min(confidence, 0.8)
        if not (currency or doc_currency):
            confidence = min(confidence, 0.9)
        return Found(value, label, confidence, details), None

    if found["ttc"]:
        return pick("ttc", 0.99)
    # An explicit "Total" wins over a computed one, unless it is just the total before tax.
    if found["total"] and not (found["ht"] and abs(found["total"][-1][0] - found["ht"][-1][0]) < 0.01):
        return pick("total", 0.9)
    if found["ht"] and found["tax"]:
        (ht, ht_label, c1), (tax, tax_label, c2) = found["ht"][-1], found["tax"][-1]
        if "other" in (c1, c2):
            return None, "amount in a currency other than EUR"
        if tax < ht:
            details = {"amount_kind": "computed_ht_plus_tax", "currency": doc_currency or "EUR (assumed)"}
            return Found(round(ht + tax, 2), f"{ht_label} + {tax_label}", 0.85, details), None
    if found["total"]:
        return pick("total", 0.9)
    if found["ht"]:
        return None, "only a total before tax was found"
    return None, None


def _date(segs: list[str], english: bool) -> Found | None:
    """The estimate's own date: an explicit label first, then a generic 'Date' not about something else."""
    for pattern, confidence in ((DATE_LABEL, 0.99), (DATE_GENERIC, 0.9)):
        for i, seg in enumerate(segs):
            for m in pattern.finditer(seg):
                rest = seg[m.end() :]
                parsed = parse_date(rest, english)
                if parsed is None and pattern is DATE_LABEL and i + 1 < len(segs) and not rest.strip(" :"):
                    parsed = parse_date(segs[i + 1], english)
                    rest = ""
                if parsed is None:
                    continue
                value, details, start = parsed
                if DATE_EXCLUDE.search(seg[: m.end()] + rest[:start]):
                    continue  # this date is about something else (incident, validity, ...)
                conf = min(confidence, 0.8) if details["ambiguous"] else confidence
                return Found(value.isoformat(), m[0].strip(" ,"), conf, details)
    return None


def _text_field(segs: list[str], pattern: re.Pattern[str], value_pattern: str | None = None) -> Found | None:
    """A ``Label: value`` field whose label starts a segment."""
    for seg in segs:
        m = pattern.match(seg)
        value = _value_text(seg, m) if m else None
        if value is None:
            continue
        if value_pattern is not None:
            vm = re.match(value_pattern, value)
            if not vm:
                continue
            value = vm[0]
        return Found(value, m[0].strip(), 0.95)
    return None


@dataclass
class Extraction:
    """Every field read from one document, plus the reasons a required field could not be read."""

    fields: dict[str, Found]
    problems: list[str]


def extract(text: str) -> Extraction:
    """Read the estimate fields from a document's text.

    Args:
        text: Raw text of the document.

    Returns:
        The fields found (``amount_eur``, ``estimate_date``, ``zone``, ``reference``, ``vehicle``)
        and the problems met.
    """
    text = normalise(text)
    segs = segments(text)
    english = bool(ENGLISH_HINTS.search(text))
    fields: dict[str, Found] = {}
    problems: list[str] = []
    amount, why = _amount(segs)
    if amount is not None:
        fields["amount_eur"] = amount
    elif why:
        problems.append(why)
    if (when := _date(segs, english)) is not None:
        fields["estimate_date"] = when
    for name, pattern, value_pattern in (
        ("zone", ZONE_LABEL, None),
        ("reference", REFERENCE_LABEL, r"[A-Za-z0-9][A-Za-z0-9/_.-]*"),
        ("vehicle", VEHICLE_LABEL, None),
    ):
        if (found := _text_field(segs, pattern, value_pattern)) is not None:
            fields[name] = found
    return Extraction(fields, problems)


def extract_fields(text: str) -> dict[str, object]:
    """Field values only (``amount_eur``, ``estimate_date``, ``zone``, ``reference``, ``vehicle``)."""
    return {name: found.value for name, found in extract(text).fields.items()}


def read_text(path: Path) -> str:
    """Return the text of a .txt or .pdf document."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Agent
# --------------------------------------------------------------------------- #
def _analyse(att: Attachment, doc_slug: str) -> AgentResult:
    tag = f"ev-pdf-{doc_slug}"
    try:
        text = read_text(att.path)
    except Exception as exc:  # unreadable/corrupt file -> named state, never a crash
        return AgentResult(
            agent="document_agent",
            errors=[
                PipelineError(
                    stage="document_agent",
                    state=ErrorState.EXTRACTION_FAILED,
                    message=f"Document unreadable: {type(exc).__name__}",
                    source_ref=att.ref,
                )
            ],
        )

    extraction = extract(text)
    fields = extraction.fields
    missing = [f for f in REQUIRED_FIELDS if f not in fields]
    result = AgentResult(agent="document_agent")
    if missing:
        reasons = f" ({'; '.join(extraction.problems)})" if extraction.problems else ""
        result.errors.append(
            PipelineError(
                stage="document_agent",
                state=ErrorState.EXTRACTION_FAILED,
                message=f"Partial extraction, missing field(s): {', '.join(missing)}{reasons}",
                source_ref=att.ref,
            )
        )
    name = att.path.name
    if (amount := fields.get("amount_eur")) is not None:
        computed = amount.details["amount_kind"] == "computed_ht_plus_tax"
        what = "un total HT et une TVA dont la somme est de" if computed else "un montant de"
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-amount",
                source_type="pdf",
                source_ref=f"{name}#{amount.label}",
                claim=f"Le devis de reparation indique {what} {amount.value:g} EUR TTC.",
                confidence=amount.confidence,
                attributes={
                    "field": "estimate_amount",
                    "amount_eur": amount.value,
                    "reference": fields["reference"].value if "reference" in fields else None,
                    "extraction": {"label": amount.label, **amount.details},
                },
            )
        )
    if (when := fields.get("estimate_date")) is not None:
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-date",
                source_type="pdf",
                source_ref=f"{name}#{when.label}",
                claim=f"Le devis est date du {when.value}.",
                confidence=when.confidence,
                attributes={
                    "field": "estimate_date",
                    "estimate_date": when.value,
                    "extraction": {"label": when.label, **when.details},
                },
            )
        )
    if (zone := fields.get("zone")) is not None:
        result.evidences.append(
            Evidence(
                evidence_id=f"{tag}-zone",
                source_type="pdf",
                source_ref=f"{name}#{zone.label}",
                claim=f"Le devis porte sur la zone : {zone.value}.",
                confidence=zone.confidence,
                attributes={
                    "field": "estimate_zone",
                    "zone": zone.value,
                    "extraction": {"label": zone.label},
                },
            )
        )
    return result


def run(claim: ClaimFile) -> AgentResult:
    """Analyse every document attachment of the claim.

    Args:
        claim: The normalised claim.

    Returns:
        Evidence per document, extraction errors, the documents read and the backend.
    """
    docs = [a for a in claim.attachments if a.kind == "document" and a.exists]
    out = AgentResult(agent="document_agent", input_refs=[a.ref for a in docs], backend=BACKEND)
    for att, doc_slug in zip(docs, unique_slugs([a.path for a in docs]), strict=True):
        r = _analyse(att, doc_slug)
        out.evidences += r.evidences
        out.errors += r.errors
    return out
