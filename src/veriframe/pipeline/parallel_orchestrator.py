import json
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from veriframe.config.providers import detect_providers
from veriframe.config.rss_registry import RSSFeed, select_feeds_for_request


def _poll_single_rss(feed: RSSFeed, topic_keywords: tuple[set[str], set[str], str], timeout_sec: int = 8) -> dict:
    """Fetch one RSS feed and return a per-source graph node with matching entries."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; VeriFrame/1.0)"}
    matched: list[dict] = []
    status = "OK"
    error = ""
    try:
        req = urllib.request.Request(feed.url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        for item in root.findall(".//item")[:20]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            hay = f"{title} {desc}".lower()
            all_kw, core_kw, full_phrase = topic_keywords
            hit_all = sum(1 for k in all_kw if k in hay)
            hit_core = sum(1 for k in core_kw if k in hay)
            if (full_phrase and full_phrase in hay) or (hit_core >= 1 and hit_all >= min(2, len(all_kw))):
                matched.append({"title": title, "url": link, "summary": desc, "feed": feed.name})
    except Exception as exc:
        status = "ERROR"
        error = str(exc)[:180]

    return {
        "source_tree_id": f"rss::{feed.name}",
        "channel": "rss",
        "language": feed.language,
        "region": feed.region,
        "credibility": feed.credibility,
        "status": status,
        "error": error,
        "items": matched,
    }


def run_parallel_dual_ingestion(
    topic: str,
    web_scraper_fn: Callable[[str], list[dict]],
    language: str = "en",
    max_feeds: int = 16,
) -> dict:
    """Run Branch A (RSS feeds) and Branch B (existing web scraper) in parallel."""
    stopwords = {"andhra", "pradesh", "india", "indian", "state", "news", "latest", "update", "report"}
    all_kw = {w.strip(".,?!").lower() for w in (topic or "").split() if len(w) > 3}
    core_kw = all_kw - stopwords or all_kw
    keywords = (all_kw, core_kw, (topic or "").strip().lower())
    feeds = select_feeds_for_request(topic, language=language, max_feeds=max_feeds)

    with ThreadPoolExecutor(max_workers=8) as pool:
        rss_futures = [pool.submit(_poll_single_rss, f, keywords) for f in feeds]
        web_future = pool.submit(web_scraper_fn, topic)

        rss_trees = [fut.result() for fut in rss_futures]
        web_items = web_future.result()

    web_trees = [
        {
            "source_tree_id": f"web::{i+1}",
            "channel": "web_scraper",
            "language": language,
            "region": "DYNAMIC",
            "credibility": float(item.get("credibility", 0.80)),
            "status": item.get("status", "OK"),
            "error": item.get("error", ""),
            "items": [item],
        }
        for i, item in enumerate(web_items or [])
    ]

    return {
        "topic": topic,
        "language": language,
        "feeds_polled": len(feeds),
        "rss_trees": rss_trees,
        "web_trees": web_trees,
        "all_source_trees": rss_trees + web_trees,
    }


def persist_top_context_and_video_dealing(
    run_dir: str | Path,
    topic: str,
    all_source_trees: list[dict],
    script_payload: dict,
    style_preset: str = "news",
) -> tuple[str, str]:
    """Persist finalized top context and video-dealing manifest in parallel."""
    out = Path(run_dir) / "output"
    out.mkdir(parents=True, exist_ok=True)
    routing = detect_providers()

    top_context = {
        "topic": topic,
        "total_source_trees": len(all_source_trees),
        "ok_trees": sum(1 for t in all_source_trees if t.get("status") == "OK"),
        "matched_items": sum(len(t.get("items", [])) for t in all_source_trees),
        "routing": routing.__dict__,
        "trees": all_source_trees,
    }
    video_dealing = {
        "topic": topic,
        "style_preset": style_preset,
        "providers_used": routing.__dict__,
        "script_beats": script_payload.get("beats", []),
        "sources_referenced": [t["source_tree_id"] for t in all_source_trees if t.get("items")],
    }

    top_path = out / "top_context.json"
    deal_path = out / "video_dealing.json"

    def _write(path: Path, data: dict) -> str:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return str(path)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_write, top_path, top_context)
        f2 = pool.submit(_write, deal_path, video_dealing)
        return f1.result(), f2.result()


def run_upgraded_briefing(
    topic: str,
    run_dir: str = "runs/upgraded_briefing",
    language: str = "en",
    style_preset: str = "news",
    web_scraper_fn=None,
) -> dict:
    """Execute parallel dual ingestion -> high-retention beats -> fast-cut plan -> parallel persistence."""
    from veriframe.agents.scriptwriter import build_high_retention_beats
    from veriframe.media.visual_renderer import plan_fast_cut_segments

    if web_scraper_fn is None:
        from veriframe.agents.web_research import live_web_research
        scraper = live_web_research
    else:
        scraper = web_scraper_fn
    ingested = run_parallel_dual_ingestion(topic=topic, web_scraper_fn=scraper, language=language, max_feeds=20)
    extracted_claims = []
    for tree in ingested["all_source_trees"]:
        for item in tree.get("items", []):
            title = str(item.get("title") or "").strip()
            summary = str(item.get("summary") or "").strip()
            source_label = str(item.get("source") or tree.get("source_tree_id") or "web")
            if title and summary and summary.lower() != title.lower():
                stmt = f"{title} — {summary[:280]} (source: {source_label})"
            else:
                stmt = f"{title or summary[:280]} (source: {source_label})"
            if stmt:
                extracted_claims.append({
                    "statement": stmt,
                    "verification_status": "UNCORROBORATED",
                    "source_tree_id": tree.get("source_tree_id"),
                })
    beats = build_high_retention_beats(topic=topic, claims=extracted_claims, max_beats=4)
    for b in beats:
        b["cuts"] = plan_fast_cut_segments(total_duration_sec=8.0, target_cut_sec=3.0)

    top_path, deal_path = persist_top_context_and_video_dealing(
        run_dir=run_dir,
        topic=topic,
        all_source_trees=ingested["all_source_trees"],
        script_payload={"beats": beats},
        style_preset=style_preset,
    )
    return {
        "topic": topic,
        "run_dir": str(run_dir),
        "feeds_polled": ingested["feeds_polled"],
        "beats_count": len(beats),
        "top_context_path": top_path,
        "video_dealing_path": deal_path,
    }


def _render_editorial_card_png(
    out_png: Path,
    tag: str,
    topic: str,
    caption: str,
    beat_index: int,
    total_beats: int,
    bg_image_path: Path | None = None,
) -> Path:
    """Render a crisp 1280x720 editorial frame with background photo (if any), gradient overlay, headline, and captions."""
    import textwrap
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1280, 720
    if bg_image_path and bg_image_path.exists():
        img = Image.open(bg_image_path).convert("RGB")
        # Center-crop to 16:9
        iw, ih = img.size
        target_ratio = W / H
        if iw / ih > target_ratio:
            nw = int(ih * target_ratio)
            left = (iw - nw) // 2
            img = img.crop((left, 0, left + nw, ih))
        else:
            nh = int(iw / target_ratio)
            top = (ih - nh) // 2
            img = img.crop((0, top, iw, top + nh))
        img = img.resize((W, H), Image.Resampling.LANCZOS)
        # Dark scrim for legibility
        overlay = Image.new("RGBA", (W, H), (8, 12, 24, 175))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    else:
        palettes = [(10, 18, 38), (16, 20, 32), (12, 24, 34), (18, 14, 30)]
        img = Image.new("RGB", (W, H), palettes[(beat_index - 1) % len(palettes)])

    draw = ImageDraw.Draw(img)

    # Subtle top & bottom editorial accents
    draw.rectangle([0, 0, W, 6], fill=(56, 189, 248))
    draw.rectangle([64, 54, 64 + 8, 118], fill=(56, 189, 248))

    def _font(size: int, bold: bool = False):
        candidates = (
            ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
            if bold
            else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
        )
        for c in candidates:
            if Path(c).exists():
                return ImageFont.truetype(c, size)
        return ImageFont.load_default()

    f_tag = _font(22, bold=True)
    f_topic = _font(44, bold=True)
    f_cap = _font(32, bold=False)
    f_meta = _font(18, bold=False)

    # Header tag & progress indicator
    draw.text((88, 52), tag.upper().replace("_", " "), font=f_tag, fill=(56, 189, 248))
    draw.text((88, 82), topic.upper()[:42], font=f_meta, fill=(148, 163, 184))
    draw.text((W - 140, 56), f"{beat_index:02d} / {total_beats:02d}", font=f_tag, fill=(148, 163, 184))

    # Centered big caption/script line
    wrapped = textwrap.wrap(caption, width=40)[:4]
    y = 250
    for line in wrapped:
        bbox = draw.textbbox((0, 0), line, font=f_topic if len(wrapped) <= 2 else f_cap)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        draw.text(((W - lw) // 2, y), line, font=f_topic if len(wrapped) <= 2 else f_cap, fill=(248, 250, 252))
        y += lh + 22

    # Clean subtle source watermark in lower-left instead of duplicate truncated text
    draw.text((64, H - 42), "VERIFRAME  •  VERIFIED BRIEFING", font=f_meta, fill=(148, 163, 184))

    # Progress bar along very bottom edge
    prog_w = int(W * (beat_index / max(1, total_beats)))
    draw.rectangle([0, H - 6, prog_w, H], fill=(56, 189, 248))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return out_png


def render_upgraded_briefing_mp4(
    run_dir: str = "runs/e2e_upgraded_quantum_valley",
    language: str = "en",
) -> dict:
    """Render video_dealing.json into a visual 1280x720 MP4 + SRT using Pillow cards, Ken Burns zoompan, edge-tts, and FFmpeg."""
    import asyncio
    import shutil
    import subprocess

    out_dir = Path(run_dir) / "output"
    deal_path = out_dir / "video_dealing.json"
    if not deal_path.exists():
        raise FileNotFoundError(f"Missing {deal_path}; run run_upgraded_briefing first.")

    deal = json.loads(deal_path.read_text(encoding="utf-8"))
    topic = str(deal.get("topic") or "Briefing")
    beats = deal.get("script_beats", [])
    if not beats:
        raise ValueError("video_dealing.json has no script_beats.")

    voice_map = {
        "te": "te-IN-ShrutiNeural",
        "hi": "hi-IN-SwaraNeural",
        "ta": "ta-IN-PallaviNeural",
        "kn": "kn-IN-SapnaNeural",
        "ml": "ml-IN-SobhanaNeural",
        "en": "en-IN-NeerjaNeural",
    }
    voice = voice_map.get((language or "en").lower(), voice_map["en"])
    beats_dir = out_dir / "upgraded_beats"
    beats_dir.mkdir(parents=True, exist_ok=True)

    # Pick up existing images, or fetch real CC/editorial photos filtered by Vision
    candidate_imgs = sorted(
        p for p in Path(run_dir).rglob("*")
        if p.suffix.lower() in (".jpg", ".jpeg", ".png") and "upgraded_beats" not in str(p) and p.stat().st_size > 15000
    )
    if not candidate_imgs:
        from veriframe.media.image_fetcher import fetch_topic_images
        candidate_imgs = fetch_topic_images(
            topic=topic,
            dest_dir=Path(run_dir) / "output" / "broll",
            max_images=6,
        )

    async def _tts(text: str, out_mp3: Path) -> None:
        import edge_tts
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(str(out_mp3))

    def _probe_dur(path: Path) -> float:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, check=True,
        )
        return max(1.5, float(res.stdout.strip() or "4.0"))

    def _fmt_srt_time(sec: float) -> str:
        ms = int(round((sec % 1) * 1000))
        s = int(sec) % 60
        m = (int(sec) // 60) % 60
        h = int(sec) // 3600
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    clip_paths = []
    srt_lines = []
    cursor = 0.0
    has_ffmpeg = shutil.which("ffmpeg") is not None

    for idx, beat in enumerate(beats, start=1):
        spoken = str(beat.get("spoken") or "").strip()
        if not spoken:
            continue
        mp3_path = beats_dir / f"beat_{idx:02d}.mp3"
        asyncio.run(_tts(spoken, mp3_path))
        dur = _probe_dur(mp3_path)

        srt_lines.append(f"{idx}\n{_fmt_srt_time(cursor)} --> {_fmt_srt_time(cursor + dur)}\n{spoken}\n")
        cursor += dur

        if has_ffmpeg:
            bg_img = candidate_imgs[(idx - 1) % len(candidate_imgs)] if candidate_imgs else None
            card_png = beats_dir / f"beat_{idx:02d}_card.png"
            _render_editorial_card_png(
                out_png=card_png,
                tag=str(beat.get("tag", "BEAT")),
                topic=topic,
                caption=spoken,
                beat_index=idx,
                total_beats=len(beats),
                bg_image_path=bg_img,
            )

            clip_path = beats_dir / f"beat_{idx:02d}.mp4"
            frames = max(24, int(round(dur * 24)))
            if idx % 2 == 1:
                zp = f"zoompan=z='min(zoom+0.0012,1.08)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24"
            else:
                zp = f"zoompan=z='if(lte(zoom,1.0),1.08,max(1.001,zoom-0.0012))':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24"

            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(card_png),
                "-i", str(mp3_path),
                "-vf", zp,
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                "-shortest",
                str(clip_path),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            clip_paths.append(clip_path)

    srt_path = out_dir / "veriframe_upgraded.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    mp4_path = out_dir / "veriframe_upgraded.mp4"
    if has_ffmpeg and clip_paths:
        concat_file = beats_dir / "concat.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
            encoding="utf-8",
        )
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(mp4_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    return {
        "mp4_path": str(mp4_path) if mp4_path.exists() else None,
        "srt_path": str(srt_path),
        "total_duration_sec": round(cursor, 2),
        "beats_rendered": len(clip_paths),
        "images_used": len(candidate_imgs),
        "voice": voice,
    }
