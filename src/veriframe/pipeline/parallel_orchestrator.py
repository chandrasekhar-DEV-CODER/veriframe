from veriframe.config.providers import resolve_engine_overrides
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
    from veriframe.research.deep_crawler import deep_scrape_topic
    from veriframe.research.deep_analyzer import build_research_dossier
    from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script

    out_dir = Path(run_dir) / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    articles = deep_scrape_topic(topic, max_articles=18)
    dossier = build_research_dossier(topic, articles, out_path=out_dir / "research_dossier.json")
    dealing_path = out_dir / "video_dealing.json"
    import time, uuid
    run_nonce = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
    write_deep_documentary_script(dossier, out_path=dealing_path, run_nonce=run_nonce)
    return {
        "run_dir": str(run_dir),
        "research_dossier_path": str(out_dir / "research_dossier.json"),
        "video_dealing_path": str(dealing_path),
        "sources_analyzed": len(articles),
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
    """Render a clean 1280x720 documentary frame: full-bleed photo + minimal top pill + crisp lower-third strap."""
    import textwrap
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1280, 720
    if bg_image_path and bg_image_path.exists():
        img = Image.open(bg_image_path).convert("RGB")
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
        # Subtle bottom gradient scrim ONLY (keeps photo clear and vivid)
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(grad)
        for y in range(int(H * 0.55), H):
            alpha = int(215 * ((y - H * 0.55) / (H * 0.45)))
            gdraw.line([(0, y), (W, y)], fill=(6, 10, 20, alpha))
        img = Image.alpha_composite(img.convert("RGBA"), grad).convert("RGB")
    else:
        palettes = [(12, 19, 36), (16, 22, 34), (10, 24, 34), (18, 16, 30)]
        img = Image.new("RGB", (W, H), palettes[(beat_index - 1) % len(palettes)])

    draw = ImageDraw.Draw(img)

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

    f_tag = _font(18, bold=True)
    f_cap = _font(30, bold=True)
    f_meta = _font(16, bold=False)

    # Top-left minimal editorial badge
    label = tag.upper().replace("_", " ")
    lb = draw.textbbox((0, 0), label, font=f_tag)
    lw = lb[2] - lb[0]
    draw.rounded_rectangle([36, 30, 36 + lw + 28, 66], radius=6, fill=(14, 165, 233))
    draw.text((50, 37), label, font=f_tag, fill=(255, 255, 255))

    # Top-right subtle brand watermark
    draw.text((W - 150, 38), "VERIFRAME", font=f_tag, fill=(226, 232, 240))

    # Clean lower-third headline strap (leaves center photo unobstructed)
    wrapped = textwrap.wrap(caption, width=58)[:2]
    strap_h = 56 + len(wrapped) * 38
    y_top = H - strap_h - 32
    draw.rectangle([36, y_top, 44, H - 32], fill=(56, 189, 248))
    ty = y_top + 6
    for line in wrapped:
        draw.text((60, ty), line, font=f_cap, fill=(248, 250, 252))
        ty += 38
    draw.text((60, H - 56), topic.upper()[:48], font=f_meta, fill=(148, 163, 184))

    # Thin progress line at very bottom
    prog_w = int(W * (beat_index / max(1, total_beats)))
    draw.rectangle([0, H - 5, prog_w, H], fill=(56, 189, 248))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return out_png


import re as _re


def _keyword_score(media_path: Path, sentence: str) -> int:
    """Score how closely a media filename matches key concepts in the active narration sentence."""
    stem = _re.sub(r"[^a-z0-9]+", " ", media_path.stem.lower())
    tokens = {
        w for w in _re.findall(r"[a-z]{3,}", sentence.lower())
        if w not in {"the", "and", "for", "with", "from", "that", "this", "into", "are", "was", "has"}
    }
    return sum(1 for tok in tokens if tok in stem)


def select_visual_for_sentence(
    sentence: str,
    pool: list[Path],
    recent_ids: list[str],
    cooldown: int = 4,
) -> Path | None:
    """Pick a non-repeating visual that best fits the current sentence, respecting cooldown."""
    if not pool:
        return None
    fresh = [p for p in pool if str(p.resolve()) not in recent_ids[-cooldown:]]
    candidates = fresh if fresh else pool
    ranked = sorted(candidates, key=lambda p: _keyword_score(p, sentence), reverse=True)
    chosen = ranked[0]
    recent_ids.append(str(chosen.resolve()))
    return chosen


def _collect_presenter_clips(run_dir: str | Path) -> list[Path]:
    """Collect real presenter video clips from media/presenter or the run directory."""
    found: list[Path] = []
    presenter_dir = Path("media/presenter")
    if presenter_dir.is_dir():
        for ext in ("*.mp4", "*.mov", "*.mkv", "*.webm"):
            found.extend(presenter_dir.glob(ext))
    run_path = Path(run_dir)
    if run_path.exists():
        for ext in ("presenter*.mp4", "presenter*.mov"):
            found.extend(run_path.rglob(ext))
    unique_clips: dict[Path, Path] = {}
    for clip in found:
        if clip.is_file() and clip.stat().st_size > 50_000:
            unique_clips[clip.resolve()] = clip
    return sorted(unique_clips.values())


def _render_lower_third_overlay_png(
    out_png: Path,
    tag: str,
    topic: str,
    caption: str,
    beat_index: int,
    total_beats: int,
    show_brand: bool = False,
    show_beat_tag: bool = False,
    show_lower_third: bool = False,
) -> Path:
    """Render a transparent 1280x720 overlay PNG. Draws NOTHING unless the caller opts in."""
    import textwrap
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1280, 720
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not (show_brand or show_beat_tag or show_lower_third):
        out_png.parent.mkdir(parents=True, exist_ok=True)
        overlay.save(out_png)
        return out_png

    draw = ImageDraw.Draw(overlay)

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

    f_tag = _font(17, bold=True)
    f_cap = _font(28, bold=True)
    f_meta = _font(15, bold=False)

    if show_beat_tag:
        label = tag.upper().replace("_", " ")
        lb = draw.textbbox((0, 0), label, font=f_tag)
        lw = lb[2] - lb[0]
        draw.rounded_rectangle([34, 28, 34 + lw + 26, 62], radius=6, fill=(14, 165, 233, 235))
        draw.text((47, 35), label, font=f_tag, fill=(255, 255, 255, 255))

    if show_brand:
        draw.rounded_rectangle([W - 156, 28, W - 36, 60], radius=6, fill=(10, 15, 28, 195))
        draw.text((W - 142, 35), "VERIFRAME", font=f_tag, fill=(226, 232, 240, 255))

    if show_lower_third:
        for y in range(int(H * 0.62), H):
            alpha = int(215 * ((y - H * 0.62) / (H * 0.38)))
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, alpha))
        wrapped = textwrap.wrap(caption, width=56)[:2]
        strap_h = 46 + len(wrapped) * 34
        y_top = max(80, H - strap_h - 28)
        draw.rectangle([36, y_top, 43, H - 28], fill=(56, 189, 248, 255))
        ty = y_top + 4
        for line in wrapped:
            draw.text((60, ty), line, font=f_cap, fill=(248, 250, 252, 255))
            ty += 34
        draw.text((60, H - 52), topic.upper()[:52], font=f_meta, fill=(148, 163, 184, 255))
        prog_w = int(W * (beat_index / max(1, total_beats)))
        draw.rectangle([0, H - 5, prog_w, H], fill=(56, 189, 248, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_png)
    return out_png


def _probe_media_seconds(media_path: Path) -> float:
    import subprocess
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
        ).strip()
        val = float(out)
        return val if val > 0 else 0.0
    except Exception:
        return 0.0



def _synthesize_beat_audio_with_retry(spoken: str, mp3_path: Path, tts_fn, probe_fn, retries: int = 1) -> float:
    import asyncio
    """Run TTS synthesis and validate the resulting MP3 duration, retrying once on corrupt/empty output."""
    last_dur = 0.0
    for attempt in range(retries + 1):
        try:
            asyncio.run(tts_fn(spoken, mp3_path))
            if mp3_path.exists() and mp3_path.stat().st_size > 256:
                dur = float(probe_fn(mp3_path) or 0.0)
                if dur > 0.1:
                    return dur
                last_dur = dur
        except Exception:
            if attempt >= retries:
                raise
    return last_dur



def _fetch_media_for_beat_queries(queries: list[str], fallback_topic: str = "", run_dir: Path | None = None) -> list[str]:
    """
    Use a beat's planned visual_queries to fetch or discover candidate media paths
    via existing stock/media search helpers when available, returning non-empty paths.
    """
    effective_queries = [str(q).strip() for q in (queries or []) if str(q).strip()]
    if not effective_queries and fallback_topic:
        effective_queries = [str(fallback_topic).strip()]
    if not effective_queries:
        return []

    collected: list[str] = []
    try:
        import importlib
        for mod_name in ("veriframe.media.stock_fetcher", "veriframe.media.media_fetcher", "veriframe.media.visual_manifest"):
            try:
                mod = importlib.import_module(mod_name)
            except Exception:
                continue
            for fn_name in ("fetch_stock_media", "search_stock_media", "fetch_media_for_queries", "get_media_for_query"):
                fn = getattr(mod, fn_name, None)
                if callable(fn):
                    for q in effective_queries[:2]:
                        try:
                            res = fn(q, run_dir=run_dir) if "run_dir" in fn.__code__.co_varnames else fn(q)
                            if isinstance(res, (list, tuple)):
                                for item in res:
                                    p_str = item.get("path") if isinstance(item, dict) else str(item)
                                    if p_str and p_str not in collected:
                                        collected.append(p_str)
                            elif isinstance(res, dict) and res.get("path"):
                                p_str = str(res["path"])
                                if p_str not in collected:
                                    collected.append(p_str)
                        except Exception:
                            continue
                    if collected:
                        return collected
    except Exception:
        pass
    return collected


def _select_beat_visual_pool(
    beat_idx: int,
    beat_fetched_media: dict[int, list[str]] | None,
    shared_pool: list,
) -> list:
    """
    Prioritize a beat's own fetched media paths when present and existing on disk,
    followed by the shared/run visual pool (deduplicated, preserving order).
    """
    prioritized = []
    seen = set()

    for p in (beat_fetched_media or {}).get(beat_idx, []):
        p_str = str(p).strip()
        if p_str and p_str not in seen:
            seen.add(p_str)
            prioritized.append(p)

    for p in shared_pool or []:
        p_str = str(p).strip()
        if p_str and p_str not in seen:
            seen.add(p_str)
            prioritized.append(p)

    return prioritized


def _extract_beat_visual_queries(beats: list, fallback_topic: str = "") -> dict[int, list[str]]:
    """Map 1-based beat index to planned visual_queries list with safe fallback."""
    out: dict[int, list[str]] = {}
    clean_topic = str(fallback_topic or "").strip()
    for idx, b in enumerate(beats or [], start=1):
        if isinstance(b, dict):
            vq = b.get("visual_queries")
            if isinstance(vq, list) and vq:
                cleaned = [str(q).strip() for q in vq if str(q).strip()]
                if cleaned:
                    out[idx] = cleaned
                    continue
        out[idx] = [clean_topic] if clean_topic else []
    return out


def render_upgraded_briefing_mp4(run_dir: str = "runs/e2e_upgraded_quantum_valley",
    language: str = "en",
    cut_duration_sec: float = 3.0,
    show_brand: bool = False,
    show_beat_tag: bool = False,
    show_lower_third: bool = False,
    use_veo: bool | None = None,
    engine_overrides: dict | None = None,) -> dict:
    """
    Render video_dealing.json into 1280x720 MP4 + SRT using:
    - Real motion video clips (media/presenter/ first, then broll_video/ Wikimedia/Pexels clips)
    - 20-image non-repeating B-roll stills with alternating Ken Burns zoompan
    - Crisp lower-third HUD overlay + zero-cost edge-tts narration
    """
    import asyncio
    import math
    import shutil
    import subprocess

    out_dir = Path(run_dir) / "output"
    deal_path = out_dir / "video_dealing.json"
    if not deal_path.exists():
        raise FileNotFoundError(f"Missing {deal_path}; run run_upgraded_briefing first.")

    deal = json.loads(deal_path.read_text(encoding="utf-8"))
    topic = str(deal.get("topic") or "Briefing")
    beats = deal.get("beats") or deal.get("script_beats") or []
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

    _resolved_engine = resolve_engine_overrides(engine_overrides)
    if language == 'en' and _resolved_engine.get('tts_voice'):
        _override_voice = _resolved_engine['tts_voice']
    else:
        _override_voice = None
    presenter_clips = _collect_presenter_clips(run_dir)

    motion_clips = sorted(
        p for p in Path(run_dir).rglob("clip_*.*")
        if p.is_file() and p.suffix.lower() in (".mp4", ".webm", ".ogv") and p.stat().st_size > 100_000
    )
    if not motion_clips:
        from veriframe.media.video_fetcher import fetch_stock_video_clips
        motion_clips = fetch_stock_video_clips(topic, out_dir / "broll_video", max_clips=6)

    candidate_imgs = sorted(
        p for p in Path(run_dir).rglob("*")
        if p.suffix.lower() in (".jpg", ".jpeg", ".png") and "upgraded_beats" not in str(p) and p.stat().st_size > 20000
    )
    if len(candidate_imgs) < 16:
        from veriframe.media.image_fetcher import fetch_topic_images
        fetched = fetch_topic_images(topic=topic, dest_dir=out_dir / "broll", max_images=20)
        seen = {p.resolve() for p in candidate_imgs}
        for fp in fetched:
            if fp.resolve() not in seen:
                candidate_imgs.append(fp)

    veo_clips_generated = 0
    import os as _os
    from veriframe.media.open_video_router import generate_beat_clip_with_router, is_video_api_approved
    _has_api_key = bool(_os.getenv('GEMINI_API_KEY', '').strip() or _os.getenv('GOOGLE_CLOUD_PROJECT', '').strip())
    _auto_veo = _has_api_key and is_video_api_approved(use_veo)
    _run_topic = str(locals().get('topic') or '').strip()
    if _auto_veo:
        veo_dir = out_dir / 'broll_video'
        for b_idx, beat in enumerate(beats, start=1):
            spoken_line = str(beat.get('spoken') or '').strip()
            if not spoken_line:
                continue
            ref_img = candidate_imgs[b_idx - 1] if (b_idx - 1) < len(candidate_imgs) else None
            veo_prompt = f'Cinematic documentary b-roll, clean realistic visuals, no text overlays, no watermarks: {_run_topic}. {spoken_line}'
            out_veo = veo_dir / f'clip_veo_{b_idx:02d}.mp4'
            res_clip, _route = generate_beat_clip_with_router(
                veo_prompt,
                out_veo,
                reference_image=ref_img,
                allow_api=_auto_veo,
            )
            if res_clip is not None:
                veo_clips_generated += 1
                motion_clips.insert(0, res_clip)


    from veriframe.media.visual_manifest import VisualManifest
    from veriframe.media.vision_filter import is_blocked_by_name_or_text, is_slide_or_ui_frame

    manifest = VisualManifest(out_dir / "used_visual_manifest.json")
    if "candidate_imgs" in locals():
        from veriframe.media.verification_router import verify_asset_with_priority
        _filtered_imgs = []
        for _img_p in candidate_imgs:
            _v = verify_asset_with_priority(
                topic=str(locals().get("topic") or "").strip(),
                claim_or_caption=_img_p.stem.replace("_", " "),
                image_path=_img_p,
            )
            if _v.get("passed"):
                _filtered_imgs.append(_img_p)
        if _filtered_imgs:
            candidate_imgs = _filtered_imgs
        candidate_imgs = [
            p for p in candidate_imgs
            if not is_blocked_by_name_or_text(p.name) and not is_slide_or_ui_frame(p)
        ]
    if "motion_clips" in locals():
        motion_clips = [
            p for p in motion_clips
            if not is_blocked_by_name_or_text(p.name)
        ]

    async def _tts(text: str, out_mp3: Path) -> None:
        import edge_tts
        communicate = edge_tts.Communicate(text, voice, rate="+8%")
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
    img_cursor = 0
    vid_cursor = 0
    pres_cursor = 0
    total_cuts = 0
    motion_cuts_used = 0
    has_ffmpeg = shutil.which("ffmpeg") is not None

    _beat_visual_queries = _extract_beat_visual_queries(beats, fallback_topic=topic)
    _beat_fetched_media: dict[int, list[str]] = {
        _b_idx: _fetch_media_for_beat_queries(_qs, fallback_topic=topic, run_dir=Path(run_dir))
        for _b_idx, _qs in _beat_visual_queries.items()
    }
    for idx, beat in enumerate(beats, start=1):
        _beat_pool = _select_beat_visual_pool(idx, _beat_fetched_media, candidate_imgs if 'candidate_imgs' in locals() else [])

        spoken = str(beat.get("spoken") or "").strip()
        caption = str(beat.get("caption") or spoken).strip()
        use_pres = bool(beat.get("use_presenter", False))
        if not spoken:
            continue

        mp3_path = beats_dir / f"beat_{idx:02d}.mp3"
        dur = _synthesize_beat_audio_with_retry(spoken, mp3_path, _tts, _probe_dur, retries=1)

        srt_lines.append(f"{idx}\n{_fmt_srt_time(cursor)} --> {_fmt_srt_time(cursor + dur)}\n{spoken}\n")
        cursor += dur

        if has_ffmpeg:
            overlay_png = beats_dir / f"beat_{idx:02d}_hud.png"
            _render_lower_third_overlay_png(
                out_png=overlay_png,
                tag=str(beat.get("tag", "BEAT")),
                topic=topic,
                caption=caption,
                beat_index=idx,
                total_beats=len(beats),
                show_brand=show_brand,
                show_beat_tag=show_beat_tag,
                show_lower_third=show_lower_third,
            )

            n_cuts = max(1, math.ceil(dur / cut_duration_sec))
            sub_dur = dur / n_cuts
            sub_clips = []

            for c_idx in range(n_cuts):
                total_cuts += 1
                sub_mp4 = beats_dir / f"beat_{idx:02d}_cut_{c_idx + 1:02d}.mp4"

                chosen_video = None
                if use_pres and c_idx == 0 and presenter_clips:
                    chosen_video = presenter_clips[pres_cursor % len(presenter_clips)]
                    pres_cursor += 1
                elif motion_clips and (c_idx % 2 == 0 or not candidate_imgs):
                    chosen_video = (
                        manifest.pick_next(motion_clips, total_cuts, is_video=True, cooldown=2)
                        if len(motion_clips) > 3 else motion_clips[vid_cursor % len(motion_clips)]
                    )
                    vid_cursor += 1

                if chosen_video is not None:
                    motion_cuts_used += 1
                    try:
                        manifest._record(Path(str(chosen_video)), total_cuts, is_video=True)
                    except Exception:
                        pass
                    fc = (
                        "[0:v]scale=1280:720:force_original_aspect_ratio=increase,"
                        "crop=1280:720,fps=24,setsar=1[bg];"
                        "[1:v]scale=1280:720,format=rgba[hud];"
                        "[bg][hud]overlay=0:0:format=auto,format=yuv420p[outv]"
                    )
                    subprocess.run(
                        [
                            "ffmpeg", "-y",
                            "-ss", f"{((total_cuts * 7) % 30):.1f}",
                            "-stream_loop", "-1", "-i", str(chosen_video),
                            "-i", str(overlay_png),
                            "-filter_complex", fc,
                            "-map", "[outv]",
                            "-t", f"{sub_dur:.3f}",
                            "-an",
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                            str(sub_mp4),
                        ],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                else:
                    _active_pool = _beat_pool if ('_beat_pool' in locals() and _beat_pool) else candidate_imgs
                    _raw_bg = (
                        manifest.pick_next(_active_pool, total_cuts, is_video=False, cooldown=2)
                        if len(_active_pool) > 4 else (_active_pool[(img_cursor + c_idx) % len(_active_pool)] if _active_pool else None)
                    )
                    if _raw_bg is not None and len(_active_pool) <= 4:
                        try:
                            manifest._record(Path(str(_raw_bg)), total_cuts, is_video=False)
                        except Exception:
                            pass
                    img_cursor += 1
                    bg_img = str(_raw_bg) if (_raw_bg and Path(str(_raw_bg)).is_file() and Path(str(_raw_bg)).stat().st_size > 0) else None
                    frames = max(24, int(round(sub_dur * 24)))
                    if (total_cuts % 2) == 1:
                        zp = (
                            f"scale=1600:900,zoompan=z='min(zoom+0.0025,1.14)':d={frames}:"
                            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24,setsar=1"
                        )
                    else:
                        zp = (
                            f"scale=1600:900,zoompan=z='if(lte(zoom,1.0),1.14,max(1.001,zoom-0.0025))':d={frames}:"
                            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24,setsar=1"
                        )
                    fc = (
                        f"[0:v]{zp}[bg];"
                        "[1:v]scale=1280:720,format=rgba[hud];"
                        "[bg][hud]overlay=0:0:format=auto,format=yuv420p[outv]"
                    )
                    bg_input_args = (
                        ["-loop", "1", "-i", str(bg_img)]
                        if bg_img
                        else ["-f", "lavfi", "-i", f"color=c=0x0b1220:s=1280x720:r=24:d={max(1.0, sub_dur + 1.0):.3f}"]
                    )
                    try:
                        subprocess.run(
                            [
                                "ffmpeg", "-y",
                                *bg_input_args,
                                "-i", str(overlay_png),
                                "-filter_complex", fc,
                                "-map", "[outv]",
                                "-t", f"{sub_dur:.3f}",
                                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                                str(sub_mp4),
                            ],
                            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                    except subprocess.CalledProcessError:
                        static_bg_args = ["-f", "lavfi", "-i", f"color=c=0x0b1220:s=1280x720:r=24:d={max(1.0, sub_dur + 1.0):.3f}"]
                        static_fc = (
                            "[0:v]scale=1280:720,setsar=1[bg];"
                            "[1:v]scale=1280:720,format=rgba[hud];"
                            "[bg][hud]overlay=0:0:format=auto,format=yuv420p[outv]"
                        )
                        subprocess.run(
                            [
                                "ffmpeg", "-y",
                                *static_bg_args,
                                "-i", str(overlay_png),
                                "-filter_complex", static_fc,
                                "-map", "[outv]",
                                "-t", f"{sub_dur:.3f}",
                                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                                str(sub_mp4),
                            ],
                            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                sub_clips.append(sub_mp4)

            sub_list = beats_dir / f"beat_{idx:02d}_concat.txt"
            sub_list.write_text(
                "\n".join(f"file '{p.resolve().as_posix()}'" for p in sub_clips),
                encoding="utf-8",
            )
            beat_video = beats_dir / f"beat_{idx:02d}_video.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(sub_list), "-c", "copy", str(beat_video)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

            clip_path = beats_dir / f"beat_{idx:02d}.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-i", str(beat_video),
                    "-i", str(mp3_path),
                    "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                    "-shortest",
                    str(clip_path),
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            clip_paths.append(clip_path)

    srt_path = out_dir / "veriframe_upgraded.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    manifest.save()
    
    mp4_path = out_dir / "veriframe_upgraded.mp4"
    if has_ffmpeg and clip_paths:
        concat_file = beats_dir / "concat.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
            encoding="utf-8",
        )
        subprocess.run(
            (
        lambda _dur: [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
            *(["-t", f"{_dur:.3f}"] if _dur > 1.0 else []),
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k",
            str(mp4_path),
        ]
    )(sum(_probe_media_seconds(p) for p in mp3_paths) if "mp3_paths" in locals() else 0.0),
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    return {
        "mp4_path": str(mp4_path) if mp4_path.exists() else None,
        "srt_path": str(srt_path),
        "total_duration_sec": round(cursor, 2),
        "beats_rendered": len(clip_paths),
        "total_cuts": total_cuts,
        "motion_cuts_used": motion_cuts_used,
        "veo_clips_generated": veo_clips_generated,
        "presenter_clips_available": len(presenter_clips),
        "images_used": len(candidate_imgs),
        "voice": voice,
    }
