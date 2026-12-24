from pathlib import Path
from veriframe.config.providers import detect_providers


def verify_image_relevance(image_path: str | Path, topic: str) -> dict:
    """Strict visual relevance gate using Gemini Vision when keyed, else local heuristic."""
    routing = detect_providers()
    p = Path(image_path)
    if not p.exists() or p.stat().st_size < 15000:
        return {"accepted": False, "mode": routing.vision_backend, "reason": "missing_or_too_small"}

    if routing.vision_backend == "gemini":
        from veriframe.config.gemini_client import gemini_verify_image
        res = gemini_verify_image(
            p,
            f"{topic} (ONLY accept clean real-world photographs or crisp editorial renders; "
            "STRICTLY reject diagrams with non-English/foreign text, text-heavy slides, logos, watermarks, or clip art)",
        )
        if isinstance(res, dict) and "accepted" in res:
            return {"accepted": bool(res["accepted"]), "mode": "gemini", "reason": str(res.get("reason", ""))}

    name_low = p.name.lower()
    bad_tokens = ("logo", "icon", "sprite", "avatar", "banner", "placeholder", "diagram", "chart", "svg", "wiki")
    if any(tok in name_low for tok in bad_tokens):
        return {"accepted": False, "mode": "local_heuristic", "reason": "non_photo_filename"}
    return {"accepted": True, "mode": "local_heuristic", "reason": "size_and_name_ok"}
