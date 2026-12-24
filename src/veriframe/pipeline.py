from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from veriframe.agents.evidence_builder import build_two_pass_evidence_graph
from veriframe.config.router import resolve_backend_plan
from veriframe.media.visual_renderer import render_evidence_video


def run_veriframe_pipeline(
    topic: str,
    run_dir: str | Path,
    style_preset: str = "news",
    max_sources_pass1: int = 12,
    max_sources_pass2: int = 8,
    max_child_links_per_source: int = 2,
    motto: str | None = None,
    hitl_review: bool = False,
) -> dict:
    t0 = time.time()
    out_root = Path(run_dir)
    temp_dir = out_root / "temp_evidence"
    out_dir = out_root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = resolve_backend_plan(style_preset=style_preset)
    graph = build_two_pass_evidence_graph(
        topic=topic,
        temp_evidence_dir=temp_dir,
        plan=plan,
        max_sources_pass1=max_sources_pass1,
        max_sources_pass2=max_sources_pass2,
        max_child_links_per_source=max_child_links_per_source,
        motto=motto,
    )

    contested = [c for c in graph.verified_claims if c.verification_status == "CONTESTED"]
    if hitl_review and contested:
        print(f"\n[HITL] {len(contested)} CONTESTED claim(s) flagged for review:")
        for c in contested[:5]:
            print(f"  - ({c.category}) {c.statement}")
        ans = input("[HITL] Continue to render? [Y/n]: ").strip().lower()
        if ans == "n":
            raise SystemExit("Aborted by HITL review.")

    mp4, srt = render_evidence_video(graph, plan, out_dir)
    elapsed = round(time.time() - t0, 2)

    src_counts = dict(Counter(t.status for t in graph.source_trees))
    claim_counts = dict(Counter(c.verification_status for c in graph.verified_claims))
    failed_domains = sorted(
        {t.domain for t in graph.source_trees if t.status != "OK" and t.domain}
    )

    telemetry = {
        "topic": topic,
        "style_preset": plan.style_preset,
        "motto": graph.motto,
        "elapsed_sec": elapsed,
        "total_sources": len(graph.source_trees),
        "source_statuses": src_counts,
        "failed_or_blocked_domains": failed_domains,
        "claim_statuses": claim_counts,
        "expanded_search_queries": graph.expanded_search_queries,
        "mp4_path": str(mp4),
        "mp4_size_kb": mp4.stat().st_size // 1024 if mp4.exists() else 0,
        "srt_path": str(srt),
    }

    telemetry_path = out_dir / "telemetry.json"
    telemetry_path.write_text(json.dumps(telemetry, indent=2), encoding="utf-8")
    return telemetry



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
    from veriframe.pipeline.parallel_orchestrator import (
        persist_top_context_and_video_dealing,
        run_parallel_dual_ingestion,
    )

    scraper = web_scraper_fn or (lambda _t: [])
    ingested = run_parallel_dual_ingestion(topic=topic, web_scraper_fn=scraper, language=language, max_feeds=20)
    beats = build_high_retention_beats(topic=topic, claims=[], max_beats=4)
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
