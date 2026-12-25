import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from veriframe.media.vision_filter import is_blocked_by_name_or_text, is_slide_or_ui_frame
from veriframe.media.visual_manifest import VisualManifest
from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script


def test_visual_manifest_1000_cuts():
    with tempfile.TemporaryDirectory() as tmp:
        for pool_size, cooldown in [(1, 10), (3, 10), (8, 6), (25, 10)]:
            m_path = Path(tmp) / f"manifest_{pool_size}.json"
            manifest = VisualManifest(m_path)
            pool = [Path(tmp) / f"asset_{i:02d}.jpg" for i in range(pool_size)]
            picks = [manifest.pick_next(pool, idx, is_video=False, cooldown=cooldown) for idx in range(1000)]
            assert all(p is not None for p in picks)
            manifest.save()
            data = json.loads(m_path.read_text(encoding="utf-8"))
            assert data["unique_images_used"] == pool_size


def test_blocklist_word_boundaries_stress():
    should_block = [
        "epi_info_training.png",
        "CDC_slide_01.jpg",
        "shape_of_bits_and_qubits.png",
        "player_scrubber_ui.png",
        "icon_overlay.png",
        "debris_pile.jpg",
        "exhibition_booth_rigging.mp4",
    ]
    should_allow = [
        "silicon_wafer_dholera.jpg",
        "cryostat_quantum_lab.png",
        "semiconductor_cleanroom.jpg",
        "amaravati_drone_shot.mp4",
    ]
    for name in should_block:
        assert is_blocked_by_name_or_text(name), f"Should block: {name}"
    for name in should_allow:
        assert not is_blocked_by_name_or_text(name), f"False positive: {name}"


def test_corrupt_and_extreme_images():
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)

        # 0-byte file
        zero = p / "zero.jpg"
        zero.write_bytes(b"")
        assert isinstance(is_slide_or_ui_frame(zero), bool)

        # Tiny 4x4 image
        tiny = p / "tiny.png"
        Image.new("RGB", (4, 4), (10, 20, 30)).save(tiny)
        assert isinstance(is_slide_or_ui_frame(tiny), bool)

        # Extreme ultrawide 1200x60 banner
        wide = p / "wide.png"
        Image.new("RGB", (1200, 60), (240, 240, 240)).save(wide)
        assert is_slide_or_ui_frame(wide)

        # High-noise textured scene (should not crash)
        noisy = p / "noisy.jpg"
        arr = np.random.default_rng(7).integers(0, 255, size=(720, 1280, 3), dtype=np.uint8)
        Image.fromarray(arr).save(noisy)
        assert not is_slide_or_ui_frame(noisy)


def test_scriptwriter_fault_and_unicode_dossiers():
    cases = [
        {"topic": "", "summary": "", "key_facts": [], "articles": []},
        {"topic": "Dholera Semiconductor Fab", "summary": "Tata-PSMC ₹91,000 crore fab", "key_facts": ["Dholera Gujarat"], "articles": []},
        {"topic": "ఆంధ్రప్రదేశ్ క్వాంటం వ్యాలీ", "summary": "", "key_facts": [], "articles": []},
    ]
    forbidden = ("http://", "https://", "research_dossier", "run_nonce")
    for idx, dossier in enumerate(cases):
        res = write_deep_documentary_script(dossier, run_nonce=f"stress-{idx}")
        beats = res.get("script_beats") or res.get("beats") or []
        assert len(beats) >= 1
        for b in beats:
            spoken = str(b.get("spoken") or "").strip()
            assert spoken, f"Empty beat on case {idx}"
            for tok in forbidden:
                assert tok not in spoken.lower(), f"Leak '{tok}' on case {idx}"


if __name__ == "__main__":
    test_visual_manifest_1000_cuts()
    test_blocklist_word_boundaries_stress()
    test_corrupt_and_extreme_images()
    test_scriptwriter_fault_and_unicode_dossiers()
    print("Stress matrix passed (1000-cut manifests, boundaries, corrupt/extreme images, unicode/empty dossiers).")
