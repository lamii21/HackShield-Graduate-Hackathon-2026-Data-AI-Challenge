"""Central configuration: paths, thresholds and backends. No hardcoded values elsewhere."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
SAMPLE_DIR = DATA_DIR / "sample-claim"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"
RESULTS_DIR = ROOT / "results"

# Image agent backend: "heuristic" (no download needed) or "yolo" (VehiDE weights).
IMAGE_BACKEND = os.getenv("VERICLAIM_IMAGE_BACKEND", "heuristic")
YOLO_WEIGHTS = Path(os.getenv("VERICLAIM_YOLO_WEIGHTS", ROOT / "models" / "vehide-yolo.pt"))
MIN_IMAGE_SIDE_PX = 200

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
