import json
import urllib.parse
import urllib.request
from pathlib import Path

from veriframe.media.vision_filter import verify_image_relevance

HEADERS = {"User-Agent": "VeriframeBot/1.0 (https://github.com/chandrasekhar-DEV-CODER/veriframe)"}


def fetch_topic_images(
    topic: str,
    dest_dir: str | Path,
    max_images: int = 12,
    queries: list[str] | None = None,
) -> list[Path]:
    """Fetch diverse CC/editorial photos from Wikimedia Commons and filter strictly via Vision."""
    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    search_terms = queries or [
        topic,
        "quantum computer laboratory",
        "dilution refrigerator quantum",
        "semiconductor silicon wafer",
        "Amaravati city Andhra Pradesh",
        "server room data center",
    ]

    saved: list[Path] = []
    seen_urls: set[str] = set()

    for term in search_terms:
        if len(saved) >= max_images:
            break
        q = urllib.parse.quote(term)
        api_url = (
            "https://commons.wikimedia.org/w/api.php?"
            f"action=query&generator=search&gsrsearch={q}&gsrnamespace=6&gsrlimit=10"
            "&prop=imageinfo&iiprop=url|mime|size&iiurlwidth=1280&format=json"
        )
        req = urllib.request.Request(api_url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            if len(saved) >= max_images:
                break
            title_low = str(page.get("title") or "").lower()
            if any(b in title_low for b in ("diagram", "chart", "map", "logo", "flag", "coat of arms", "svg", "icon")):
                continue
            info_list = page.get("imageinfo") or []
            if not info_list:
                continue
            info = info_list[0]
            mime = str(info.get("mime") or "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            w = int(info.get("width") or 0)
            h = int(info.get("height") or 0)
            if w < 800 or h < 450:
                continue
            img_url = str(info.get("thumburl") or info.get("url") or "")
            if not img_url or img_url in seen_urls:
                continue
            seen_urls.add(img_url)

            ext = ".png" if mime == "image/png" else ".jpg"
            target = out_dir / f"broll_{len(saved) + 1:02d}{ext}"
            try:
                ireq = urllib.request.Request(img_url, headers=HEADERS)
                with urllib.request.urlopen(ireq, timeout=15) as iresp:
                    raw = iresp.read()
                if len(raw) < 25000:
                    continue
                target.write_bytes(raw)
            except Exception:
                continue

            verdict = verify_image_relevance(target, topic)
            if verdict.get("accepted"):
                saved.append(target)
            else:
                target.unlink(missing_ok=True)

    return saved
