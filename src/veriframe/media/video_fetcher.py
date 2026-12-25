import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from veriframe.config.providers import _load_dotenv_if_present, is_real_api_key

HEADERS = {
    "User-Agent": "VeriframeBot/1.0 (https://github.com/chandrasekhar-DEV-CODER/veriframe)"
}


def _fetch_pexels_clips(query: str, out_dir: Path, max_clips: int) -> list[Path]:
    _load_dotenv_if_present()
    key = os.getenv("PEXELS_API_KEY", "").strip()
    if not is_real_api_key(key):
        return []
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
            target = out_dir / f"clip_pexels_{len(saved) + 1:02d}.mp4"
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



def _is_relevant_wiki_video(title: str, url: str, topic: str) -> bool:
    """Reject .webm slides/lectures and require .mp4 + topic keyword overlap."""
    low_url = (url or "").lower().split("?", 1)[0]
    if low_url.endswith(".webm") or ".webm" in low_url:
        return False
    if not low_url.endswith(".mp4"):
        return False
    stop = {"and", "the", "for", "with", "from", "into", "over", "under", "2025", "2026", "news", "live", "missions", "mission"}
    topic_tokens = {
        tok.strip(".,:;!?()[]{}\"'").lower()
        for tok in (topic or "").split()
        if len(tok.strip(".,:;!?()[]{}\"'")) >= 3 and tok.strip(".,:;!?()[]{}\"'").lower() not in stop
    }
    if not topic_tokens:
        return True
    haystack = f"{title or ''} {low_url}".lower()
    return any(tok in haystack for tok in topic_tokens)

def _fetch_wikimedia_videos(queries: list[str], out_dir: Path, max_clips: int) -> list[Path]:
    """Zero-cost real motion video fallback from Wikimedia Commons (no API key needed)."""
    saved: list[Path] = []
    seen: set[str] = set()
    for term in queries:
        if len(saved) >= max_clips:
            break
        q = urllib.parse.quote(f"{term} filetype:video")
        api_url = (
            "https://commons.wikimedia.org/w/api.php?"
            f"action=query&generator=search&gsrsearch={q}&gsrnamespace=6&gsrlimit=6"
            "&prop=imageinfo&iiprop=url|mime|size&format=json"
        )
        req = urllib.request.Request(api_url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue
        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            if len(saved) >= max_clips:
                break
            info_list = page.get("imageinfo") or []
            if not info_list:
                continue
            info = info_list[0]
            mime = str(info.get("mime") or "")
            size_bytes = int(info.get("size") or 0)
            if not mime.startswith("video/") or size_bytes > 18_000_000 or size_bytes < 150_000:
                continue
            vid_url = str(info.get("url") or "")
            if not vid_url or vid_url in seen:
                continue
            seen.add(vid_url)
            ext = ".webm" if "webm" in mime else ".mp4" if "mp4" in mime else ".ogv"
            target = out_dir / f"clip_wiki_{len(saved) + 1:02d}{ext}"
            try:
                vreq = urllib.request.Request(vid_url, headers=HEADERS)
                with urllib.request.urlopen(vreq, timeout=25) as vresp:
                    raw = vresp.read()
                if len(raw) > 150_000:
                    target.write_bytes(raw)
                    saved.append(target)
            except Exception:
                continue
    return saved


def fetch_stock_video_clips(
    query: str,
    dest_dir: str | Path,
    max_clips: int = 6,
) -> list[Path]:
    """Fetch real motion video clips: Pexels BYOK first, then free Wikimedia Commons video."""
    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    clips = _fetch_pexels_clips(query, out_dir, max_clips=max_clips)
    if len(clips) < max_clips:
        wiki_clips = _fetch_wikimedia_videos(
            [query, "quantum computer", "microchip wafer", "data center server"],
            out_dir,
            max_clips=max_clips - len(clips),
        )
        clips.extend(wiki_clips)
    for _stale in Path(out_dir).glob('*.webm'):
        try:
            _stale.unlink()
        except OSError:
            pass
    saved = [c for c in saved if not str(c).lower().endswith('.webm')]
    return clips
