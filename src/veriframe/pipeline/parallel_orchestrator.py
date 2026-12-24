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
