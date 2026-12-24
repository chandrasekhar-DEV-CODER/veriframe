from pathlib import Path
from veriframe.config.providers import detect_providers


def verify_image_relevance(image_path: str | Path, topic: str) -> dict:
    """Verify whether a candidate image matches the topic using Gemini Vision when keyed, else local heuristic."""
    routing = detect_providers()
    p = Path(image_path)
    if not p.exists() or p.stat().st_size < 4096:
        return {"accepted": False, "mode": routing.vision_backend, "reason": "missing_or_too_small"}

    if routing.vision_backend == "gemini":
        from veriframe.config.gemini_client import gemini_verify_image
        res = gemini_verify_image(p, topic)
        if isinstance(res, dict) and "accepted" in res:
            return {"accepted": bool(res["accepted"]), "mode": "gemini", "reason": str(res.get("reason", ""))}

    name_low = p.name.lower()
    bad_tokens = ("logo", "icon", "sprite", "avatar", "banner", "placeholder", "thumb_tiny")
    if any(tok in name_low for tok in bad_tokens):
        return {"accepted": False, "mode": "local_heuristic", "reason": "non_editorial_filename"}
    return {"accepted": True, "mode": "local_heuristic", "reason": "size_and_name_ok"}
