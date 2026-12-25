import os
import time
from pathlib import Path

from veriframe.config.providers import _load_dotenv_if_present, is_real_api_key


def _get_veo_key() -> str:
    _load_dotenv_if_present()
    for env_name in ("VEO_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.getenv(env_name, "").strip()
        if is_real_api_key(val):
            return val
    return ""


def generate_veo_clip(
    prompt: str,
    out_mp4: str | Path,
    reference_image: str | Path | None = None,
    model: str = "veo-3.1-generate-preview",
    timeout_sec: int = 180,
) -> Path | None:
    """
    Try generating a video clip via Google Veo 3.1 (BYOK).
    Returns the saved MP4 Path on success, or None so the caller falls back to local B-roll.
    """
    api_key = _get_veo_key()
    if not api_key:
        return None

    target = Path(out_mp4)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 100_000:
        return target

    try:
        from google import genai
        from google.genai import types
    except Exception as exc:
        print(f"[Veo] google-genai SDK unavailable ({exc}); falling back to local.")
        return None

    try:
        client = genai.Client(api_key=api_key)
        kwargs: dict = {
            "model": model,
            "prompt": prompt,
            "config": types.GenerateVideosConfig(
                aspect_ratio="16:9",
            ),
        }
        if reference_image and Path(reference_image).is_file():
            kwargs["image"] = types.Image.from_file(location=str(reference_image))

        operation = client.models.generate_videos(**kwargs)
        started = time.time()
        while not operation.done:
            if time.time() - started > timeout_sec:
                print(f"[Veo] Timed out after {timeout_sec}s; falling back to local.")
                return None
            time.sleep(8)
            operation = client.operations.get(operation)

        resp = getattr(operation, "response", None)
        gen_videos = getattr(resp, "generated_videos", None) or []
        if not gen_videos:
            print("[Veo] No video returned; falling back to local.")
            return None

        vid = gen_videos[0].video
        client.files.download(file=vid)
        vid.save(str(target))
        if target.exists() and target.stat().st_size > 50_000:
            print(f"[Veo] Saved clip: {target}")
            return target
        return None
    except Exception as exc:
        print(f"[Veo] Unavailable ({exc}); falling back to local pipeline.")
        return None
