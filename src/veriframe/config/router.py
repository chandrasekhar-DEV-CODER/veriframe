from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class HardwareProfile:
    tier: str
    cpu_cores: int
    ram_gb: float
    gpu_name: str
    vram_gb: float
    os_name: str


@dataclass(frozen=True)
class BackendPlan:
    hardware: HardwareProfile
    llm_backend: str
    search_backend: str
    video_backend: str
    presenter_backend: str
    tts_backend: str
    style_preset: str

    def to_dict(self) -> dict:
        return asdict(self)


def _detect_ram_gb() -> float:
    try:
        if platform.system() == "Windows":
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"],
                text=True,
                timeout=5,
            ).strip()
            return round(int(out) / (1024 ** 3), 1)
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 ** 2), 1)
    except Exception:
        pass
    return 8.0


def _detect_nvidia_gpu() -> tuple[str, float]:
    if not shutil.which("nvidia-smi"):
        return "CPU / Integrated", 0.0
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip().splitlines()
        if not out:
            return "CPU / Integrated", 0.0
        name, mem_mb = out[0].split(",", 1)
        return name.strip(), round(float(mem_mb.strip()) / 1024.0, 1)
    except Exception:
        return "CPU / Integrated", 0.0


def detect_hardware(override_tier: str | None = None) -> HardwareProfile:
    cpu_cores = os.cpu_count() or 2
    ram_gb = _detect_ram_gb()
    gpu_name, vram_gb = _detect_nvidia_gpu()

    if override_tier and override_tier.upper() in {"LOW", "MEDIUM", "HIGH", "HEAVY"}:
        tier = override_tier.upper()
    elif vram_gb >= 20:
        tier = "HEAVY"
    elif vram_gb >= 8:
        tier = "HIGH"
    elif vram_gb >= 4 or (ram_gb >= 14 and cpu_cores >= 8):
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return HardwareProfile(
        tier=tier,
        cpu_cores=cpu_cores,
        ram_gb=ram_gb,
        gpu_name=gpu_name,
        vram_gb=vram_gb,
        os_name=platform.system(),
    )


def resolve_backend_plan(style_preset: str = "news") -> BackendPlan:
    hw = detect_hardware(os.getenv("VERIFRAME_TIER"))

    if os.getenv("GEMINI_API_KEY"):
        llm = "api:gemini"
    elif os.getenv("OPENAI_API_KEY"):
        llm = "api:openai"
    elif os.getenv("GROQ_API_KEY"):
        llm = "api:groq"
    else:
        llm = {
            "HEAVY": "ollama:qwen2.5:14b",
            "HIGH": "ollama:qwen2.5:7b",
            "MEDIUM": "ollama:qwen2.5:7b",
            "LOW": "ollama:llama3.2:3b",
        }[hw.tier]

    if os.getenv("TAVILY_API_KEY"):
        search = "api:tavily"
    elif os.getenv("SERPER_API_KEY"):
        search = "api:serper"
    elif os.getenv("BRAVE_API_KEY"):
        search = "api:brave"
    else:
        search = "local:rss+ddg+crawl"

    if os.getenv("RUNPOD_API_KEY") or os.getenv("REMOTE_GPU_URL"):
        video = "remote:wan2.2-ti2v-5b"
        presenter = "remote:musetalk"
    else:
        video = {
            "HEAVY": "local:ltx-2.5",
            "HIGH": "local:wan2.2-ti2v-5b",
            "MEDIUM": "local:cogvideox-2b",
            "LOW": "local:source-media+ffmpeg",
        }[hw.tier]
        presenter = {
            "HEAVY": "local:musetalk",
            "HIGH": "local:sadtalker",
            "MEDIUM": "local:stylized-host-card",
            "LOW": "local:stylized-host-card",
        }[hw.tier]

    if os.getenv("ELEVENLABS_API_KEY"):
        tts = "api:elevenlabs"
    elif os.getenv("OPENAI_API_KEY"):
        tts = "api:openai-tts"
    else:
        tts = "local:edge-tts->pyttsx3"

    return BackendPlan(
        hardware=hw,
        llm_backend=llm,
        search_backend=search,
        video_backend=video,
        presenter_backend=presenter,
        tts_backend=tts,
        style_preset=style_preset,
    )


if __name__ == "__main__":
    import json
    print(json.dumps(resolve_backend_plan().to_dict(), indent=2))
