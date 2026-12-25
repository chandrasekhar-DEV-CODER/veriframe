from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VideoModelSpec:
    model_id: str
    family: str
    min_vram_gb: float
    supports_i2v: bool
    resolution: str
    backend: str = "diffusers_local"


OPEN_VIDEO_MODELS: list[VideoModelSpec] = [
    VideoModelSpec("Wan-AI/Wan2.2-I2V-A14B", "wan2.2", 24.0, True, "1280x720"),
    VideoModelSpec("Wan-AI/Wan2.2-T2V-A14B", "wan2.2", 24.0, False, "1280x720"),
    VideoModelSpec("tencent/HunyuanVideo", "hunyuan", 20.0, False, "1280x720"),
    VideoModelSpec("Lightricks/LTX-Video", "ltx_video", 12.0, True, "1216x704"),
    VideoModelSpec("Wan-AI/Wan2.2-TI2V-5B", "wan2.2", 12.0, True, "1280x704"),
    VideoModelSpec("genmo/mochi-1-preview", "mochi", 12.0, False, "848x480"),
    VideoModelSpec("THUDM/CogVideoX-5B", "cogvideox", 10.0, False, "720x480"),
    VideoModelSpec("Wan-AI/Wan2.1-T2V-1.3B", "wan2.1", 8.2, False, "832x480"),
]


def detect_gpu_vram_gb() -> tuple[float, str]:
    """Detect available CUDA VRAM in GB. Returns (0.0, 'cpu/igpu') if no discrete GPU."""
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(props.total_memory / (1024 ** 3), 2)
            return vram_gb, props.name
    except Exception:
        pass
    return 0.0, "cpu_or_integrated_gpu"


def select_video_backend(
    prefer_local: bool = True,
    require_i2v: bool = False,
    allow_api_fallback: bool | None = None,
) -> dict[str, Any]:
    """
    Pick the strongest local open-source video model that fits this device's VRAM.
    If local hardware is insufficient, fall back to API (or signal 'needs_api_approval').
    """
    vram_gb, gpu_name = detect_gpu_vram_gb()
    has_api_key = bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip())

    if allow_api_fallback is None:
        allow_api_fallback = os.getenv("VERIFRAME_ALLOW_VIDEO_API", "0").strip() in {"1", "true", "yes"}

    if prefer_local and vram_gb >= 8.2:
        candidates = [
            m for m in OPEN_VIDEO_MODELS
            if m.min_vram_gb <= vram_gb and (not require_i2v or m.supports_i2v)
        ]
        if candidates:
            chosen = candidates[0]
            return {
                "mode": "local_open_source",
                "backend": chosen.backend,
                "model_id": chosen.model_id,
                "family": chosen.family,
                "resolution": chosen.resolution,
                "gpu_name": gpu_name,
                "vram_gb": vram_gb,
                "needs_api_approval": False,
                "reason": f"Selected {chosen.model_id} for {vram_gb} GB VRAM ({gpu_name}).",
            }

    if has_api_key and allow_api_fallback:
        return {
            "mode": "api_fallback",
            "backend": "veo_api",
            "model_id": "veo-3.1-generate-preview",
            "family": "veo",
            "resolution": "1280x720",
            "gpu_name": gpu_name,
            "vram_gb": vram_gb,
            "needs_api_approval": False,
            "reason": f"Local VRAM ({vram_gb} GB) insufficient for open-source video models; using Veo API.",
        }

    return {
        "mode": "needs_api_approval",
        "backend": "stock_ken_burns",
        "model_id": "none_local_insufficient",
        "family": "none",
        "resolution": "1280x720",
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "needs_api_approval": True,
        "has_api_key": has_api_key,
        "available_open_models": [asdict(m) for m in OPEN_VIDEO_MODELS],
        "reason": (
            f"Detected {gpu_name} ({vram_gb} GB VRAM). Minimum for local open-source video models "
            f"(e.g. Wan2.1-T2V-1.3B) is ~8.2 GB VRAM. Set VERIFRAME_ALLOW_VIDEO_API=1 with "
            f"GEMINI_API_KEY to approve Veo API fallback."
        ),
    }


def generate_beat_clip_with_router(
    prompt: str,
    out_path: Path,
    reference_image: Path | None = None,
) -> tuple[Path | None, dict[str, Any]]:
    """Route a single beat clip to the best local open-source model or approved API fallback."""
    route = select_video_backend(prefer_local=True, require_i2v=reference_image is not None)

    if route["mode"] == "api_fallback":
        from veriframe.media.veo_generator import generate_veo_clip
        res = generate_veo_clip(prompt, out_path, reference_image=reference_image)
        return res, route

    if route["mode"] == "local_open_source":
        # Local diffusers runner placeholder hook — downloads/runs chosen open model when CUDA >= 8.2GB
        return None, route

    return None, route
