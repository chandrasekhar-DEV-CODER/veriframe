from __future__ import annotations

import ctypes
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LocalVideoModelSpec:
    model_id: str
    family: str
    min_vram_gb: float
    supports_i2v: bool
    resolution: str
    quality_rank: int
    notes: str
    backend: str = "diffusers_local"


@dataclass(frozen=True)
class ApiVideoModelSpec:
    provider: str
    model_id: str
    family: str
    env_key: str
    resolution: str
    priority: int


LOCAL_VIDEO_MODELS: list[LocalVideoModelSpec] = [
    LocalVideoModelSpec(
        model_id="Lightricks/LTX-2.5",
        family="ltx",
        min_vram_gb=32.0,
        supports_i2v=True,
        resolution="1280x720",
        quality_rank=1,
        notes="22B model; 32GB+ VRAM (FP8) / 80GB+ recommended.",
    ),
    LocalVideoModelSpec(
        model_id="Wan-AI/Wan2.2-I2V-A14B",
        family="wan2.2",
        min_vram_gb=24.0,
        supports_i2v=True,
        resolution="1280x720",
        quality_rank=2,
        notes="27B MoE (14B active); 24GB+ with quant/offload, 80GB for full 720p.",
    ),
    LocalVideoModelSpec(
        model_id="tencent/HunyuanVideo-1.5",
        family="hunyuan",
        min_vram_gb=16.0,
        supports_i2v=True,
        resolution="1280x720",
        quality_rank=3,
        notes="8.3B model; ~14-16GB+ with offloading, higher without offload.",
    ),
    LocalVideoModelSpec(
        model_id="Wan-AI/Wan2.2-TI2V-5B",
        family="wan2.2",
        min_vram_gb=16.0,
        supports_i2v=True,
        resolution="1280x704",
        quality_rank=4,
        notes="5B hybrid T2V/I2V variant.",
    ),
    LocalVideoModelSpec(
        model_id="THUDM/CogVideoX-1.5-5B",
        family="cogvideox",
        min_vram_gb=16.0,
        supports_i2v=True,
        resolution="1280x768",
        quality_rank=5,
        notes="5B video model; 16GB+ with 8-bit/offload, 24GB+ for 720p/768p.",
    ),
    LocalVideoModelSpec(
        model_id="genmo/mochi-1-preview",
        family="mochi",
        min_vram_gb=16.0,
        supports_i2v=False,
        resolution="848x480",
        quality_rank=6,
        notes="10B AsymmDiT T2V model; needs aggressive optimization/quantization below 24GB.",
    ),
    LocalVideoModelSpec(
        model_id="Wan-AI/Wan2.1-T2V-1.3B",
        family="wan2.1",
        min_vram_gb=12.0,
        supports_i2v=False,
        resolution="832x480",
        quality_rank=7,
        notes="Compact open T2V baseline; verify VRAM headroom before running.",
    ),
]


def _detect_system_ram_gb() -> float:
    if os.name == "nt":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024 ** 3), 2)
        except Exception:
            pass

    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if isinstance(pages, int) and isinstance(page_size, int) and pages > 0 and page_size > 0:
            return round((pages * page_size) / (1024 ** 3), 2)
    except Exception:
        pass

    return 0.0


def detect_device_capability() -> dict[str, Any]:
    vram_gb = 0.0
    gpu_name = "cpu_or_integrated_gpu"
    cuda_available = False

    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            cuda_available = True
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(props.total_memory / (1024 ** 3), 2)
            gpu_name = props.name
    except Exception:
        pass

    ram_gb = _detect_system_ram_gb()

    return {
        "cuda_available": cuda_available,
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "system_ram_gb": ram_gb,
        "ollama_model": os.getenv("VERIFRAME_OLLAMA_MODEL", "qwen2.5:3b-instruct").strip(),
    }


def pick_best_local_video_model(
    vram_gb: float,
    require_i2v: bool = False,
) -> LocalVideoModelSpec | None:
    eligible = [
        m for m in LOCAL_VIDEO_MODELS
        if m.min_vram_gb <= vram_gb and (not require_i2v or m.supports_i2v)
    ]
    if not eligible:
        return None
    eligible.sort(key=lambda m: (m.quality_rank, -m.min_vram_gb))
    return eligible[0]


def get_configured_api_chain() -> list[ApiVideoModelSpec]:
    primary_model = os.getenv("VERIFRAME_VIDEO_API_MODEL", "gemini-omni-1.2-flash").strip() or "gemini-omni-1.2-flash"
    fallback_model = os.getenv("VERIFRAME_VIDEO_API_FALLBACK_MODEL", "").strip()

    chain = [
        ApiVideoModelSpec(
            provider="gemini_api",
            model_id=primary_model,
            family="gemini_video",
            env_key="GEMINI_API_KEY",
            resolution="1280x720",
            priority=1,
        )
    ]
    if fallback_model and fallback_model != primary_model:
        chain.append(
            ApiVideoModelSpec(
                provider="gemini_api",
                model_id=fallback_model,
                family="gemini_video",
                env_key="GEMINI_API_KEY",
                resolution="1280x720",
                priority=2,
            )
        )

    chain.sort(key=lambda a: a.priority)
    configured: list[ApiVideoModelSpec] = []
    for api in chain:
        has_key = bool(os.getenv(api.env_key, "").strip() or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip())
        if has_key:
            configured.append(api)
    return configured


def is_video_api_approved(explicit_override: bool | None = None) -> bool:
    if explicit_override is not None:
        return bool(explicit_override)
    return os.getenv("VERIFRAME_ALLOW_VIDEO_API", "0").strip().lower() in {"1", "true", "yes"}


def plan_video_execution(
    require_i2v: bool = False,
    allow_api: bool | None = None,
) -> dict[str, Any]:
    dev = detect_device_capability()
    vram_gb = float(dev["vram_gb"])
    api_approved = is_video_api_approved(allow_api)

    local_model = pick_best_local_video_model(vram_gb=vram_gb, require_i2v=require_i2v)
    api_chain = get_configured_api_chain()

    if local_model is not None:
        return {
            "stage": "local_open_source",
            "backend": local_model.backend,
            "model_id": local_model.model_id,
            "family": local_model.family,
            "resolution": local_model.resolution,
            "api_chain": [asdict(a) for a in api_chain],
            "needs_api_approval": False,
            "device": dev,
            "reason": f"Device VRAM ({vram_gb} GB) fits {local_model.model_id}.",
        }

    if api_chain and api_approved:
        primary = api_chain[0]
        return {
            "stage": "api_chain",
            "backend": primary.provider,
            "model_id": primary.model_id,
            "family": primary.family,
            "resolution": primary.resolution,
            "api_chain": [asdict(a) for a in api_chain],
            "needs_api_approval": False,
            "device": dev,
            "reason": (
                f"Local VRAM ({vram_gb} GB) insufficient for local video models; "
                f"routing to API chain starting with {primary.model_id}."
            ),
        }

    local_fallback_backend = "stock_ken_burns"
    return {
        "stage": "device_local_fallback",
        "backend": local_fallback_backend,
        "model_id": dev["ollama_model"] if dev["system_ram_gb"] >= 8.0 else "none",
        "family": "local_fallback",
        "resolution": "1280x720",
        "api_chain": [asdict(a) for a in api_chain],
        "has_configured_apis": bool(api_chain),
        "needs_api_approval": bool(api_chain) and not api_approved,
        "device": dev,
        "reason": (
            f"Local VRAM ({vram_gb} GB) below minimum open-source video model floor and API video "
            f"{'not approved (set VERIFRAME_ALLOW_VIDEO_API=1)' if api_chain and not api_approved else 'unconfigured'}; "
            f"using device-calibrated local fallback ({local_fallback_backend})."
        ),
    }


def _invoke_local_diffusers_model(
    model_id: str,
    prompt: str,
    out_path: Path,
    reference_image: Path | None = None,
) -> Path | None:
    _ = (model_id, prompt, out_path, reference_image)
    return None


def _invoke_api_model(
    api_spec: ApiVideoModelSpec,
    prompt: str,
    out_path: Path,
    reference_image: Path | None = None,
) -> Path | None:
    from veriframe.media.veo_generator import generate_veo_clip

    return generate_veo_clip(
        prompt,
        out_path,
        reference_image=reference_image,
        model=api_spec.model_id,
    )


def generate_beat_clip_with_router(
    prompt: str,
    out_path: Path,
    reference_image: Path | None = None,
    allow_api: bool | None = None,
) -> tuple[Path | None, dict[str, Any]]:
    api_approved = is_video_api_approved(allow_api)
    plan = plan_video_execution(require_i2v=reference_image is not None, allow_api=api_approved)
    attempts: list[dict[str, Any]] = []

    if plan["stage"] == "local_open_source":
        clip = _invoke_local_diffusers_model(
            model_id=plan["model_id"],
            prompt=prompt,
            out_path=out_path,
            reference_image=reference_image,
        )
        attempts.append({"mode": "local_open_source", "model_id": plan["model_id"], "ok": bool(clip)})
        if clip and Path(clip).exists():
            plan["attempts"] = attempts
            return Path(clip), plan

    if api_approved:
        for raw_api in plan.get("api_chain", []):
            spec = ApiVideoModelSpec(**raw_api)
            try:
                clip = _invoke_api_model(spec, prompt=prompt, out_path=out_path, reference_image=reference_image)
            except Exception as exc:
                attempts.append({
                    "mode": "api_chain",
                    "provider": spec.provider,
                    "model_id": spec.model_id,
                    "ok": False,
                    "error": str(exc),
                })
                continue

            ok = bool(clip and Path(clip).exists())
            attempts.append({
                "mode": "api_chain",
                "provider": spec.provider,
                "model_id": spec.model_id,
                "ok": ok,
            })
            if ok:
                plan["stage"] = "api_chain"
                plan["backend"] = spec.provider
                plan["model_id"] = spec.model_id
                plan["family"] = spec.family
                plan["attempts"] = attempts
                return Path(clip), plan

    plan["stage"] = "device_local_fallback"
    plan["backend"] = "stock_ken_burns"
    plan["attempts"] = attempts
    return None, plan
