import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from veriframe.config.providers import _load_dotenv_if_present, is_real_api_key

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}


def fetch_stock_video_clips(
    query: str,
    dest_dir: str | Path,
    max_clips: int = 4,
) -> list[Path]:
    """
    Fetch real motion MP4 clips when PEXELS_API_KEY is configured in .env.
    Returns empty list cleanly if no video API key is set (zero failure).
    """
    _load_dotenv_if_present()
    key = os.getenv("PEXELS_API_KEY", "").strip()
    if not is_real_api_key(key):
        return []

    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    q = urllib.parse.quote(query)
    url = f"https://api.pexels.com/videos/search?query={q}&per_page={max_clips * 2}&orientation=landscape"
    req = urllib.request.Request(url, headers={"Authorization": key, **HEADERS})

    saved: list[Path] = []
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for vid in data.get("videos", []):
            if len(saved) >= max_clips:
                break
            files = vid.get("video_files") or []
            # Pick mp4 up to 1280px wide for fast local rendering on Ryzen 5
            candidates = [
                f for f in files
                if str(f.get("file_type") or "").endswith("mp4") and int(f.get("width") or 0) <= 1920
            ]
            candidates.sort(key=lambda x: abs(int(x.get("width") or 1280) - 1280))
            if not candidates:
                continue
            dl_url = str(candidates[0].get("link") or "")
            if not dl_url:
                continue
            target = out_dir / f"clip_{len(saved) + 1:02d}.mp4"
            try:
                vreq = urllib.request.Request(dl_url, headers=HEADERS)
                with urllib.request.urlopen(vreq, timeout=30) as vresp:
                    raw = vresp.read()
                if len(raw) > 200_000:
                    target.write_bytes(raw)
                    saved.append(target)
            except Exception:
                continue
    except Exception:
        pass

    return saved
