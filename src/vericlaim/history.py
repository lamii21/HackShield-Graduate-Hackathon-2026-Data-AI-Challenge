"""Claim history: fingerprints of the photos of earlier claims.

Clause C-04 asks for a fraud review when the claim contradicts "available history".
One contradiction a machine can check reliably is a photo reused from an earlier
claim. Each photo gets two fingerprints:

- ``pixel_sha``: SHA-256 of the decoded pixels (after the SVG text is removed), so the
  same picture matches even if the file was renamed or its caption rewritten. This is
  the decision criterion: an exact reuse.
- ``dhash``: a 64-bit perceptual difference hash, recorded for audit only. On our
  synthetic images, drawn from shared templates, it cannot separate a re-encoded copy
  from a different photo of the same template (measured in docs/DECISIONS.md, D-12),
  so it never triggers a signal.

The history is the set of claims known to the insurer, ordered by incident date.
A claim is only compared with claims dated strictly earlier, never with itself.
Sources and exclusions are set in ``config.py`` (by default the synthetic dataset,
without ``CLM-DEMO-001``, which is a demonstration copy of ``CLM-SYN-001``).
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import config

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class HistoryImage:
    """One photo of an earlier claim."""

    claim_id: str
    incident_date: date
    ref: str
    pixel_sha: str
    dhash: str


def pixel_sha(img: np.ndarray) -> str:
    """SHA-256 of the decoded RGB pixels and their shape (first 16 hex characters)."""
    h = hashlib.sha256(f"{img.shape}".encode())
    h.update(np.ascontiguousarray(img, dtype=np.uint8).tobytes())
    return h.hexdigest()[:16]


def dhash(img: np.ndarray, size: int = 8) -> str:
    """64-bit perceptual difference hash of an RGB image, as 16 hex characters."""
    from PIL import Image

    gray = Image.fromarray(img).convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = np.asarray(gray, dtype=np.int16)
    bits = (px[:, 1:] > px[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):0{size * size // 4}x}"


def distance(a: str, b: str) -> int:
    """Number of differing bits between two perceptual hashes."""
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _claims(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("History source %s unreadable: %s", path, exc)
        return []
    return data if isinstance(data, list) else [data]


@lru_cache(maxsize=4)
def image_history(sources: tuple[Path, ...] | None = None) -> tuple[HistoryImage, ...]:
    """Fingerprints of every photo of the history sources, ordered by incident date."""
    from .agents.image_agent import load_rgb  # lazy: the image agent imports this module

    entries = []
    for path in sources or tuple(config.HISTORY_SOURCES):
        for claim in _claims(path):
            cid = claim.get("claim_id", "")
            try:
                when = date.fromisoformat(str((claim.get("incident") or {}).get("date")))
            except ValueError:
                continue
            if cid in config.HISTORY_EXCLUDE:
                continue
            for a in claim.get("attachments", []):
                ref = a if isinstance(a, str) else a.get("path", "")
                file = path.parent / ref
                if file.suffix.lower() not in config.SUPPORTED_IMAGE_EXT or not file.is_file():
                    continue
                try:
                    img = load_rgb(file)
                except Exception as exc:  # an unreadable history photo is skipped, never fatal
                    log.warning("History photo %s skipped: %s", file, exc)
                    continue
                entries.append(HistoryImage(cid, when, ref, pixel_sha(img), dhash(img)))
    return tuple(sorted(entries, key=lambda e: (e.incident_date, e.claim_id, e.ref)))


def earlier_reuse(photo_sha: str, claim_id: str, before: date) -> list[HistoryImage]:
    """Photos of claims dated strictly before ``before`` with exactly the same pixels."""
    return [
        e
        for e in image_history()
        if e.claim_id != claim_id and e.incident_date < before and e.pixel_sha == photo_sha
    ]
