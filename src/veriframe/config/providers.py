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
