"""Vehicle zones named in free text (claim description, estimate) and in declared photo views.

A text maps to a *set* of zones, because many parts sit between two views: the front left wing
is seen on the front and on the side. Words that do not tell the zone on their own (a bumper is
at the front or at the rear) map to nothing; the position word next to them decides.

Photo views are never inferred from pixels or file names: they come only from the optional
``view`` field of an image attachment, as declared by the claimant or a claims app (see D-15).
"""

from __future__ import annotations

import re

VIEWS = ("front", "rear", "side")

ZONE_WORDS: dict[str, tuple[str, ...]] = {
    "front": ("avant", "front", "capot", "hood", "bonnet", "phare", "headlight", "calandre", "grille"),
    "rear": ("arriere", "arrière", "rear", "coffre", "trunk", "boot", "hayon", "tailgate", "feu arriere"),
    "side": ("lateral", "latéral", "side", "portiere", "portière", "door", "aile", "wing", "fender", "flanc"),
    "engine": ("engine", "moteur", "mechanical", "mécanique", "mecanique", "boite de vitesses", "embrayage"),
}

# Synonyms accepted for the declared ``view`` of a photo (normalised by intake).
VIEW_SYNONYMS: dict[str, str] = {
    "front": "front",
    "avant": "front",
    "rear": "rear",
    "back": "rear",
    "arriere": "rear",
    "arrière": "rear",
    "side": "side",
    "left": "side",
    "right": "side",
    "lateral": "side",
    "latéral": "side",
    "gauche": "side",
    "droite": "side",
    "cote": "side",
    "côté": "side",
}


def zones_in(text: str) -> set[str]:
    """Every zone named in ``text`` (``front``, ``rear``, ``side``, ``engine``)."""
    low = text.lower()
    return {
        zone for zone, words in ZONE_WORDS.items() if any(re.search(rf"\b{re.escape(w)}", low) for w in words)
    }


def normalise_view(value: object) -> str | None:
    """A declared photo view as ``front``, ``rear`` or ``side``; None if absent or unknown."""
    if not isinstance(value, str):
        return None
    return VIEW_SYNONYMS.get(value.strip().lower())
