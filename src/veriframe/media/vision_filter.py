from pathlib import Path
from veriframe.config.providers import detect_providers

_BAD_TOKENS = (
    "logo", "icon", "sprite", "avatar", "banner", "placeholder",
    "diagram", "chart", "svg", "wiki", "infographic", "slide",
    "poster", "textbook", "bits", "qubits", "hard drive", "hdd",
    "floppy", "event", "stage", "concert", "rigging", "crate",
    "excavation", "trench", "sewer", "construction site",
)


def verify_image_relevance(image_path: str | Path, topic: str) -> dict:
    """Strict visual relevance gate using Gemini Vision when keyed, else local heuristic."""
    routing = detect_providers()
    p = Path(image_path)
    if not p.exists() or p.stat().st_size < 15000:
        return {"accepted": False, "mode": routing.vision_backend, "reason": "missing_or_too_small"}

    name_low = p.name.lower().replace("_", " ").replace("-", " ")
    if any(tok in name_low for tok in _BAD_TOKENS):
        return {"accepted": False, "mode": "filename_gate", "reason": "rejected_filename_token"}

    if routing.vision_backend == "gemini":
        from veriframe.config.gemini_client import gemini_verify_image
        prompt_topic = (
            f"{topic} | ACCEPT ONLY: clean real-world photographs or crisp editorial footage directly showing "
            "quantum computing hardware, cleanrooms, laboratories, microchips/wafers, modern tech campuses, or "
            "relevant infrastructure. "
            "STRICTLY REJECT: educational slide/text graphics (e.g. 'bits and qubits' titles), infographic posters, "
            "hard-drive/storage icons, clip art, diagrams with labels or foreign text, logos, watermarks, "
            "indoor stage/event crate rigging, dirt excavation trenches, and generic unrelated waterfront/lake pans."
        )
        res = gemini_verify_image(p, prompt_topic)
        if isinstance(res, dict) and "accepted" in res:
            return {"accepted": bool(res["accepted"]), "mode": "gemini", "reason": str(res.get("reason", ""))}

    return {"accepted": True, "mode": "local_heuristic", "reason": "size_and_name_ok"}

HARD_BLOCK_TERMS = (
    "epi info", "epi_info", "cdc", "training series", "shape of bits",
    "bits and qubits", "slide", "powerpoint", "presentation", "infographic",
    "diagram", "chart", "icon", "logo", "rigging", "crate", "trench",
    "excavation", "debris", "screencast", "tutorial", "scrubber",
)


def is_blocked_by_name_or_text(label: str) -> bool:
    low = (label or "").lower()
    return any(term in low for term in HARD_BLOCK_TERMS)
