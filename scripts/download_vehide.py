"""Download VehiDE (Kaggle, Apache 2.0), pinned to dataset version 1, with kagglehub.

The data goes into the local kagglehub cache, outside the repository. If it is
already there, kagglehub returns the cached path without downloading again.

Requirements: ``pip install -r requirements-vision.txt`` and a Kaggle account.
kagglehub reads the credentials from ``~/.kaggle/kaggle.json`` or from the
``KAGGLE_USERNAME`` / ``KAGGLE_KEY`` environment variables. Credentials and images
must never be committed.

Usage:
    python scripts/download_vehide.py
Then put the printed path in ``.env`` as ``VEHIDE_DIR=<path>``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vericlaim import config  # noqa: E402


def main() -> None:
    """Download (or reuse) the pinned dataset version and print its local path."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        import kagglehub
    except ImportError:
        raise SystemExit("kagglehub is missing: pip install -r requirements-vision.txt") from None

    handle = f"{config.VEHIDE_HANDLE}/versions/{config.VEHIDE_VERSION}"
    logging.info("Downloading %s (about 2.35 GB, reused if cached)", handle)
    path = Path(kagglehub.dataset_download(handle))
    images = sum(1 for p in path.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    annotations = sorted(p.name for p in path.rglob("*.json"))
    logging.info("%d images, annotation files: %s", images, annotations)
    print(f"\nVEHIDE_DIR={path.as_posix()}")
    print("Add the line above to your local .env (never committed).")


if __name__ == "__main__":
    main()
