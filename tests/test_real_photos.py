"""Real-photo demo: claims built from VehiDE samples, run through the whole pipeline."""

import json

import pytest
from PIL import Image

from vericlaim import config
from vericlaim.eval import real_photos


def _fake_samples(root):
    (root / "images").mkdir(parents=True)
    (root / "labels").mkdir()
    for name, boxes in (("a.jpg", "0 0.5 0.5 0.2 0.2\n"), ("b.jpg", "")):
        Image.new("RGB", (64, 48), (90, 90, 90)).save(root / "images" / name)
        (root / "labels" / f"{name[:-4]}.txt").write_text(boxes, encoding="utf-8")
    return root


def test_no_samples_gives_an_empty_list(tmp_path):
    assert real_photos.list_samples(tmp_path) == []
    with pytest.raises(FileNotFoundError):
        real_photos.run(tmp_path, out=tmp_path / "x.json")


def test_demo_claims_replace_only_the_photo(tmp_path):
    samples = real_photos.list_samples(_fake_samples(tmp_path / "s"))
    claims = real_photos.demo_claims(samples)
    assert list(claims) == ["CLM-REAL-01", "CLM-REAL-02"]
    att = claims["CLM-REAL-01"]["attachments"]
    assert att[-1].endswith("a.jpg")
    assert not any(str(a).endswith(".svg") for a in att)  # the synthetic photo is gone
    assert any("estimate" in str(a) for a in att)  # form, policy and estimate are kept
    assert real_photos.ground_truth(samples[0], ["dent"]) == ["dent"]
    assert real_photos.ground_truth(samples[1]) == []


def test_run_writes_a_report_with_the_heuristic_backend(tmp_path):
    out = tmp_path / "demo.json"
    before = config.IMAGE_BACKEND
    report = real_photos.run(_fake_samples(tmp_path / "s"), backend="heuristic", out=out)
    assert report["n"] == 2 and report["backend_used"] == "heuristic-colour-v1"
    assert report["damaged_in_truth"] == 1
    assert sum(report["routes"].values()) == 2
    assert json.loads(out.read_text(encoding="utf-8"))["cases"][0]["image"] == "a.jpg"
    assert config.IMAGE_BACKEND == before  # the global backend is restored after the run


@pytest.mark.skipif(
    not real_photos.list_samples() or not config.YOLO_ONNX.is_file(),
    reason="VehiDE samples or ONNX model not imported (scripts/import_kaggle_outputs.py)",
)
def test_real_samples_run_with_the_onnx_model(tmp_path):
    report = real_photos.run(backend="onnx", out=tmp_path / "demo.json")
    assert report["backend_used"] == "yolo-vehide-onnx"
    assert report["n"] == len(real_photos.list_samples())
    assert all(c["decision"] in {"covered", "not_covered", "undetermined"} for c in report["cases"])


def test_class_names_read_from_the_onnx_block(tmp_path):
    f = tmp_path / "m.json"
    f.write_text(json.dumps({"onnx": {"classes": ["a", "b"]}}), encoding="utf-8")
    assert real_photos.class_names(f) == ["a", "b"]
    f.write_text(json.dumps({"classes": ["c"]}), encoding="utf-8")
    assert real_photos.class_names(f) == ["c"]
    assert real_photos.class_names(tmp_path / "missing.json") is None
