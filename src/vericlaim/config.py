"""Central configuration: paths, thresholds and backends. No hardcoded values elsewhere.

Values can be overridden by environment variables, or by a local ``.env`` file at the
repository root (never committed, see ``.env.example``). Real environment variables win.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Load ``KEY=VALUE`` lines from a local .env file without overriding the environment.

    Args:
        path: Location of the .env file. Nothing happens if it does not exist.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
SAMPLE_DIR = DATA_DIR / "sample-claim"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"
RESULTS_DIR = ROOT / "results"
MODELS_DIR = ROOT / "models"  # gitignored

SEED = 42

# Image agent backend: "heuristic" (no download needed) or "yolo" (VehiDE weights).
IMAGE_BACKEND = os.getenv("VERICLAIM_IMAGE_BACKEND") or "heuristic"
YOLO_WEIGHTS = Path(os.getenv("VERICLAIM_YOLO_WEIGHTS") or MODELS_DIR / "vehide-yolo.pt")
MIN_IMAGE_SIDE_PX = 200

# VehiDE (Kaggle, Apache 2.0): images stay outside Git, in the kagglehub cache or data/vehide/.
VEHIDE_HANDLE = "hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection"
VEHIDE_VERSION = 1
VEHIDE_DIR = Path(os.getenv("VEHIDE_DIR") or DATA_DIR / "vehide")
VEHIDE_YOLO_DIR = Path(os.getenv("VEHIDE_YOLO_DIR") or DATA_DIR / "processed" / "vehide-yolo")
# Official val annotations = held-out test split. Validation is carved out of official train.
VEHIDE_VAL_FRACTION = 0.10
VISION_RESULTS_DIR = RESULTS_DIR / "vision"

# YOLO training defaults (overridable from the command line). Time-boxed: `time` wins over epochs.
YOLO_BASE_MODEL = "yolo11s.pt"
YOLO_IMGSZ = 640
YOLO_TRAIN_HOURS = 2.0
YOLO_MAX_EPOCHS = 100
YOLO_BATCH = 16
YOLO_PATIENCE = 20
YOLO_WORKERS = 4

# Fraud score thresholds (tune on the dev split only).
FRAUD_LOW_MAX = 0.30
FRAUD_HIGH_MIN = 0.60

# Fraud signal parameters.
AMOUNT_MISMATCH_RATIO = 1.5
NEW_POLICY_DAYS = 180
LATE_REPORT_DAYS = 30

# Arbiter: below this confidence on a key evidence, route to a human.
MIN_KEY_EVIDENCE_CONFIDENCE = 0.6

# Incident type -> coverage needed. Types listed in EXCLUDED_TYPES are excluded (C-02).
COVERAGE_FOR_INCIDENT = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
}
EXCLUDED_TYPES = {"mechanical_failure"}

SUPPORTED_IMAGE_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_DOC_EXT = {".pdf", ".txt"}
SUPPORTED_AUDIO_EXT = {".wav", ".mp3", ".m4a"}
