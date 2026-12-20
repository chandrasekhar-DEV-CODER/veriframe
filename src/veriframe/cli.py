import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from veriframe.agents.research_agent import decompose_queries, fetch_rss_sources
from veriframe.state.models import ClaimNode, MediaAsset, SourceDoc
from veriframe.storage.cache_store import CacheStore
from veriframe.workflows.pipeline_graph import build_pipeline_graph


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the veriframe multi-agent video pipeline")
    parser.add_argument("--prompt", required=True, help="Topic or news prompt")
    parser.add_argument("--run-id", default=None, help="Optional run identifier")
    parser.add_argument("--output-dir", default=None, help="Output directory for artifacts")
    parser.add_argument("--aspect", choices=["9:16", "16:9"], default="9:16")
    parser.add_argument("--fixture", type=str, default=None, help="Path to JSON fixture file")
    parser.add_argument("--replay", action="store_true", help="Use cached/fixture data without live network")
    parser.add_argument("--hitl", action="store_true", help="Mark HITL flag enabled in initial state")
    parser.add_argument("--depth", type=int, default=0, help="Recursive verification depth (0-5)")
    parser.add_argument("--live-expand", action="store_true", help="Allow live RSS fetching during recursive expansion")
    args = parser.parse_args()

    run_id = args.run_id or f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    out_dir = args.output_dir or str(Path("runs") / run_id)
    cache = CacheStore(replay_mode=args.replay)

    sources: list[SourceDoc] = []
    claims: list[ClaimNode] = []
    media_assets: list[MediaAsset] = []

    if args.fixture:
        raw = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        sources = [SourceDoc(**s) for s in raw.get("sources", [])]
        claims = [ClaimNode(**c) for c in raw.get("claims", [])]
        media_assets = [MediaAsset(**m) for m in raw.get("media_assets", [])]
    else:
        sources = fetch_rss_sources(args.prompt, cache=cache)
        top_ids = [s.source_id for s in sources[:2]]
        if top_ids:
            claims = [
                ClaimNode(
                    claim_id="c_live_1",
                    statement=f"Latest reporting on {args.prompt}: {sources[0].title}.",
                    claim_type="FACT",
                    horizon="IMMEDIATE",
                    entities=[args.prompt],
                    supporting_source_ids=top_ids,
                ),
                ClaimNode(
                    claim_id="c_live_2",
                    statement=f"Coverage highlights ongoing developments and drivers around {args.prompt}.",
                    claim_type="CAUSE",
                    horizon="NEAR_TERM",
                    entities=[args.prompt],
                    supporting_source_ids=top_ids,
                ),
                ClaimNode(
                    claim_id="c_live_3",
                    statement=f"Stakeholders and audiences tracking {args.prompt} should monitor verified updates.",
                    claim_type="AFFECTED_GROUP",
                    horizon="NEAR_TERM",
                    entities=[args.prompt],
                    supporting_source_ids=top_ids,
                    affected_groups=["General public", "Sector observers"],
                ),
            ]

    app = build_pipeline_graph()
    result = app.invoke(
        {
            "run_id": run_id,
            "output_dir": out_dir,
            "prompt": args.prompt,
            "aspect_mode": args.aspect,
            "target_duration_sec": 60,
            "hitl_enabled": args.hitl,
            "hitl_approved": not args.hitl,
            "replay_mode": args.replay,
            "max_depth": max(0, min(5, args.depth)),
            "expand_live": args.live_expand,
            "sub_queries": decompose_queries(args.prompt),
            "sources": sources,
            "claims": claims,
            "verified_claims": [],
            "media_assets": media_assets,
            "script": None,
            "audit_feedback": [],
            "script_retry_count": 0,
            "degraded_mode": False,
            "errors": [],
            "status": "RUNNING",
            "manifest": None,
        }
    )

    manifest = result.get("manifest")
    print(f"Run ID: {run_id}")
    print(f"Status: {result.get('status')}")
    if manifest:
        print(f"Manifest: {out_dir}/manifest.json")
        if manifest.output_video_path:
            print(f"Video:    {manifest.output_video_path}")
        if manifest.subtitles_path:
            print(f"SRT:      {manifest.subtitles_path}")
        if manifest.graph_snapshot_path:
            print(f"Graph:    {manifest.graph_snapshot_path}")


if __name__ == "__main__":
    main()
