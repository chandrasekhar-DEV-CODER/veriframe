import base64
import json
import os
import urllib.request
from pathlib import Path

from veriframe.config.providers import _load_dotenv_if_present, is_real_api_key


def _get_key() -> str | None:
    _load_dotenv_if_present()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key if is_real_api_key(key) else None


def gemini_generate_json(prompt: str, model: str = "gemini-3.5-flash-lite", timeout_sec: int = 25) -> dict | list | None:
    key = _get_key()
    if not key:
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception:
        return None


def gemini_verify_image(image_path: str | Path, topic: str, model: str = "gemini-3.5-flash-lite") -> dict | None:
    key = _get_key()
    p = Path(image_path)
    if not key or not p.exists():
        return None
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    prompt = (
        f"You are a video editor checking B-roll for a news explainer on '{topic}'. "
        'Reply strictly as JSON: {"accepted": true/false, "reason": "short reason", "subject": "what is shown"}. '
        "Reject logos, stock watermarks, blank graphics, or unrelated images."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": b64}}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception:
        return None
