
def _matches_phrase_or_token(norm_text: str, term: str) -> bool:
    import re
    t = re.sub(r"[._-]+", " ", (term or "").lower()).strip()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return False
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", norm_text))

import re
from pathlib import Path
from veriframe.config.providers import detect_providers

_BAD_TOKENS = (
    "logo", "icon", "sprite", "avatar", "banner", "placeholder",
    "diagram", "chart", "svg", "wiki", "infographic", "slide",
    "poster", "textbook", "bits", "qubits", "hard drive", "hdd",
    "floppy", "event", "stage", "concert", "rigging", "crate",
    "excavation", "trench", "sewer", "construction site",
)



def _verify_image_via_omniroute(image_path: Path, topic: str) -> dict | None:
    """
    Optional OpenAI-compatible vision check via OmniRoute when vision_backend == 'omniroute'.
    Returns a relevance dict or None if unavailable/unreachable so local checks proceed safely.
    """
    import base64
    import json
    import urllib.error
    import urllib.request
    from veriframe.config.providers import get_omniroute_config

    cfg = get_omniroute_config()
    if not cfg.get("enabled"):
        return None
    try:
        raw_bytes = image_path.read_bytes()
        if not raw_bytes or len(raw_bytes) > 4_000_000:
            return None
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        ext = image_path.suffix.lower().lstrip(".") or "jpeg"
        if ext == "jpg":
            ext = "jpeg"
        url = f"{cfg['base_url'].rstrip('/')}/chat/completions"
        prompt_text = (
            f"Topic: {topic}. Does this image directly match the topic without being "
            "a generic stock photo, watermarked graphic, or unrelated scene? "
            'Reply ONLY with JSON: {"relevant": true, "reason": "short"}'
        )
        payload = {
            "model": cfg.get("model", "auto/free"),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url", "image_url": {"url": f"data:image/{ext};base64,{b64}"}},
                    ],
                }
            ],
            "temperature": 0.1,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {cfg.get('api_key', 'omniroute-local')}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = (((body.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
            start, end = content.find("{"), content.rfind("}")
            if start != -1 and end != -1:
                parsed = json.loads(content[start:end + 1])
                if isinstance(parsed, dict) and "relevant" in parsed:
                    return {
                        "relevant": bool(parsed["relevant"]),
                        "source": "omniroute_vision",
                        "reason": str(parsed.get("reason", "")),
                    }
    except (OSError, urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError):
        return None
    return None


def verify_image_relevance(image_path: str | Path, topic: str, engine_overrides: dict | None = None) -> dict:
    """Strict visual relevance gate using Gemini Vision when keyed, else local heuristic."""
    from veriframe.config.providers import resolve_engine_overrides
    resolved = resolve_engine_overrides(engine_overrides)
    routing = detect_providers()
    use_gemini_vision = (resolved.get('vision_backend') == 'gemini')
    if resolved.get('vision_backend') == 'omniroute':
        _omni_verdict = _verify_image_via_omniroute(Path(image_path), topic)
        if _omni_verdict is not None:
            return _omni_verdict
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
    low = re.sub(r"[._-]+", " ", (label or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    return any(re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", low) for term in HARD_BLOCK_TERMS) or any(re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", low) for term in EXTRA_VISUAL_BLOCK)

def is_slide_or_ui_frame(img_path: str | Path) -> bool:
    """Zero-cost local check to reject presentation slides, text cards, and video player scrubbars."""
    try:
        import numpy as np
        from PIL import Image
    except Exception:
        return False
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB").resize((320, 180))
            arr = np.asarray(rgb, dtype=np.float32)

        # Bottom 12% strip: video player scrubbars/controls often sit as a solid bar with high-contrast play/timeline marks
        h, w, _ = arr.shape
        bottom = arr[int(h * 0.88):, :, :]
        row_std = bottom.std(axis=1).mean(axis=1)
        if float(row_std.max()) > 55.0 and float(row_std.min()) < 8.0:
            return True

        # Uniform/flat slide background check: large fraction of pixels sharing near-identical color
        flat_rgb = arr.reshape(-1, 3)
        quant = (flat_rgb // 24).astype(np.int32)
        _, counts = np.unique(quant, axis=0, return_counts=True)
        dominant_ratio = float(counts.max()) / float(len(flat_rgb))
        if dominant_ratio > 0.52:
            return True
    except Exception:
        return False
    return False

EXTRA_VISUAL_BLOCK = ("debris", "litter", "trash", "floor", "booth", "scrubber", "epi info", "shape of bits")

GENERIC_OFFTOPIC_TERMS = (
    "hillside", "telecom tower", "broadcast tower", "office facade",
    "modern building", "corporate building", "lawn", "walkway",
    "generic campus", "scenic view", "sunset", "mountain", "lake",
)


def score_asset_topic_relevance(label: str, topic: str) -> float:
    """
    Zero-cost heuristic score [0.0, 1.0] measuring how well an asset filename/title
    matches the target topic while penalizing generic/off-topic scenery.
    """
    norm_label = re.sub(r"[._-]+", " ", (label or "").lower())
    norm_label = re.sub(r"\s+", " ", norm_label).strip()
    norm_topic = re.sub(r"[._-]+", " ", (topic or "").lower())
    norm_topic = re.sub(r"\s+", " ", norm_topic).strip()

    if not norm_label:
        return 0.0
    if is_blocked_by_name_or_text(norm_label):
        return 0.0
    if any(t in norm_label for t in GENERIC_OFFTOPIC_TERMS):
        return 0.05

    topic_tokens = {w for w in norm_topic.split() if len(w) >= 3}
    if not topic_tokens:
        return 0.5
    label_tokens = {w for w in norm_label.split() if len(w) >= 3}
    overlap = len(topic_tokens & label_tokens)
    if overlap == 0:
        return 0.25
    return min(1.0, 0.4 + 0.2 * overlap)
