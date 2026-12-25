from __future__ import annotations

import argparse
import json
from veriframe.config.device_llm import detect_device_profile, ensure_ollama_model
from veriframe.pipeline.daily_live_runner import run_daily_live_briefing


def main() -> None:
    parser = argparse.ArgumentParser(
        description="VeriFrame end-to-end live news-to-video briefing runner"
    )
    parser.add_argument("--topic", required=True, help="Live news topic to crawl and verify")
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

    device = detect_device_profile()
    llm_check = ensure_ollama_model(device.llm_model, auto_download=args.auto_download_llm)
    print(json.dumps({"device_tier": device.tier, "llm": device.llm_model, "llm_check": llm_check}, indent=2))

    result = run_daily_live_briefing(
        topic=args.topic,
        run_dir=args.run_dir,
        language=args.lang,
        max_pages=args.max_pages,
        max_hops=args.max_hops,
        auto_download_llm=args.auto_download_llm,
        render_mp4=args.render,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
