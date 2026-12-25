from __future__ import annotations

import argparse
import json
import time
from veriframe.config.device_llm import detect_device_profile, ensure_ollama_model
from veriframe.pipeline.daily_live_runner import run_daily_live_briefing
from veriframe.pipeline.topic_discovery import discover_trending_topics


def main() -> None:
    parser = argparse.ArgumentParser(
        description="VeriFrame end-to-end live news-to-video briefing runner"
    )
    parser.add_argument("--topic", default=None, help="Live news topic to crawl and verify")
    parser.add_argument(
        "--auto-topic",
        action="store_true",
        help="Automatically discover the top trending topic from free RSS feeds",
    )
    parser.add_argument(
        "--category",
        default="india_tech",
        choices=["india_tech", "india_policy", "global", "all"],
        help="RSS category used with --auto-topic (default: india_tech)",
    )
    parser.add_argument("--run-dir", default=None, help="Optional output run directory")
    parser.add_argument("--lang", default="en", help="Output language code (default: en)")
    parser.add_argument("--max-pages", type=int, default=16, help="Max unique articles to crawl")
    parser.add_argument("--max-hops", type=int, default=2, help="Recursive crawl depth")
    parser.add_argument(
        "--auto-download-llm",
        action="store_true",
        help="Automatically pull recommended Ollama model if missing",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="Render final MP4 + SRT after script generation",
    )
    args = parser.parse_args()

    topic = args.topic
    discovery_sec = 0.0
    if args.auto_topic or not topic:
        t_disc = time.perf_counter()
        disc = discover_trending_topics(category=args.category, max_results=5)
        discovery_sec = round(time.perf_counter() - t_disc, 2)
        if not disc.get("top_topic"):
            raise SystemExit(f"No trending topics discovered for category={args.category}. Feed status: {disc.get('feed_status')}")
        topic = disc["top_topic"]["topic"]
        print(json.dumps({"auto_topic_selected": topic, "discovery_sec": discovery_sec, "feed_status": disc.get("feed_status")}, indent=2))

    device = detect_device_profile()
    llm_check = ensure_ollama_model(device.llm_model, auto_download=args.auto_download_llm)
    print(json.dumps({"device_tier": device.tier, "llm": device.llm_model, "llm_check": llm_check}, indent=2))

    result = run_daily_live_briefing(
        topic=topic,
        run_dir=args.run_dir,
        language=args.lang,
        max_pages=args.max_pages,
        max_hops=args.max_hops,
        auto_download_llm=args.auto_download_llm,
        render_mp4=args.render,
    )
    if discovery_sec and isinstance(result.get("stage_timings_sec"), dict):
        result["stage_timings_sec"]["topic_discovery_sec"] = discovery_sec
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
