from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from veriframe.pipeline import run_veriframe_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="veriframe",
        description="Multi-source investigative news-to-video briefing engine",
    )
    parser.add_argument("topic", help="Topic or question to investigate")
    parser.add_argument(
        "--style",
        default="news",
        choices=["news", "2d_cartoon", "3d_stylized", "historic"],
        help="FFmpeg visual grading preset",
    )
    parser.add_argument("--pass1", type=int, default=12, help="Max sources in pass 1")
    parser.add_argument("--pass2", type=int, default=8, help="Max sources in pass 2")
    parser.add_argument("--children", type=int, default=2, help="Max child links per source")
    parser.add_argument("--motto", default=None, help="Custom investigation thesis/motto")
    parser.add_argument("--hitl", action="store_true", help="Pause to review CONTESTED claims")
    parser.add_argument("--run-dir", default=None, help="Optional output run directory")
    args = parser.parse_args()

    slug = re.sub(r"[^a-z0-9]+", "_", args.topic.lower()).strip("_")[:36] or "briefing"
    run_dir = Path(args.run_dir) if args.run_dir else Path("runs") / f"{slug}_{int(time.time())}"

    telemetry = run_veriframe_pipeline(
        topic=args.topic,
        run_dir=run_dir,
        style_preset=args.style,
        max_sources_pass1=args.pass1,
        max_sources_pass2=args.pass2,
        max_child_links_per_source=args.children,
        motto=args.motto,
        hitl_review=args.hitl,
    )
    print(json.dumps(telemetry, indent=2))


if __name__ == "__main__":
    main()
