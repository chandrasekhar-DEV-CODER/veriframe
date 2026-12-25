from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from veriframe.media import open_video_router as router


def test_pick_best_local_video_model_ranks_by_vram_and_i2v():
    # High VRAM + I2V required -> picks highest rank supporting I2V (LTX-2.5)
    high = router.pick_best_local_video_model(vram_gb=32.0, require_i2v=True)
    assert high is not None
    assert high.model_id == "Lightricks/LTX-2.5"
    assert high.supports_i2v is True

    # 24 GB VRAM with I2V required -> Wan2.2-I2V-A14B
    mid_i2v = router.pick_best_local_video_model(vram_gb=24.0, require_i2v=True)
    assert mid_i2v is not None
    assert mid_i2v.model_id == "Wan-AI/Wan2.2-I2V-A14B"

    # 12 GB VRAM without I2V -> Wan2.1-T2V-1.3B
    entry_t2v = router.pick_best_local_video_model(vram_gb=12.0, require_i2v=False)
    assert entry_t2v is not None
    assert entry_t2v.model_id == "Wan-AI/Wan2.1-T2V-1.3B"

    # 0 GB VRAM -> None
    assert router.pick_best_local_video_model(vram_gb=0.0, require_i2v=False) is None


def test_plan_video_execution_needs_approval_when_api_key_set_but_not_approved(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("VERIFRAME_ALLOW_VIDEO_API", raising=False)

    with patch.object(
        router,
        "detect_device_capability",
        return_value={
            "cuda_available": False,
            "gpu_name": "cpu_or_integrated_gpu",
            "vram_gb": 0.0,
            "system_ram_gb": 16.0,
            "ollama_model": "qwen2.5:3b-instruct",
        },
    ):
        plan = router.plan_video_execution(require_i2v=True)

    assert plan["stage"] == "device_local_fallback"
    assert plan["backend"] == "stock_ken_burns"
    assert plan["has_configured_apis"] is True
    assert plan["needs_api_approval"] is True


def test_plan_video_execution_uses_local_model_when_vram_sufficient(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("VERIFRAME_ALLOW_VIDEO_API", "1")

    with patch.object(
        router,
        "detect_device_capability",
        return_value={
            "cuda_available": True,
            "gpu_name": "NVIDIA RTX Test",
            "vram_gb": 24.0,
            "system_ram_gb": 32.0,
            "ollama_model": "qwen2.5:3b-instruct",
        },
    ):
        plan = router.plan_video_execution(require_i2v=True)

    assert plan["stage"] == "local_open_source"
    assert plan["model_id"] == "Wan-AI/Wan2.2-I2V-A14B"
    assert plan["needs_api_approval"] is False


def test_generate_beat_clip_falls_through_api_chain_to_local_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("VERIFRAME_ALLOW_VIDEO_API", "1")
    monkeypatch.setenv("VERIFRAME_VIDEO_API_MODEL", "primary-video-model")
    monkeypatch.setenv("VERIFRAME_VIDEO_API_FALLBACK_MODEL", "secondary-video-model")

    out_clip = tmp_path / "clip.mp4"
    called_models: list[str] = []

    def fake_invoke_api(spec, prompt, out_path, reference_image=None):
        called_models.append(spec.model_id)
        return None  # simulate API failure on every model in chain

    with (
        patch.object(
            router,
            "detect_device_capability",
            return_value={
                "cuda_available": False,
                "gpu_name": "cpu_or_integrated_gpu",
                "vram_gb": 0.0,
                "system_ram_gb": 16.0,
                "ollama_model": "qwen2.5:3b-instruct",
            },
        ),
        patch.object(router, "_invoke_api_model", side_effect=fake_invoke_api),
    ):
        clip, route = router.generate_beat_clip_with_router(
            prompt="Deep-sea autonomous ROV mapping ocean floor",
            out_path=out_clip,
            reference_image=None,
        )

    assert clip is None
    assert called_models == ["primary-video-model", "secondary-video-model"]
    assert route["stage"] == "device_local_fallback"
    assert route["backend"] == "stock_ken_burns"
    assert len(route["attempts"]) == 2
