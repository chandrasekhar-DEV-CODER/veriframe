from pathlib import Path

from veriframe.state.models import ClaimNode, MediaAsset, ScriptBeat, ScriptSpec, SourceDoc
from veriframe.workflows.pipeline_graph import build_pipeline_graph


def _base_state(run_id: str, tmp_path: Path, prompt: str = "Test Topic") -> dict:
    return {
        "run_id": run_id,
        "output_dir": str(tmp_path / run_id),
        "prompt": prompt,
        "aspect_mode": "9:16",
        "target_duration_sec": 60,
        "hitl_enabled": False,
        "hitl_approved": True,
        "replay_mode": True,
        "sub_queries": [],
        "sources": [],
        "claims": [],
        "verified_claims": [],
        "media_assets": [],
        "script": None,
        "audit_feedback": [],
        "script_retry_count": 0,
        "degraded_mode": False,
        "errors": [],
        "status": "RUNNING",
        "manifest": None,
    }


def test_verified_run_produces_artifacts(tmp_path: Path):
    s1 = SourceDoc(source_id="s1", url="https://a.example/1", domain="a.example", title="T1", excerpt="E1", credibility_weight=0.95, content_hash="h1")
    s2 = SourceDoc(source_id="s2", url="https://b.example/2", domain="b.example", title="T2", excerpt="E2", credibility_weight=0.90, content_hash="h2")
    c1 = ClaimNode(claim_id="c1", statement="Grid capacity rose 15%.", claim_type="FACT", supporting_source_ids=["s1", "s2"])
    c2 = ClaimNode(claim_id="c2", statement="Solar additions drove growth.", claim_type="CAUSE", supporting_source_ids=["s1", "s2"])
    c3 = ClaimNode(claim_id="c3", statement="Industrial consumers face lower peak rates.", claim_type="AFFECTED_GROUP", supporting_source_ids=["s1", "s2"])
    m1 = MediaAsset(asset_id="m1", uri="https://img.example/1.png", media_type="IMAGE", relevance_score=0.9, license_tier="PERMISSIVE")

    state = _base_state("run_ok", tmp_path)
    state["sources"] = [s1, s2]
    state["claims"] = [c1, c2, c3]
    state["media_assets"] = [m1]

    out = build_pipeline_graph().invoke(state)
    assert out["status"] == "COMPLETED"
    assert Path(out["manifest"].output_video_path).exists()
    assert Path(out["manifest"].subtitles_path).exists()
    assert Path(out["manifest"].graph_snapshot_path).exists()


def test_unverified_claims_abort_cleanly(tmp_path: Path):
    s1 = SourceDoc(source_id="s1", url="https://rumor.example/1", domain="rumor.example", title="Rumor", excerpt="Unconfirmed chatter", credibility_weight=0.3, content_hash="h1")
    c1 = ClaimNode(claim_id="c1", statement="Unverified single-source claim.", claim_type="FACT", supporting_source_ids=["s1"])

    state = _base_state("run_abort", tmp_path)
    state["sources"] = [s1]
    state["claims"] = [c1]

    out = build_pipeline_graph().invoke(state)
    assert out["status"] == "ABORTED_UNVERIFIED"
    assert out["manifest"].verified_claim_count == 0


def test_missing_media_marks_degraded(tmp_path: Path):
    s1 = SourceDoc(source_id="s1", url="https://a.example/1", domain="a.example", title="T1", excerpt="E1", credibility_weight=0.95, content_hash="h1")
    s2 = SourceDoc(source_id="s2", url="https://b.example/2", domain="b.example", title="T2", excerpt="E2", credibility_weight=0.90, content_hash="h2")
    c1 = ClaimNode(claim_id="c1", statement="Verified claim without media.", claim_type="FACT", supporting_source_ids=["s1", "s2"])

    state = _base_state("run_degraded", tmp_path)
    state["sources"] = [s1, s2]
    state["claims"] = [c1]
    state["media_assets"] = []

    out = build_pipeline_graph().invoke(state)
    assert out["status"] == "COMPLETED_DEGRADED"
    assert out["degraded_mode"] is True


def test_grounding_retry_capped_at_two(tmp_path: Path):
    s1 = SourceDoc(source_id="s1", url="https://a.example/1", domain="a.example", title="T1", excerpt="E1", credibility_weight=0.95, content_hash="h1")
    s2 = SourceDoc(source_id="s2", url="https://b.example/2", domain="b.example", title="T2", excerpt="E2", credibility_weight=0.90, content_hash="h2")
    c1 = ClaimNode(claim_id="c1", statement="Verified claim.", claim_type="FACT", supporting_source_ids=["s1", "s2"])
    bad_script = ScriptSpec(
        topic="Test",
        total_duration_sec=10.0,
        beats=[
            ScriptBeat(
                beat_id="HOOK",
                target_window="0-10s",
                duration_sec=10.0,
                narration="Fabricated claim citation.",
                visual_query="test",
                cited_claim_ids=["c_nonexistent"],
                source_badge="UNVERIFIED",
            )
        ],
    )

    state = _base_state("run_retry_cap", tmp_path)
    state["sources"] = [s1, s2]
    state["claims"] = [c1]
    state["script"] = bad_script
    state["script_retry_count"] = 2

    out = build_pipeline_graph().invoke(state)
    assert out["script_retry_count"] == 2
    assert out["degraded_mode"] is True
