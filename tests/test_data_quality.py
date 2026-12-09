"""Data-quality report on small generated splits and a fake VehiDE report."""

import json

from vericlaim import config
from vericlaim.eval import data_quality, generator


def test_report_on_small_splits(tmp_path, monkeypatch):
    for split in ("dev", "test"):
        generator.generate_split(split, tmp_path / "generated" / split, n=12)
    vision = tmp_path / "vision"
    vision.mkdir()
    fake = {
        "annotation_files": {"train": "0Train_via_annos.json", "test": "0Val_via_annos.json"},
        "split_policy": "official val = test",
        "classes": ["dent", "scratch"],
        "regions_skipped": {"official_train": 1, "official_val": 0},
        "filenames_in_both_official_splits": 0,
        "exif": {"rotated_annotated_images": 2, "box_fit_votes": {"displayed": 2}, "frame": "displayed"},
        "splits": {
            name: {
                "images": 10,
                "boxes": 20,
                "images_without_boxes": 0,
                "images_missing": 0,
                "images_removed_as_test_duplicates": 1 if name == "train" else 0,
                "boxes_clipped": 0,
                "per_class": {"dent": 12, "scratch": 8},
            }
            for name in ("train", "val", "test")
        },
    }
    (vision / "vehide_dataset.json").write_text(json.dumps(fake), encoding="utf-8")
    monkeypatch.setattr(config, "GENERATED_DIR", tmp_path / "generated")
    monkeypatch.setattr(config, "VISION_RESULTS_DIR", vision)

    report = data_quality.build()
    assert report["official"]["claims"] == 4 and not report["official"]["attachments_absent_on_disk"]
    assert report["dev"]["claims"] == 12 and sum(report["test"]["routes"].values()) == 12
    leak = report["leakage_dev_test"]
    assert leak["shared_claim_ids"] == 0 and leak["shared_policy_ids"] == 0
    assert leak["byte_identical_attachments"] == leak["byte_identical_attachments_all_uninformative"]
    assert not any(k.startswith("_") for section in report.values() if section for k in section)
    json.dumps(report)  # serialisable

    md = data_quality.to_markdown(report)
    for heading in ("## Jeu synthétique officiel", "## Split généré `dev`", "## Fuites entre dev et test"):
        assert heading in md
    assert "| dent | 12 | 12 | 12 |" in md and "displayed" in md


def test_vehide_pending_without_import(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "GENERATED_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "VISION_RESULTS_DIR", tmp_path / "none")
    md = data_quality.to_markdown(data_quality.build())
    assert "En attente de l'import" in md and "## Fuites" not in md
