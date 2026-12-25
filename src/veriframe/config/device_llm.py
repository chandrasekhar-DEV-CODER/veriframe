from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, asdict
from typing import Any

from veriframe.config.providers import get_omniroute_config, resolve_engine_overrides


@dataclass(frozen=True)
class DeviceProfile:
    os_name: str
    cpu_cores: int
    total_ram_gb: float
    free_disk_gb: float
    gpu_name: str
    vram_gb: float
    tier: str
    llm_model: str
    vision_model: str
    airllm_candidate: str
    ollama_available: bool
    omniroute_enabled: bool
    omniroute_base_url: str


def _detect_ram_gb() -> float:
    try:
        import psutil  # type: ignore
        return round(psutil.virtual_memory().total / (1024 ** 3), 2)
    except Exception:
        pass
    if platform.system() == "Windows":
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"],
                text=True,
                timeout=8,
            ).strip()
            return round(int(out) / (1024 ** 3), 2)
        except Exception:
            pass
    return 8.0


def _detect_gpu() -> tuple[str, float]:
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                text=True,
                timeout=6,
            ).strip().splitlines()
            if out:
                name, mem_mb = [x.strip() for x in out[0].split(",", 1)]
                return name, round(float(mem_mb) / 1024.0, 2)
        except Exception:
            pass
    if platform.system() == "Windows":
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name)"],
                text=True,
                timeout=8,
            ).strip()
            if out:
                return out, 0.0
        except Exception:
            pass
    return "CPU/Integrated", 0.0


def select_local_models(
    total_ram_gb: float,
    vram_gb: float,
    cpu_cores: int,
    free_disk_gb: float,
) -> tuple[str, str, str, str]:
    """Return (tier, llm_model, vision_model, airllm_candidate)."""
    if vram_gb >= 15.0:
        return (
            "tier4_gpu_pro",
            "qwen2.5:32b-instruct-q4_K_M",
            "qwen2.5-vl:7b",
            "Qwen/Qwen2.5-72B-Instruct",
        )
    if vram_gb >= 7.5 or total_ram_gb >= 23.0:
        return (
            "tier3_high",
            "qwen2.5:14b-instruct-q4_K_M",
            "llama3.2-vision:11b",
            "Qwen/Qwen2.5-32B-Instruct",
        )
    if total_ram_gb >= 10.0 and free_disk_gb >= 10.0:
        return (
            "tier2_mid_cpu",
            "qwen2.5:7b-instruct-q4_K_M",
            "llava:7b",
            "Qwen/Qwen2.5-14B-Instruct",
        )
    return (
        "tier1_compact",
        "qwen2.5:3b-instruct",
        "moondream",
        "Qwen/Qwen2.5-7B-Instruct",
    )


def detect_device_profile(engine_overrides: dict[str, Any] | None = None) -> DeviceProfile:
    cpu_cores = os.cpu_count() or 4
    total_ram_gb = _detect_ram_gb()
    free_disk_gb = round(shutil.disk_usage(".").free / (1024 ** 3), 2)
    gpu_name, vram_gb = _detect_gpu()
    tier, llm_model, vision_model, airllm_candidate = select_local_models(
        total_ram_gb=total_ram_gb,
        vram_gb=vram_gb,
        cpu_cores=cpu_cores,
        free_disk_gb=free_disk_gb,
    )
    omni = get_omniroute_config()
    resolved = resolve_engine_overrides(engine_overrides or {})
    llm_choice = resolved.get("llm") or omni.get("default_model") or llm_model
    vision_choice = resolved.get("vision") or vision_model

    return DeviceProfile(
        os_name=platform.platform(),
        cpu_cores=cpu_cores,
        total_ram_gb=total_ram_gb,
        free_disk_gb=free_disk_gb,
        gpu_name=gpu_name,
        vram_gb=vram_gb,
        tier=tier,
        llm_model=str(llm_choice),
        vision_model=str(vision_choice),
        airllm_candidate=airllm_candidate,
        ollama_available=bool(shutil.which("ollama")),
        omniroute_enabled=bool(omni.get("enabled")),
        omniroute_base_url=str(omni.get("base_url") or ""),
    )


def ensure_ollama_model(model_name: str, auto_download: bool = False) -> dict[str, Any]:
    """Check if model exists locally in Ollama; pull it if auto_download=True."""
    if not shutil.which("ollama"):
        return {"ok": False, "model": model_name, "reason": "ollama_not_installed"}
    try:
        listed = subprocess.check_output(["ollama", "list"], text=True, timeout=10)
        if model_name in listed:
            return {"ok": True, "model": model_name, "status": "already_present"}
        if not auto_download:
            return {"ok": False, "model": model_name, "status": "missing_auto_download_disabled"}
        subprocess.run(["ollama", "pull", model_name], check=True)
        return {"ok": True, "model": model_name, "status": "downloaded"}
    except Exception as exc:
        return {"ok": False, "model": model_name, "reason": str(exc)}


if __name__ == "__main__":
    import json
    print(json.dumps(asdict(detect_device_profile()), indent=2))
