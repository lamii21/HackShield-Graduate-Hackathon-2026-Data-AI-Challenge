"""Seeded generator of synthetic claim cases with contract-derived ground truth.

Each case starts from a latent scenario (what really happened). It is rendered into the
files a claimant would send: claim form, policy, photos (SVG, or JPEG for one held-out
perturbation) and a repair estimate (TXT or PDF). It is then labelled from the latent
scenario with the contract rules, transcribed below independently of ``config.py``,
never from the pipeline's output. The pipeline only reads ``claims.json``,
``policies.json`` and the attachments. ``labels.json`` is evaluation ground truth.

Splits:
- ``dev``: tuning and error analysis. Thresholds are tuned on this split only.
- ``test``: final numbers. Same scenario mix, different seed, plus perturbation types
  that never appear in dev (held out), to measure generalisation.

SVG ``<title>``/``<desc>`` and the rendered ``<text>`` caption carry the ground truth of
an image. They are never model input (see the image agent).

Usage: ``python -m vericlaim.eval.generator [--split dev|test|all] [--n N] [--seed S]``
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import random
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .. import config
from . import freeze_slots

log = logging.getLogger(__name__)

GENERATOR_VERSION = "gen-v1"

# --------------------------------------------------------------------------- #
# Contract facts, transcribed from contracts/auto-policy-synthetic.md (C-01..C-05).
# Kept separate from config.py on purpose: the labels must not reuse pipeline settings.
# --------------------------------------------------------------------------- #
CONTRACT_EXCLUDED = {"mechanical_failure"}  # C-02
CONTRACT_REQUIRED_COVER = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}  # C-01
PRODUCTS = {
    "auto-basic": ["third_party_liability"],
    "auto-standard": ["collision_damage"],
    "auto-premium": ["collision_damage", "theft", "glass"],
}
DEDUCTIBLES = [0, 150, 300, 500, 750, 1000]

# Scenario mix (same in dev and test). Weights sum to 1.
SCENARIOS: dict[str, float] = {
    "covered_clean": 0.30,
    "covered_weak_signals": 0.08,
    "missing_estimate": 0.07,
    "missing_photo": 0.05,
    "excluded_mechanical": 0.08,
    "uncovered_peril": 0.05,
    "outside_period": 0.05,
    "fraud_estimate_before_incident": 0.08,
    "fraud_amount_inflated": 0.08,
    "fraud_combined": 0.04,
    "ambiguous_no_visible_damage": 0.06,
    "ambiguous_severity_mismatch": 0.06,
}
FRAUD_SCENARIOS = {"fraud_estimate_before_incident", "fraud_amount_inflated", "fraud_combined"}

# Input-quality perturbations. Held-out types only ever appear in the test split.
SEEN_PERTURBATIONS = ("corrupt_estimate", "blank_photos", "missing_file_listed", "malformed_date")
HELD_OUT_PERTURBATIONS = ("estimate_layout_variant", "estimate_english", "photo_jpeg_noisy", "red_vehicle")
SPLITS = {
    "dev": {"n": 200, "seed_offset": 0, "seen_rate": 0.25, "held_out_rate": 0.0},
    "test": {"n": 300, "seed_offset": 1000, "seen_rate": 0.15, "held_out_rate": 0.25},
    # Final test split, drawn once at code freeze with a new seed (``make freeze``, D-16). Its held-out
    # pool adds the estimate layouts written by Saadblkk (``freeze_slots``), unseen by the team.
    "final": {
        "n": 300,
        "seed_offset": 0,
        "seen_rate": 0.15,
        "held_out_rate": 0.25,
        "held_out": HELD_OUT_PERTURBATIONS + tuple(freeze_slots.SLOTS),
    },
}

# Synthetic image convention: damage is a red marker covering this share of the frame.
DAMAGE_AREA = {"minor": (0.003, 0.004), "moderate": (0.012, 0.035), "severe": (0.08, 0.14)}
AMOUNT_BY_SEVERITY = {"minor": (250, 900), "moderate": (900, 3500), "severe": (3500, 12000)}
# Honest claims: declared/estimate ratio ~ lognormal, clipped. Inflated claims: uniform.
# The two ranges overlap on purpose (1.30-1.45): some cases are genuinely hard.
HONEST_RATIO_SIGMA = 0.10
HONEST_RATIO_RANGE = (0.70, 1.45)
INFLATED_RATIO_RANGE = (1.30, 3.50)

VIEWS = {
    "side": {
        "zones": {
            "portiere avant gauche": (465, 280, 620, 395),
            "portiere arriere gauche": (640, 280, 800, 395),
            "aile avant gauche": (230, 330, 420, 440),
            "aile arriere gauche": (800, 320, 980, 440),
        },
        "caption": "VUE LATERALE",
    },
    "front": {
        "zones": {
            "pare-chocs avant": (330, 430, 870, 500),
            "capot": (380, 300, 820, 400),
            "phare avant gauche": (340, 390, 470, 440),
        },
        "caption": "VUE AVANT",
    },
    "rear": {
        "zones": {
            "pare-chocs arriere": (330, 430, 870, 500),
            "hayon": (400, 260, 800, 420),
        },
        "caption": "VUE ARRIERE",
    },
}
ENGINE_ZONES = [
    "moteur - remplacement de la pompe a eau",
    "boite de vitesses - embrayage",
    "moteur - joint de culasse",
]
BODY_COLOURS = ["#f7f8f9", "#d0d4d8", "#9fb3c8", "#5b6770", "#2e3a46"]
RED_BODY = "#c62828"

DESCRIPTIONS = {
    "minor": [
        "Leger accrochage sur la {zone} lors d'une manoeuvre.",
        "Rayure sur la {zone} constatee apres un stationnement.",
        "Minor scrape on the car while parking, {zone} touched.",
    ],
    "unspecified": [
        "Collision avec un poteau en sortant du parking, {zone} touchee.",
        "Choc avec un autre vehicule a un carrefour, {zone} enfoncee.",
        "Hit by another car at a roundabout, {zone} damaged.",
    ],
    "severe": [
        "Choc important sur la {zone} lors d'une collision sur route.",
        "Dommages majeurs sur la {zone} apres une collision de nuit.",
        "Major damage on the {zone} after a collision on the motorway.",
    ],
}
MECHANICAL_DESCRIPTIONS = [
    "Panne moteur sur autoroute, sans collision.",
    "Engine failure without any collision.",
    "Embrayage casse en circulation, aucun choc.",
]
THEFT_DESCRIPTIONS = ["Vol du vehicule sur un parking public pendant la nuit."]


@dataclass
class Photo:
    """One claimant photo: what it really shows and how it is rendered."""

    name: str
    view: str
    zone: str | None
    damage: str  # none | minor | moderate | severe
    usable: bool = True
    body_colour: str = "#f7f8f9"
    raster: bool = False


@dataclass
class Estimate:
    """The repair estimate as it really is (amount, date, zone) and how it is rendered."""

    amount: int
    date: date
    zone: str
    fmt: str = "txt"  # txt | pdf
    layout: str = "standard"  # standard | variant | english | a freeze_slots name
    readable: bool = True


@dataclass
class Case:
    """Latent scenario of one claim. Labels are derived from it, never from the pipeline."""

    claim_id: str
    policy_id: str
    scenario: str
    incident_type: str
    incident_date: date
    description: str
    declared_severity: str  # minor | unspecified | severe
    declared_amount: int
    declared_at: date
    product: str
    deductible: int
    effective_from: date
    effective_to: date
    estimate: Estimate | None
    photos: list[Photo] = field(default_factory=list)
    inflated: bool = False
    estimate_before_incident: bool = False
    perturbation: str | None = None
    held_out: bool = False
    missing_file_listed: bool = False
    malformed_date: bool = False

    @property
    def coverage(self) -> list[str]:
        return PRODUCTS[self.product]


# --------------------------------------------------------------------------- #
# Sampling
# --------------------------------------------------------------------------- #
def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()), k=1)[0]


def _honest_ratio(rng: random.Random) -> float:
    lo, hi = HONEST_RATIO_RANGE
    return min(hi, max(lo, math.exp(rng.gauss(0.0, HONEST_RATIO_SIGMA))))


def _photos(rng: random.Random, view: str, zone: str, damage: str, colour: str) -> list[Photo]:
    """The photo of the damaged zone, plus 0-2 photos of other views without damage."""
    photos = [Photo(name=f"photo-{view}.svg", view=view, zone=zone, damage=damage, body_colour=colour)]
    for other in rng.sample([v for v in VIEWS if v != view], k=rng.randint(0, 2)):
        photos.append(
            Photo(name=f"photo-{other}.svg", view=other, zone=None, damage="none", body_colour=colour)
        )
    return photos


def sample_case(rng: random.Random, claim_id: str, policy_id: str, scenario: str) -> Case:
    """Draw the latent facts of one claim for a scenario."""
    incident = date(2026, 1, 10) + timedelta(days=rng.randint(0, 320))
    view = rng.choice(list(VIEWS))
    zone = rng.choice(list(VIEWS[view]["zones"]))
    colour = rng.choice(BODY_COLOURS)
    declared_sev = rng.choice(["minor", "unspecified", "severe"])
    image_sev = {
        "minor": "minor",
        "unspecified": rng.choice(["minor", "moderate", "severe"]),
        "severe": "severe",
    }[declared_sev]
    itype = "collision"
    product = rng.choice(["auto-standard", "auto-premium"])
    start = incident - timedelta(days=rng.randint(185, 360))
    declared_at = incident + timedelta(days=rng.randint(0, 7))
    lo, hi = AMOUNT_BY_SEVERITY[image_sev]
    amount = rng.randint(lo, hi)
    est_date = incident + timedelta(days=rng.randint(0, 10))
    est_zone = zone
    ratio = _honest_ratio(rng)
    inflated = before = False
    photos = _photos(rng, view, zone, image_sev, colour)
    has_estimate = True

    if scenario == "covered_weak_signals":
        recent, late = rng.choice([(True, False), (False, True), (True, True)])
        if recent:
            start = incident - timedelta(days=rng.randint(15, 170))
        if late:
            declared_at = incident + timedelta(days=rng.randint(35, 90))
    elif scenario == "missing_estimate":
        has_estimate = False
    elif scenario == "missing_photo":
        photos = []
    elif scenario == "excluded_mechanical":
        itype = "mechanical_failure"
        product = rng.choice(list(PRODUCTS))
        declared_sev = "unspecified"
        photos = []
        amount = rng.randint(800, 4500)
        # Half of them come with a body-work estimate: a minor inconsistency, still C-02.
        est_zone = zone if rng.random() < 0.5 else rng.choice(ENGINE_ZONES)
    elif scenario == "uncovered_peril":
        if rng.random() < 0.6:
            product = "auto-basic"  # collision on a third-party-only policy
        else:
            itype, product, photos, has_estimate = "theft", "auto-standard", [], False
            declared_sev = "unspecified"
    elif scenario == "outside_period":
        if rng.random() < 0.7:  # lapsed policy
            start = incident - timedelta(days=364 + rng.randint(5, 120))
        else:  # policy not started yet
            start = incident + timedelta(days=rng.randint(3, 60))
    elif scenario == "fraud_estimate_before_incident":
        before = True
    elif scenario == "fraud_amount_inflated":
        inflated = True
    elif scenario == "fraud_combined":
        before = inflated = True
        if rng.random() < 0.5:
            declared_sev = "severe"
            photos[0].damage = "moderate"
        if rng.random() < 0.5:
            start = incident - timedelta(days=rng.randint(15, 170))
    elif scenario == "ambiguous_no_visible_damage":
        for p in photos:
            p.damage, p.zone = "none", None
    elif scenario == "ambiguous_severity_mismatch":
        declared_sev = "severe"
        photos[0].damage = rng.choice(["minor", "moderate"])

    if before:
        est_date = incident - timedelta(days=rng.randint(5, 60))
    if inflated:
        ratio = rng.uniform(*INFLATED_RATIO_RANGE)

    if itype == "mechanical_failure":
        description = rng.choice(MECHANICAL_DESCRIPTIONS)
    elif itype == "theft":
        description = rng.choice(THEFT_DESCRIPTIONS)
    else:
        description = rng.choice(DESCRIPTIONS[declared_sev]).format(zone=zone)

    return Case(
        claim_id=claim_id,
        policy_id=policy_id,
        scenario=scenario,
        incident_type=itype,
        incident_date=incident,
        description=description,
        declared_severity=declared_sev,
        declared_amount=round(amount * ratio),
        declared_at=declared_at,
        product=product,
        deductible=rng.choice(DEDUCTIBLES),
        effective_from=start,
        effective_to=start + timedelta(days=364),
        estimate=Estimate(amount=amount, date=est_date, zone=est_zone, fmt=rng.choice(["txt", "pdf"]))
        if has_estimate
        else None,
        photos=photos,
        inflated=inflated,
        estimate_before_incident=before,
    )


def _applicable(case: Case, name: str) -> bool:
    if name in ("corrupt_estimate", "estimate_layout_variant", "estimate_english", *freeze_slots.SLOTS):
        return case.estimate is not None
    if name in ("blank_photos", "photo_jpeg_noisy", "red_vehicle"):
        return bool(case.photos)
    return True


def perturb(rng: random.Random, case: Case, name: str, held_out: bool) -> None:
    """Apply one input-quality perturbation to the latent case (in place)."""
    case.perturbation, case.held_out = name, held_out
    if name == "corrupt_estimate":
        case.estimate.readable = False
    elif name == "blank_photos":
        for p in case.photos:
            p.usable = False
    elif name == "missing_file_listed":
        case.missing_file_listed = True
    elif name == "malformed_date":
        case.malformed_date = True
    elif name == "estimate_layout_variant":
        case.estimate.layout, case.estimate.fmt = "variant", "txt"
    elif name == "estimate_english":
        case.estimate.layout = "english"
    elif name in freeze_slots.SLOTS:
        case.estimate.layout = name
    elif name == "photo_jpeg_noisy":
        for p in case.photos:
            p.raster, p.name = True, p.name.replace(".svg", ".jpg")
    elif name == "red_vehicle":
        for p in case.photos:
            p.body_colour = RED_BODY


# --------------------------------------------------------------------------- #
# Labels (contract precedence applied to the latent facts)
# --------------------------------------------------------------------------- #
def expected_signals(case: Case) -> dict[str, list[str]]:
    """Contradictions that really exist in the case, split into material and minor."""
    usable = [p for p in case.photos if p.usable]
    material = []
    if case.estimate_before_incident:
        material.append("estimate_before_incident")
    if case.inflated:
        material.append("amount_mismatch")
    minor = []
    order = ["none", "minor", "moderate", "severe"]
    if usable and case.declared_severity == "severe":
        worst = max(usable, key=lambda p: order.index(p.damage))
        if worst.damage != "severe":
            minor.append("severity_mismatch")
    if case.incident_type == "collision" and usable and all(p.damage == "none" for p in usable):
        minor.append("declared_damage_not_visible")
    return {"material": sorted(material), "minor": sorted(minor)}


def label(case: Case) -> dict[str, Any]:
    """Expected outcome under the contract, from the latent facts only.

    Precedence: invalid input -> exclusion (C-02) -> uncovered peril / outside period
    (C-01) -> missing evidence (C-03, risk unknown) -> material contradictions (C-04,
    fraud review, never "fraud") -> minor contradictions (human review) -> covered
    (C-01 + C-05, deductible applied).

    Operating rule (docs/DECISIONS.md, safety rule): an incomplete file (an attachment
    listed but absent, unreadable or unusable) is never decided automatically. The
    decision is kept as a proposal and the route becomes human review.
    """
    out: dict[str, Any] = {
        "decision": "undetermined",
        "route": "human_review",
        "required_citations": [],
        "eligible_amount_eur": None,
        "fraud_pattern": case.scenario in FRAUD_SCENARIOS,
        "fraud_risk": None,
        "states": [],
        "signals": None,
        "rule": None,
    }
    if case.malformed_date:
        out.update(states=["invalid_input"], rule="invalid_input")
        return out
    usable = [p for p in case.photos if p.usable]
    has_estimate = case.estimate is not None and case.estimate.readable
    in_period = case.effective_from <= case.incident_date <= case.effective_to
    needed = CONTRACT_REQUIRED_COVER.get(case.incident_type)

    if case.incident_type in CONTRACT_EXCLUDED:
        out.update(decision="not_covered", route="automatic", required_citations=["C-02"], rule="exclusion")
    elif needed not in case.coverage:
        out.update(
            decision="not_covered", route="automatic", required_citations=["C-01"], rule="uncovered_peril"
        )
    elif not in_period:
        out.update(
            decision="not_covered", route="automatic", required_citations=["C-01"], rule="outside_period"
        )
    elif not has_estimate or not usable:
        out.update(required_citations=["C-03"], fraud_risk="unknown", rule="missing_evidence")
    else:
        signals = expected_signals(case)
        out["signals"] = signals
        if signals["material"]:
            out.update(
                route="fraud_review", required_citations=["C-01", "C-04"], rule="material_contradiction"
            )
        elif signals["minor"]:
            out.update(rule="minor_contradiction")
        else:
            out.update(
                decision="covered",
                route="automatic",
                required_citations=["C-01", "C-05"],
                eligible_amount_eur=float(max(case.estimate.amount - case.deductible, 0)),
                rule="covered",
            )
    if case.missing_file_listed:
        out["states"] = ["invalid_input"]
    unusable = any(not p.usable for p in case.photos) or (
        case.estimate is not None and not case.estimate.readable
    )
    if (case.missing_file_listed or unusable) and out["route"] == "automatic":
        out["route"] = "human_review"
    return out


def truth(case: Case) -> dict[str, Any]:
    """Field-level ground truth, used to score each extraction stage."""
    est = case.estimate
    return {
        "incident_date": None if case.malformed_date else case.incident_date.isoformat(),
        "incident_type": case.incident_type,
        "declared_amount": float(case.declared_amount),
        "declared_severity": case.declared_severity,
        "estimate": None
        if est is None
        else {
            "amount_eur": float(est.amount),
            "date": est.date.isoformat(),
            "zone": est.zone,
            "readable": est.readable,
            "format": est.fmt,
            "layout": est.layout,
        },
        "photos": [
            {"file": p.name, "view": p.view, "zone": p.zone, "damage": p.damage, "usable": p.usable}
            for p in case.photos
        ],
    }


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def _car_shapes(view: str, colour: str) -> str:
    stroke = 'stroke="#243746"'
    glass = "#a9c5d6"
    if view == "side":
        return (
            f'<path d="M170 460 L260 300 Q290 250 370 245 L790 245 Q875 250 935 325 L1030 460 Z" '
            f'fill="{colour}" {stroke} stroke-width="12"/>'
            f'<path d="M365 260 L445 260 L445 395 L290 395 L300 325 Q315 270 365 260Z" fill="{glass}" '
            f'{stroke} stroke-width="8"/>'
            f'<path d="M465 260 L620 260 L620 395 L465 395 Z" fill="{glass}" {stroke} stroke-width="8"/>'
            f'<path d="M640 260 L785 260 Q845 265 885 325 L915 395 L640 395 Z" fill="{glass}" {stroke} '
            'stroke-width="8"/>'
            + "".join(
                f'<circle cx="{x}" cy="470" r="72" fill="#243746"/>'
                f'<circle cx="{x}" cy="470" r="34" fill="#d9e1e6"/>'
                for x in (340, 865)
            )
        )
    lights = "#f4d35e" if view == "front" else "#8c99a6"
    return (
        '<rect x="330" y="470" width="90" height="70" rx="12" fill="#243746"/>'
        '<rect x="780" y="470" width="90" height="70" rx="12" fill="#243746"/>'
        f'<path d="M320 500 L320 330 Q330 280 420 250 L780 250 Q870 280 880 330 L880 500 Z" fill="{colour}" '
        f'{stroke} stroke-width="12"/>'
        f'<path d="M420 265 L780 265 L830 340 L370 340 Z" fill="{glass}" {stroke} stroke-width="8"/>'
        f'<rect x="345" y="395" width="110" height="40" rx="8" fill="{lights}" {stroke} stroke-width="6"/>'
        f'<rect x="745" y="395" width="110" height="40" rx="8" fill="{lights}" {stroke} stroke-width="6"/>'
        f'<rect x="330" y="455" width="540" height="40" rx="10" fill="#5b6770" {stroke} stroke-width="6"/>'
    )


def _blob(rng: random.Random, cx: float, cy: float, area: float) -> str:
    """Irregular red damage marker of exactly ``area`` px^2 (shoelace), centred on (cx, cy)."""
    aspect = rng.uniform(1.2, 2.0)
    pts = []
    for k in range(10):
        t = 2 * math.pi * k / 10
        r = rng.uniform(0.85, 1.15)
        pts.append((aspect * r * math.cos(t), r * math.sin(t)))
    unit = abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True))) / 2
    scale = math.sqrt(area / unit)
    coords = " ".join(f"{cx + scale * x:.1f},{cy + scale * y:.1f}" for x, y in pts)
    red = f"#{rng.randint(200, 230):02x}{rng.randint(55, 85):02x}{rng.randint(55, 85):02x}"
    opacity = rng.uniform(0.70, 0.85)
    return (
        f'<polygon points="{coords}" fill="{red}" fill-opacity="{opacity:.2f}" '
        'stroke="#a82222" stroke-width="6" stroke-dasharray="14 10"/>'
    )


def render_svg(rng: random.Random, photo: Photo, width: int = 1200, height: int = 700) -> str:
    """SVG photo. Truth goes in <title>/<desc>/<text>, which are never model input."""
    if not photo.usable:  # blank frame: unusable photo
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 1200 700"><rect width="1200" height="700" fill="#101214"/></svg>\n'
        )
    marks = []
    if photo.damage != "none":
        x0, y0, x1, y1 = VIEWS[photo.view]["zones"][photo.zone]
        area = rng.uniform(*DAMAGE_AREA[photo.damage]) * 1200 * 700
        marks.append(_blob(rng, rng.uniform(x0, x1), rng.uniform(y0, y1), area))
    what = f"dommage {photo.damage} sur {photo.zone}" if photo.damage != "none" else "aucun dommage visible"
    caption = VIEWS[photo.view]["caption"]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 1200 700" '
        'role="img" aria-labelledby="title desc">'
        f'<title id="title">Illustration synthetique - {caption.lower()}</title>'
        f'<desc id="desc">Vehicule fictif, {what}.</desc>'
        '<rect width="1200" height="700" fill="#eef2f5"/>'
        '<rect y="520" width="1200" height="180" fill="#cbd5dc"/>'
        + _car_shapes(photo.view, photo.body_colour)
        + "".join(marks)
        + '<text x="55" y="80" font-family="sans-serif" font-size="34" font-weight="700" fill="#243746">'
        f"DONNEE SYNTHETIQUE - {caption}</text>"
        '<text x="55" y="125" font-family="sans-serif" font-size="24" fill="#425563">'
        f"Zone a analyser : {photo.zone or 'vue generale'}</text></svg>\n"
    )


def _strip_text(svg: str) -> str:
    return re.sub(r"<(title|desc|text)\b[^>]*>.*?</\1>", "", svg, flags=re.DOTALL)


def write_jpeg(svg: str, path: Path, seed: int) -> None:
    """Rasterise an SVG photo without its text, add sensor noise, save as JPEG."""
    import numpy as np
    import pymupdf
    from PIL import Image

    doc = pymupdf.open(stream=_strip_text(svg).encode("utf-8"), filetype="svg")
    pix = doc[0].get_pixmap()
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    noise = np.random.default_rng(seed).normal(0.0, 8.0, arr.shape)
    out = np.clip(arr.astype(float) * 0.92 + noise, 0, 255).astype(np.uint8)
    Image.fromarray(out).save(path, format="JPEG", quality=70)


def _eur(x: int) -> str:
    """French money format with a thousands space, as on many real estimates."""
    return f"{x:,}".replace(",", " ") + ",00 €"


def estimate_lines(case: Case) -> list[str]:
    """Text lines of the repair estimate, in the case's layout."""
    est = case.estimate
    ref = case.claim_id.replace("CLM-", "DEV-")
    parts = round(est.amount * 0.45)
    labour = round(est.amount * 0.35)
    paint = est.amount - parts - labour
    if est.layout in freeze_slots.SLOTS:
        facts = {"ref": ref, "amount": est.amount, "date": est.date, "zone": est.zone}
        return freeze_slots.SLOTS[est.layout](facts | {"parts": parts, "labour": labour, "paint": paint})
    if est.layout == "variant":
        return [
            f"Garage fictif - DEVIS N° {ref}",
            f"Date : {est.date.strftime('%d/%m/%Y')}",
            f"Désignation : {est.zone}",
            f"Pièces ........ {_eur(parts)}",
            f"Main-d'oeuvre . {_eur(labour)}",
            f"Peinture ...... {_eur(paint)}",
            f"TOTAL TTC ..... {_eur(est.amount)}",
        ]
    if est.layout == "english":
        return [
            "SYNTHETIC DOCUMENT - REPAIR ESTIMATE",
            f"Reference: {ref}",
            "Vehicle: fictitious model VC-01",
            f"Damaged area: {est.zone}",
            f"Parts: {parts} EUR",
            f"Labour: {labour} EUR",
            f"Total amount incl. VAT: {est.amount} EUR",
            f"Estimate date: {est.date.isoformat()}",
        ]
    return [
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION",
        f"Reference: {ref}",
        "Vehicule: modele fictif VC-01",
        f"Zone: {est.zone}",
        f"Pieces: {parts} EUR",
        f"Main d'oeuvre: {labour} EUR",
        f"Peinture: {paint} EUR",
        f"Montant total TTC: {est.amount} EUR",
        f"Date du devis: {est.date.isoformat()}",
    ]


def write_pdf(lines: list[str], path: Path) -> None:
    """One-page PDF estimate with fixed metadata, so the bytes are reproducible."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for i, line in enumerate(lines):
        page.insert_text((60, 80 + 20 * i), line, fontsize=11, fontname="helv")
    doc.set_metadata({"producer": GENERATOR_VERSION, "creationDate": "", "modDate": ""})
    doc.save(str(path), no_new_id=True, garbage=3, deflate=True)


def render_case(rng: random.Random, case: Case, out_dir: Path, seed: int) -> list[str | dict[str, str]]:
    """Write the attachments of a case; return their refs relative to ``out_dir``.

    Photos are listed with the view a guided-capture claims app would tag (optional ``view``
    field, D-15); documents and the never-written listed file stay plain paths.
    """
    folder = out_dir / "files" / case.claim_id
    folder.mkdir(parents=True, exist_ok=True)
    refs: list[str | dict[str, str]] = []
    for i, p in enumerate(case.photos):
        svg = render_svg(rng, p)
        if p.raster:
            write_jpeg(svg, folder / p.name, seed + i)
        else:
            (folder / p.name).write_text(svg, encoding="utf-8")
        refs.append({"type": "image", "path": f"files/{case.claim_id}/{p.name}", "view": p.view})
    if case.estimate is not None:
        name = f"repair-estimate.{case.estimate.fmt}"
        path = folder / name
        if not case.estimate.readable:
            path.write_bytes(b"\x00\xff\xfe\x00 corrupted scan \x00\x13")
        elif case.estimate.fmt == "pdf":
            write_pdf(estimate_lines(case), path)
        else:
            path.write_text("\n".join(estimate_lines(case)) + "\n", encoding="utf-8")
        refs.append(f"files/{case.claim_id}/{name}")
    if case.missing_file_listed:
        refs.append(f"files/{case.claim_id}/photo-extra.jpg")  # listed, never written
    return refs


# --------------------------------------------------------------------------- #
# Split generation
# --------------------------------------------------------------------------- #
def generate_split(
    split: str, out_dir: Path, n: int | None = None, seed: int = config.SEED
) -> dict[str, Any]:
    """Generate one split into ``out_dir`` (wiped first). Returns its manifest.

    Args:
        split: ``dev``, ``test`` or ``final`` (code freeze only, through ``freeze.py``).
        out_dir: Target folder (``claims.json``, ``policies.json``, ``labels.json``, files/).
        n: Number of cases (default from ``SPLITS``).
        seed: Base seed; the split's offset is added so dev and test never share draws (the final
            split has offset 0: ``freeze.py`` passes its new seed and refuses the dev/test seeds).
    """
    spec = SPLITS[split]
    n = n or spec["n"]
    split_seed = seed + spec["seed_offset"]
    rng = random.Random(split_seed)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    claims, policies, labels = [], [], []
    tag = split.upper()
    for i in range(1, n + 1):
        case = sample_case(rng, f"CLM-GEN-{tag}-{i:04d}", f"POL-GEN-{tag}-{i:04d}", _pick(rng, SCENARIOS))
        u = rng.random()
        pool: tuple[str, ...] = ()
        held_out = False
        if u < spec["held_out_rate"]:
            pool, held_out = spec.get("held_out", HELD_OUT_PERTURBATIONS), True
        elif u < spec["held_out_rate"] + spec["seen_rate"]:
            pool = SEEN_PERTURBATIONS
        options = [p for p in pool if _applicable(case, p)]
        if options:
            perturb(rng, case, rng.choice(options), held_out)

        refs = render_case(rng, case, out_dir, split_seed * 10_000 + i * 10)
        claims.append(
            {
                "claim_id": case.claim_id,
                "policy_id": case.policy_id,
                "incident": {
                    "date": case.incident_date.strftime("%d/%m/%Y")
                    if case.malformed_date
                    else case.incident_date.isoformat(),
                    "type": case.incident_type,
                    "description": case.description,
                },
                "estimated_amount_eur": case.declared_amount,
                "declared_at": case.declared_at.isoformat(),
                "attachments": refs,
                "reported_by": "policyholder",
            }
        )
        policies.append(
            {
                "policy_id": case.policy_id,
                "product": case.product,
                "effective_from": case.effective_from.isoformat(),
                "effective_to": case.effective_to.isoformat(),
                "coverage": case.coverage,
                "deductible_eur": case.deductible,
            }
        )
        labels.append(
            {
                "claim_id": case.claim_id,
                "split": split,
                "scenario": case.scenario,
                "perturbation": case.perturbation,
                "held_out": case.held_out,
                "expected": label(case),
                "truth": truth(case),
            }
        )

    dump = {"claims.json": claims, "policies.json": policies, "labels.json": labels}
    for name, payload in dump.items():
        (out_dir / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest = {
        "split": split,
        "generator": GENERATOR_VERSION,
        "seed": split_seed,
        "n": n,
        "scenarios": _counts(lb["scenario"] for lb in labels),
        "perturbations": _counts(lb["perturbation"] or "none" for lb in labels),
        "routes": _counts(lb["expected"]["route"] for lb in labels),
        "fraud_patterns": sum(lb["expected"]["fraud_pattern"] for lb in labels),
        "sha256": {
            name: hashlib.sha256((out_dir / name).read_bytes()).hexdigest()[:16] for name in sorted(dump)
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log.info("Generated %s: %d cases in %s", split, n, out_dir)
    return manifest


def _counts(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the dev/test evaluation splits.")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="all")
    parser.add_argument("--n", type=int, default=None, help="cases per split (default per split)")
    parser.add_argument("--seed", type=int, default=config.SEED)
    parser.add_argument("--out", type=Path, default=config.GENERATED_DIR)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for split in ["dev", "test"] if args.split == "all" else [args.split]:
        manifest = generate_split(split, args.out / split, args.n, args.seed)
        log.info(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
