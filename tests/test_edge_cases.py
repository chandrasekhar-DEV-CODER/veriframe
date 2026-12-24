import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from veriframe.media.vision_filter import is_blocked_by_name_or_text, is_slide_or_ui_frame
from veriframe.media.visual_manifest import VisualManifest
from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script


def test_blocklist_and_edge_strings():
    for bad in [
        "Epi_Info_Training_Series_CDC.png",
        "THE SHAPE OF BITS AND QUBITS.jpg",
        "player_scrubber_bar.png",
        "construction_debris_site.jpg",
        "exhibition_booth_rigging.png",
    ]:
        assert is_blocked_by_name_or_text(bad), f"Expected blocked: {bad}"

    for clean in ["cryostat_lab_01.jpg", "silicon_wafer_cleanroom.png", "amaravati_skyline.jpg"]:
        assert not is_blocked_by_name_or_text(clean), f"Unexpected block: {clean}"


def test_pixel_slide_and_scrubber_detection():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)

        # 1. Flat slide background
        flat_slide = p / "flat_slide.png"
        Image.new("RGB", (640, 360), (20, 60, 140)).save(flat_slide)
        assert is_slide_or_ui_frame(flat_slide)

        # 2. Bottom scrubber bar over varied scene
        scrubber = p / "scrubber.png"
        arr = np.random.default_rng(42).integers(30, 220, size=(360, 640, 3), dtype=np.uint8)
        arr[320:360, :, :] = 25
        arr[338:342, 40:600, :] = 230  # bright timeline bar
        arr[330:350, 220:228, :] = [255, 50, 50]  # playhead marker
        Image.fromarray(arr).save(scrubber)
        assert is_slide_or_ui_frame(scrubber)

        # 3. Corrupted image should fail safely without crashing
        corrupt = p / "corrupt.jpg"
        corrupt.write_bytes(b"not-a-valid-image-bytes")
        assert isinstance(is_slide_or_ui_frame(corrupt), bool)


def test_visual_manifest_cooldown_and_edge_pools():
    with tempfile.TemporaryDirectory() as tmp:
        m_path = Path(tmp) / "used_visual_manifest.json"
        manifest = VisualManifest(m_path)

        assert manifest.pick_next([], 0) is None

        imgs = [Path(tmp) / f"img_{i:02d}.jpg" for i in range(12)]
        picks = [manifest.pick_next(imgs, cut_idx, is_video=False, cooldown=6).name for cut_idx in range(60)]
        assert len(picks) == 60
        assert len(set(picks[:12])) == 12  # first 12 cuts use distinct images

        manifest.save()
        saved = json.loads(m_path.read_text(encoding="utf-8"))
        assert saved["unique_images_used"] == 12


def test_scriptwriter_schema_and_no_leaks():
    empty_dossier = {
        "topic": "Edge Case Topic Validation",
        "summary": "",
        "key_facts": [],
        "articles": [],
    }
    res = write_deep_documentary_script(empty_dossier, run_nonce="edge-test-001")
    assert isinstance(res, dict)
    beats = res.get("script_beats") or res.get("beats") or []
    assert len(beats) >= 1
    forbidden = ("http://", "https://", "research_dossier", "run_nonce", "rss")
    for b in beats:
        spoken = (b.get("spoken") or "").lower()
        assert spoken.strip(), "Beat spoken narration should not be empty"
        for tok in forbidden:
            assert tok not in spoken, f"Leaked token '{tok}' in narration: {spoken}"


if __name__ == "__main__":
    test_blocklist_and_edge_strings()
    test_pixel_slide_and_scrubber_detection()
    test_visual_manifest_cooldown_and_edge_pools()
    test_scriptwriter_schema_and_no_leaks()
    print("All edge-case checks passed.")
