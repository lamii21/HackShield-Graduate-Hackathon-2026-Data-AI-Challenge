"""Image agent: SVG text never reaches the detector; unreadable images give a named state."""

from pathlib import Path

import numpy as np
import pymupdf

from vericlaim.agents import image_agent
from vericlaim.schemas import Attachment, ErrorState

CAR = (
    '<rect width="1200" height="700" fill="#eef2f5"/>'
    '<rect x="300" y="250" width="600" height="250" rx="40" fill="#d0d4d8" '
    'stroke="#243746" stroke-width="10"/>'
)
RED_CAPTION = (
    "<title>Dommage grave sur la portiere</title><desc>zone rouge</desc>"
    '<text x="60" y="160" font-size="140" font-weight="700" fill="#e02020">'
    "DOMMAGE<tspan> GRAVE</tspan></text>"
    '<text x="60" y="650" font-size="40" fill="#e02020"/>'
)


def _svg(body: str) -> str:
    head = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700">'
    return f"{head}{body}</svg>"


def _raster_unstripped(path: Path) -> np.ndarray:
    pix = pymupdf.open(str(path))[0].get_pixmap()
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]


def test_strip_removes_every_text_element_and_keeps_shapes():
    out = image_agent.strip_svg_text(_svg(CAR + RED_CAPTION).encode()).decode()
    for tag in ("<title", "<desc", "<text", "<tspan", "DOMMAGE", "zone rouge"):
        assert tag not in out
    assert out.count("<rect") == 2
    assert out.startswith("<svg") and 'xmlns="http://www.w3.org/2000/svg"' in out


def test_red_caption_is_not_seen_as_damage(tmp_path):
    path = tmp_path / "caption-only.svg"
    path.write_text(_svg(CAR + RED_CAPTION), encoding="utf-8")
    detector = image_agent.HeuristicDetector()
    # Without stripping, the red caption alone would be detected as damage.
    assert detector.detect(_raster_unstripped(path))
    assert detector.detect(image_agent.load_rgb(path)) == []


def test_real_damage_is_still_detected_after_stripping(tmp_path):
    path = tmp_path / "damage.svg"
    marker = '<rect x="450" y="300" width="200" height="120" fill="#dc4b4b" fill-opacity=".8"/>'
    path.write_text(_svg(CAR + marker + RED_CAPTION), encoding="utf-8")
    dets = image_agent.HeuristicDetector().detect(image_agent.load_rgb(path))
    assert dets and dets[0].bbox[1] > 0.35  # the box starts at the marker, not at the caption


def test_malformed_svg_gives_low_quality_state(tmp_path):
    path = tmp_path / "broken.svg"
    path.write_text("<svg><rect></svg", encoding="utf-8")
    res = image_agent._analyse(
        Attachment(kind="image", path=path, ref="broken.svg"), "broken", image_agent.HeuristicDetector()
    )
    assert not res.evidences
    assert [e.state for e in res.errors] == [ErrorState.LOW_QUALITY]


def test_exif_orientation_is_applied(tmp_path):
    """A photo stored sideways with an EXIF orientation tag reaches the detector upright."""
    from PIL import Image

    stored = Image.new("RGB", (40, 20), (200, 200, 200))
    exif = stored.getexif()
    exif[0x0112] = 6  # stored rotated: display needs a 90 degree turn
    path = tmp_path / "phone.jpg"
    stored.save(path, exif=exif)
    assert image_agent.load_rgb(path).shape[:2] == (40, 20)
