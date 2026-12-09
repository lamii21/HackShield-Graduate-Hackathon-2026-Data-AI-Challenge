"""Evidence id helpers shared by the specialist agents.

Ids follow ``ev-<source>-<subject>[-<field>]`` and only use ``[a-z0-9-]``, as the
official EvidenceStore schema requires. Components never parse them: they look
evidence up by ``attributes["field"]``.
"""

from __future__ import annotations

from pathlib import Path


def slug(path: Path) -> str:
    """Lowercase file stem with every non-alphanumeric character replaced by a dash."""
    text = "".join(c if c.isalnum() else "-" for c in path.stem.lower())
    return "-".join(part for part in text.split("-") if part) or "file"


def unique_slugs(paths: list[Path]) -> list[str]:
    """Slugs for several files, suffixed with their position when two files share a slug."""
    base = [slug(p) for p in paths]
    return [s if base.count(s) == 1 else f"{s}-{i}" for i, s in enumerate(base, start=1)]
