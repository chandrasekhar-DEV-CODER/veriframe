from pathlib import Path

from veriframe.agents.claim_extractor import extract_claims_from_sources
from veriframe.agents.recursive_verifier import (
    _anchor_tokens,
    _passes_drift_gate,
    run_recursive_verification,
)
from veriframe.hygiene.metric_sanity import check_claim_metric_sanity
from veriframe.state.models import ClaimNode, SourceDoc


def test_drift_gate_blocks_texas_and_deloitte():
    root = [
        ClaimNode(
            claim_id="c0",
            statement="India semiconductor fab expands commercial production.",
            claim_type="FACT",
            entities=["India semiconductor fab"],
            supporting_source_ids=["s1"],
        )
    ]
    anchors = _anchor_tokens(root)
    assert _passes_drift_gate("ASML to equip India's first commercial chip fab", anchors) is True
    assert _passes_drift_gate("Texas Governor Abbott announces TSMC expansion", anchors) is False
    assert _passes_drift_gate("2027 Engineering and Construction Industry Outlook - Deloitte", anchors) is False


def test_short_acronym_anchor_edge_case():
    root = [
        ClaimNode(
            claim_id="c0",
            statement="EU AI Act enforcement begins.",
            claim_type="FACT",
            entities=["EU AI Act"],
            supporting_source_ids=["s1"],
        )
    ]
    anchors = _anchor_tokens(root)
    # Current implementation drops 2-letter tokens ("EU", "AI") -> exposes the known gap
    assert "act" in anchors


def test_metric_sanity_catches_implausible_percent_and_negative():
    c_pct = ClaimNode(claim_id="c1", statement="Growth jumped 2500% overnight.", claim_type="FACT")
    c_neg = ClaimNode(claim_id="c2", statement="Job count reached -500 workers.", claim_type="FACT")
    c_ok = ClaimNode(claim_id="c3", statement="Investment reached $11 billion.", claim_type="FACT")

    assert check_claim_metric_sanity(c_pct) is not None
    assert check_claim_metric_sanity(c_neg) is not None
    assert check_claim_metric_sanity(c_ok) is None


def test_empty_sources_never_crash_extractor_or_verifier():
    assert extract_claims_from_sources("Empty Topic", []) == []
    claims, sources, edges, store = run_recursive_verification([], [], expand_live=False)
    assert claims == []
    assert sources == []
    assert edges == []
    assert store.graph.number_of_nodes() == 0


def test_single_source_with_contradiction_cannot_be_verified():
    s1 = SourceDoc(
        source_id="s1",
        url="https://single.example/1",
        domain="single.example",
        title="Claimed figure",
        excerpt="Report says 5000 jobs.",
        credibility_weight=0.9,
        content_hash="h1",
    )
    c0 = ClaimNode(claim_id="c0", statement="Plant adds 5000 jobs.", claim_type="FACT", supporting_source_ids=["s1"])
    c_ref = ClaimNode(claim_id="c_ref", statement="Filing shows only 500 jobs.", claim_type="FACT", supporting_source_ids=["s1"], contradicts_claim_ids=["c0"])

    claims, _, _, _ = run_recursive_verification([c0, c_ref], [s1], expand_live=False)
    c0_out = next(c for c in claims if c.claim_id == "c0")
    assert c0_out.verification_status != "VERIFIED"


def test_windows_path_with_spaces_renders_safely(tmp_path: Path):
    from veriframe.agents.script_agent import generate_4beat_script
    from veriframe.media.renderer import render_video_from_cards

    spaced_dir = tmp_path / "run with spaces"
    c1 = ClaimNode(claim_id="c1", statement="India’s fab moves to commercial output.", claim_type="FACT", confidence_score=0.9, verification_status="VERIFIED")
    script = generate_4beat_script("India semiconductor fab", [c1])
    mp4, srt = render_video_from_cards(script, str(spaced_dir), aspect_mode="9:16")
    assert Path(mp4).exists() and Path(mp4).stat().st_size > 0
    assert Path(srt).exists()
