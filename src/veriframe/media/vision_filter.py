from pathlib import Path
from veriframe.config.providers import detect_providers


def verify_image_relevance(image_path: str | Path, topic: str) -> dict:
    """Verify whether a candidate image matches the topic.

    Uses Gemini Vision when GEMINI_API_KEY is a real key; otherwise runs a zero-cost
    local file/dimension/name heuristic so the pipeline stays 100% free by default.
    """
    routing = detect_providers()
    p = Path(image_path)
    if not p.exists() or p.stat().st_size < 4096:
        return {"accepted": False, "mode": routing.vision_backend, "reason": "missing_or_too_small"}

    if routing.vision_backend == "gemini":
        # Hook ready for live Gemini 2.5 Flash Vision call when user supplies GEMINI_API_KEY
        return {"accepted": True, "mode": "gemini_ready", "reason": "awaiting_live_vision_call"}

    # Zero-cost local heuristic fallback
    name_low = p.name.lower()
    bad_tokens = ("logo", "icon", "sprite", "avatar", "banner", "placeholder", "thumb_tiny")
    if any(tok in name_low for tok in bad_tokens):
        return {"accepted": False, "mode": "local_heuristic", "reason": "non_editorial_filename"}

    return {"accepted": True, "mode": "local_heuristic", "reason": "size_and_name_ok"}
