import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_LAST_WIKI_TS = 0.0
_FAILED_WIKI_QUERIES: set[str] = set()


def _sanitize_slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip()).strip("_")
    return (cleaned[:40] or "media").lower()


def _short_visual_query(query: str) -> str:
    words = [
        w for w in re.findall(r"[A-Za-z0-9]+", query)
        if w.lower() not in {"scene", "hook", "what", "happened", "causes", "trajectory", "affected", "awareness"}
    ]
    return " ".join(words[:3]).strip() or query.strip()


def find_local_clips(clips_dir: str = "assets/clips") -> list[Path]:
    p = Path(clips_dir)
    if not p.exists():
        return []
    exts = {".mp4", ".mov", ".webm", ".mkv"}
    return sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in exts)


def fetch_pexels_video(query: str, out_dir: Path, orientation: str = "portrait") -> Path | None:
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    short_q = _short_visual_query(query)
    target = out_dir / f"pexels_{_sanitize_slug(short_q)}.mp4"
    if target.exists() and target.stat().st_size > 0:
        return target

    try:
        headers = {"Authorization": api_key}
        params = {"query": short_q, "per_page": 3, "orientation": orientation}
        with httpx.Client(timeout=15.0) as client:
            resp = client.get("https://api.pexels.com/videos/search", headers=headers, params=params)
            resp.raise_for_status()
            videos = resp.json().get("videos", [])
            for vid in videos:
                files = vid.get("video_files", [])
                mp4s = [f for f in files if f.get("file_type") == "video/mp4" and f.get("link")]
                mp4s.sort(key=lambda x: abs((x.get("height") or 720) - 1080))
                if mp4s:
                    dl = client.get(mp4s[0]["link"], timeout=30.0)
                    dl.raise_for_status()
                    target.write_bytes(dl.content)
                    if target.stat().st_size > 0:
                        return target
    except Exception as exc:
        logger.warning("Pexels video fetch failed for '%s': %s", short_q, exc)
    return None


def fetch_wikimedia_image(query: str, out_dir: Path) -> Path | None:
    global _LAST_WIKI_TS
    out_dir.mkdir(parents=True, exist_ok=True)
    short_q = _short_visual_query(query)
    safe = _sanitize_slug(short_q)

    if safe in _FAILED_WIKI_QUERIES:
        return None

    cached = list(out_dir.glob(f"wiki_{safe}.*"))
    for c in cached:
        if c.is_file() and c.stat().st_size > 2048:
            return c

    elapsed = time.monotonic() - _LAST_WIKI_TS
    if elapsed < 1.2:
        time.sleep(1.2 - elapsed)
    _LAST_WIKI_TS = time.monotonic()

    try:
        url = (
            "https://commons.wikimedia.org/w/api.php"
            "?action=query&format=json&generator=search&gsrnamespace=6"
            f"&gsrlimit=3&prop=imageinfo&iiprop=url|mime&gsrsearch={quote(short_q)}"
        )
        headers = {"User-Agent": "VeriFrame/0.2 (https://github.com/veriframe; contact@example.com)"}
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                infos = page.get("imageinfo", [])
                if not infos:
                    continue
                info = infos[0]
                mime = (info.get("mime") or "").lower()
                img_url = info.get("url") or ""
                if mime in {"image/jpeg", "image/png"} and img_url:
                    ext = ".png" if mime == "image/png" else ".jpg"
                    target = out_dir / f"wiki_{safe}{ext}"
                    img_resp = client.get(img_url, timeout=25.0)
                    img_resp.raise_for_status()
                    if len(img_resp.content) > 2048:
                        target.write_bytes(img_resp.content)
                        return target
    except Exception as exc:
        _FAILED_WIKI_QUERIES.add(safe)
        logger.warning("Wikimedia image fetch failed for '%s': %s", short_q, exc)
    return None


def acquire_beat_media(
    query: str,
    beat_index: int,
    cache_dir: str = ".cache/media",
    aspect_mode: str = "9:16",
) -> tuple[str, Path] | None:
    local_clips = find_local_clips()
    if local_clips:
        return "video", local_clips[beat_index % len(local_clips)]

    out_dir = Path(cache_dir)
    orientation = "portrait" if aspect_mode == "9:16" else "landscape"
    pexels_clip = fetch_pexels_video(query, out_dir=out_dir, orientation=orientation)
    if pexels_clip:
        return "video", pexels_clip

    if os.getenv("ENABLE_WIKIMEDIA_FALLBACK", "0").strip() == "1":
        wiki_img = fetch_wikimedia_image(query, out_dir=out_dir)
        if wiki_img:
            return "image", wiki_img

    return None
