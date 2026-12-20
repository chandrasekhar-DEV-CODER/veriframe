import json
from pathlib import Path
from typing import Literal

from langgraph.graph import END, StateGraph

from veriframe.agents.fact_verifier import verify_claims
from veriframe.agents.grounding_auditor import audit_script_grounding, trim_ungrounded_citations
from veriframe.agents.recursive_verifier import run_recursive_verification
from veriframe.agents.script_agent import generate_4beat_script
from veriframe.hygiene.bot_syndication_filter import apply_syndication_and_bot_hygiene
from veriframe.media.priority_ranker import rank_media_assets
from veriframe.media.renderer import render_video_from_cards
from veriframe.media.vision_filter import filter_and_dedup_media
from veriframe.state.graph_state import VideoPipelineState
from veriframe.state.models import PipelineError, RunManifest
from veriframe.storage.cache_store import CacheStore
from veriframe.storage.graph_store import NetworkXGraphStore
from veriframe.storage.vector_store import VerifiedClaimVectorStore


def node_hygiene(state: VideoPipelineState) -> dict:
    cleaned = apply_syndication_and_bot_hygiene(state.get("sources", []))
    return {"sources": cleaned}


def node_verify(state: VideoPipelineState) -> dict:
    sources = state.get("sources", [])
    claims = state.get("claims", [])
    max_depth = state.get("max_depth", 0)
    expand_live = state.get("expand_live", False)

    if max_depth > 0:
        cache = CacheStore(replay_mode=state.get("replay_mode", True) and not expand_live)
        scored, all_sources, edges, store = run_recursive_verification(
            root_claims=claims,
            initial_sources=sources,
            cache=cache,
            max_depth=max_depth,
            expand_live=expand_live,
        )
        verified = [c for c in scored if c.verification_status == "VERIFIED"]
    else:
        sources_by_id = {s.source_id: s for s in sources}
        scored, verified = verify_claims(
            claims,
            sources_by_id=sources_by_id,
            min_confidence=0.65,
            min_independent_sources=2,
        )
        store = NetworkXGraphStore()
        for src in sources_by_id.values():
            store.upsert_source(src)
        for clm in scored:
            store.upsert_claim(clm)

    out_dir = Path(state["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    snap_path = store.export_snapshot(str(out_dir / "graph_snapshot.json"))

    rag = VerifiedClaimVectorStore(use_local_encoder=False)
    rag.index_verified_claims(scored, min_confidence=0.65)

    return {
        "claims": scored,
        "verified_claims": verified,
        "errors": [] if verified else [
            PipelineError(
                stage="verify",
                code="ZERO_VERIFIED_CLAIMS",
                message="No claims passed verification gate.",
                recoverable=False,
            )
        ],
        "status": "RUNNING" if verified else "ABORTED_UNVERIFIED",
        "manifest": RunManifest(
            run_id=state["run_id"],
            prompt=state["prompt"],
            status="RUNNING" if verified else "ABORTED_UNVERIFIED",
            degraded_mode=state.get("degraded_mode", False),
            script_retry_count=state.get("script_retry_count", 0),
            verified_claim_count=len(verified),
            rejected_or_disputed_count=len(scored) - len(verified),
            graph_snapshot_path=snap_path,
        ),
    }


def route_after_verify(state: VideoPipelineState) -> Literal["script", "finalize"]:
    if not state.get("verified_claims"):
        return "finalize"
    return "script"


def node_script(state: VideoPipelineState) -> dict:
    script = generate_4beat_script(state["prompt"], state.get("verified_claims", []))
    return {"script": script}


def node_audit(state: VideoPipelineState) -> dict:
    script = state.get("script")
    verified = state.get("verified_claims", [])
    retries = state.get("script_retry_count", 0)

    if script is None:
        return {"audit_feedback": ["Missing script."], "script_retry_count": retries + 1}

    passed, ratio, feedback = audit_script_grounding(script, verified)
    updated_script = script.model_copy(update={"grounded_ratio": ratio})
    if passed:
        return {"script": updated_script, "audit_feedback": []}

    if retries >= 2:
        trimmed = trim_ungrounded_citations(updated_script, verified)
        return {
            "script": trimmed,
            "audit_feedback": feedback,
            "degraded_mode": True,
        }

    return {
        "script": updated_script,
        "audit_feedback": feedback,
        "script_retry_count": retries + 1,
    }


def route_after_audit(state: VideoPipelineState) -> Literal["script", "media"]:
    if not state.get("audit_feedback"):
        return "media"
    if state.get("script_retry_count", 0) >= 2:
        return "media"
    return "script"


def node_media(state: VideoPipelineState) -> dict:
    filtered = filter_and_dedup_media(state.get("media_assets", []))
    ranked = rank_media_assets(filtered)
    degraded = state.get("degraded_mode", False) or (len(ranked) == 0)
    return {"media_assets": ranked, "degraded_mode": degraded}


def node_render(state: VideoPipelineState) -> dict:
    script = state.get("script")
    if not script or not script.beats:
        return {
            "status": "ABORTED_UNVERIFIED",
            "errors": [
                PipelineError(
                    stage="render",
                    code="EMPTY_SCRIPT",
                    message="Nothing to render.",
                    recoverable=False,
                )
            ],
        }

    try:
        video_path, srt_path = render_video_from_cards(
            script,
            output_dir=state["output_dir"],
            aspect_mode=state.get("aspect_mode", "9:16"),
        )
        manifest = state.get("manifest")
        status = "COMPLETED_DEGRADED" if state.get("degraded_mode") else "COMPLETED"
        if manifest:
            manifest = manifest.model_copy(
                update={
                    "status": status,
                    "degraded_mode": state.get("degraded_mode", False),
                    "script_retry_count": state.get("script_retry_count", 0),
                    "output_video_path": video_path,
                    "subtitles_path": srt_path,
                }
            )
        return {"status": status, "manifest": manifest}
    except Exception as exc:
        return {
            "status": "FAILED",
            "errors": [
                PipelineError(
                    stage="render",
                    code="FFMPEG_ERROR",
                    message=str(exc),
                    recoverable=False,
                )
            ],
        }


def node_finalize(state: VideoPipelineState) -> dict:
    out_dir = Path(state["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = state.get("manifest") or RunManifest(
        run_id=state["run_id"],
        prompt=state["prompt"],
        status=state.get("status", "FAILED"),
        degraded_mode=state.get("degraded_mode", False),
        script_retry_count=state.get("script_retry_count", 0),
        verified_claim_count=len(state.get("verified_claims", [])),
        rejected_or_disputed_count=0,
    )
    manifest = manifest.model_copy(
        update={
            "status": state.get("status", manifest.status),
            "degraded_mode": state.get("degraded_mode", manifest.degraded_mode),
            "errors": state.get("errors", []),
        }
    )
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2), encoding="utf-8"
    )
    return {"manifest": manifest}


def build_pipeline_graph():
    builder = StateGraph(VideoPipelineState)
    builder.add_node("hygiene", node_hygiene)
    builder.add_node("verify", node_verify)
    builder.add_node("script", node_script)
    builder.add_node("audit", node_audit)
    builder.add_node("media", node_media)
    builder.add_node("render", node_render)
    builder.add_node("finalize", node_finalize)

    builder.set_entry_point("hygiene")
    builder.add_edge("hygiene", "verify")
    builder.add_conditional_edges(
        "verify", route_after_verify, {"script": "script", "finalize": "finalize"}
    )
    builder.add_edge("script", "audit")
    builder.add_conditional_edges(
        "audit", route_after_audit, {"script": "script", "media": "media"}
    )
    builder.add_edge("media", "render")
    builder.add_edge("render", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile()
