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

    scraper = web_scraper_fn or (lambda _t: [])
    ingested = run_parallel_dual_ingestion(topic=topic, web_scraper_fn=scraper, language=language, max_feeds=20)
    extracted_claims = []
    for tree in ingested["all_source_trees"]:
        for item in tree.get("items", []):
            title = str(item.get("title") or "").strip()
            summary = str(item.get("summary") or "").strip()
            stmt = title if len(title) > 25 else summary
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


def render_upgraded_briefing_mp4(
    run_dir: str = "runs/e2e_upgraded_quantum_valley",
    language: str = "en",
) -> dict:
    """Render video_dealing.json into a fast-cut 1280x720 MP4 + SRT using edge-tts and FFmpeg."""
    import asyncio
    import shutil
    import subprocess
    from pathlib import Path

    out_dir = Path(run_dir) / "output"
    deal_path = out_dir / "video_dealing.json"
    if not deal_path.exists():
        raise FileNotFoundError(f"Missing {deal_path}; run run_upgraded_briefing first.")

    deal = json.loads(deal_path.read_text(encoding="utf-8"))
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

    # 1. Generate audio per beat using edge-tts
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
            # Build a dark minimalist beat clip with subtle motion matching alternating cut direction
            clip_path = beats_dir / f"beat_{idx:02d}.mp4"
            color = "0x0f172a" if idx % 2 == 1 else "0x111827"
            safe_txt = f"[{beat.get('tag', 'BEAT')}]".replace("'", "")
            font_candidates = [
                Path("C:/Windows/Fonts/segoeui.ttf"),
                Path("C:/Windows/Fonts/arial.ttf"),
                Path("C:/Windows/Fonts/calibri.ttf"),
            ]
            font_path = next((fp for fp in font_candidates if fp.exists()), None)
            if font_path is not None:
                fp_esc = font_path.as_posix().replace(":", "\\:")
                vf = (
                    f"drawbox=x=60:y=60:w=1160:h=600:color=white@0.06:t=2,"
                    f"drawtext=fontfile='{fp_esc}':text='{safe_txt}':fontcolor=0x38bdf8:fontsize=28:x=96:y=100"
                )
            else:
                vf = "drawbox=x=60:y=60:w=1160:h=600:color=white@0.06:t=2"
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"color=c={color}:s=1280x720:d={dur:.2f}:r=24",
                "-i", str(mp3_path),
                "-vf", vf,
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
        "voice": voice,
    }
