import os
from dataclasses import dataclass

_DUMMY_MARKERS = (
    "dummy",
    "placeholder",
    "your_",
    "your-",
    "replace_me",
    "changeme",
    "example",
    "none",
    "null",
    "todo",
    "xxx",
)


def is_real_api_key(value: str | None) -> bool:
    """Return True only when an env var looks like a real user-supplied API key."""
    if not value:
        return False
    cleaned = value.strip()
    if len(cleaned) < 12:
        return False
    low = cleaned.lower()
    return not any(marker in low for marker in _DUMMY_MARKERS)


@dataclass(frozen=True)
class ProviderRouting:
    llm_backend: str        # "gemini" | "openai" | "ollama"
    vision_backend: str     # "gemini" | "local_heuristic"
    search_backend: str     # "tavily" | "rss_jina"
    tts_backend: str        # "elevenlabs" | "edge-tts"
    has_gemini: bool
    has_openai: bool
    has_tavily: bool
    has_elevenlabs: bool



def _load_dotenv_if_present() -> None:
    from pathlib import Path
    env_file = Path(".env")
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def detect_providers() -> ProviderRouting:
    """Inspect environment variables and choose the best available backend per stage."""
    _load_dotenv_if_present()
    has_gemini = is_real_api_key(os.getenv("GEMINI_API_KEY"))
    has_openai = is_real_api_key(os.getenv("OPENAI_API_KEY"))
    has_tavily = is_real_api_key(os.getenv("TAVILY_API_KEY"))
    has_elevenlabs = is_real_api_key(os.getenv("ELEVENLABS_API_KEY"))

    llm_backend = "gemini" if has_gemini else ("openai" if has_openai else "ollama")
    vision_backend = "gemini" if has_gemini else "local_heuristic"
    search_backend = "tavily" if has_tavily else "rss_jina"
    tts_backend = "elevenlabs" if has_elevenlabs else "edge-tts"

    return ProviderRouting(
        llm_backend=llm_backend,
        vision_backend=vision_backend,
        search_backend=search_backend,
        tts_backend=tts_backend,
        has_gemini=has_gemini,
        has_openai=has_openai,
        has_tavily=has_tavily,
        has_elevenlabs=has_elevenlabs,
    )

def describe_active_capabilities() -> dict:
    """Return which optional BYOK APIs are active vs running on local zero-cost fallbacks."""
    import os
    _load_dotenv_if_present()
    routing = detect_providers()
    return {
        "llm_script": routing.llm_backend if hasattr(routing, "llm_backend") else ("gemini" if is_real_api_key(os.getenv("GEMINI_API_KEY", "")) else "local_template"),
        "vision_gate": routing.vision_backend if hasattr(routing, "vision_backend") else ("gemini" if is_real_api_key(os.getenv("GEMINI_API_KEY", "")) else "local_heuristic"),
        "stock_video": "pexels+wikimedia" if is_real_api_key(os.getenv("PEXELS_API_KEY", "")) else "wikimedia_free",
        "ai_video_veo": "vertex_veo_3.1" if os.getenv("GOOGLE_CLOUD_PROJECT", "").strip() else "disabled_local_broll",
        "tts_voice": "edge_tts_free",
    }

def get_omniroute_config() -> dict:
    """Return optional local/BYOK OmniRoute gateway config without breaking zero-cost defaults."""
    _load_dotenv_if_present()
    base_url = os.getenv("OMNIROUTE_BASE_URL", "").strip().rstrip("/")
    api_key = os.getenv("OMNIROUTE_API_KEY", "").strip()
    model = os.getenv("OMNIROUTE_MODEL", "auto/free").strip() or "auto/free"
    return {
        "enabled": bool(base_url),
        "base_url": base_url or "http://localhost:20128/v1",
        "api_key": api_key or "omniroute-local",
        "model": model,
    }

def resolve_engine_overrides(overrides: dict | None = None) -> dict:
    """
    Resolve optional UI picklist selections into safe runtime backends.
    Always falls back cleanly to zero-cost local defaults if a selected
    provider key/gateway is unavailable.
    """
    raw = overrides if isinstance(overrides, dict) else {}
    routing = detect_providers()
    omni = get_omniroute_config()

    llm_choice = str(raw.get("llm") or raw.get("llm_backend") or "auto").strip().lower()
    requested_model = str(raw.get("llm_model") or raw.get("model") or "").strip()
    vision_choice = str(raw.get("vision") or "local").strip().lower()
    video_choice = str(raw.get("video") or "stock").strip().lower()
    tts_choice = str(raw.get("tts") or "edge_en").strip().lower()

    fallbacks: list[str] = []

    # 1. Script / LLM
    if llm_choice == "gemini":
        if getattr(routing, "has_gemini", False):
            llm_backend, llm_model = "gemini", os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        else:
            llm_backend, llm_model = "auto", "free-default"
            fallbacks.append("llm:gemini->auto (missing GEMINI_API_KEY)")
    elif llm_choice == "ollama":
        llm_backend = "ollama"
        llm_model = requested_model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b-instruct")
    elif llm_choice in ("omniroute_free", "omniroute_cheap"):
        if omni.get("enabled"):
            llm_backend = "omniroute"
            llm_model = "auto/free" if llm_choice == "omniroute_free" else "auto/cheap"
        else:
            llm_backend, llm_model = "auto", "free-default"
            fallbacks.append(f"llm:{llm_choice}->auto (OMNIROUTE_BASE_URL not set)")
    else:
        llm_backend = getattr(routing, "llm_backend", "auto")
        llm_model = "free-default"

    # 2. Vision Filter
    if vision_choice == "gemini":
        if getattr(routing, "has_gemini", False):
            vision_backend = "gemini"
        else:
            vision_backend = "local_heuristic"
            fallbacks.append("vision:gemini->local_heuristic (missing GEMINI_API_KEY)")
    elif vision_choice == "omniroute":
        if omni.get("enabled"):
            vision_backend = "omniroute"
        else:
            vision_backend = "local_heuristic"
            fallbacks.append("vision:omniroute->local_heuristic (OMNIROUTE_BASE_URL not set)")
    else:
        vision_backend = "local_heuristic"

    # 3. Video / B-Roll
    if video_choice == "veo":
        has_veo = any(is_real_api_key(os.getenv(k, "")) for k in ("VEO_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"))
        if has_veo:
            video_backend = "veo"
        else:
            video_backend = "stock_ken_burns"
            fallbacks.append("video:veo->stock_ken_burns (missing VEO/GEMINI key)")
    else:
        video_backend = "stock_ken_burns"

    # 4. Voice / TTS
    tts_map = {
        "edge_en": ("edge-tts", "en-IN-NeerjaNeural"),
        "edge_te": ("edge-tts", "te-IN-ShrutiNeural"),
        "edge_hi": ("edge-tts", "hi-IN-SwaraNeural"),
    }
    if tts_choice == "elevenlabs":
        if getattr(routing, "has_elevenlabs", False):
            tts_backend, tts_voice = "elevenlabs", os.getenv("ELEVENLABS_VOICE_ID", "default")
        else:
            tts_backend, tts_voice = "edge-tts", "en-IN-NeerjaNeural"
            fallbacks.append("tts:elevenlabs->edge-tts (missing ELEVENLABS_API_KEY)")
    else:
        tts_backend, tts_voice = tts_map.get(tts_choice, ("edge-tts", "en-IN-NeerjaNeural"))

    return {
        "llm_backend": llm_backend,
        "llm_model": llm_model,
        "vision_backend": vision_backend,
        "video_backend": video_backend,
        "tts_backend": tts_backend,
        "tts_voice": tts_voice,
        "fallbacks": fallbacks,
        "is_zero_cost": llm_backend in ("auto", "ollama") and vision_backend == "local_heuristic" and video_backend == "stock_ken_burns" and tts_backend == "edge-tts",
    }
