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
