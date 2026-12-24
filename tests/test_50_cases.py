import json
import shutil
import subprocess
from pathlib import Path

import pytest

from veriframe.agents.claim_extractor import extract_claims_from_sources
from veriframe.agents.grounding_auditor import audit_script_grounding
from veriframe.agents.recursive_verifier import (
    _anchor_tokens,
    _passes_drift_gate,
    classify_edge_relation,
    run_recursive_verification,
)
from veriframe.agents.script_agent import generate_4beat_script
from veriframe.hygiene.bot_syndication_filter import apply_syndication_and_bot_hygiene
from veriframe.hygiene.metric_sanity import check_claim_metric_sanity
from veriframe.media.renderer import render_video_from_cards
from veriframe.media.tts import detect_language, select_tts_route
from veriframe.state.models import ClaimNode, SourceDoc
from veriframe.storage.graph_store import compute_claim_confidence


def _src(sid: str, domain: str, title: str, excerpt: str = "Body text", cred: float = 0.85, bot: float = 0.05) -> SourceDoc:
    return SourceDoc(
        source_id=sid,
        url=f"https://{domain}/{sid}",
        domain=domain,
        title=title,
        excerpt=excerpt,
        credibility_weight=cred,
        bot_or_spam_risk=bot,
        content_hash=f"hash_{sid}",
    )


# --- Cases 01-10: Metric sanity ---
METRIC_CASES = [
    ("c1", "Growth jumped 2500% in one day.", True),
    ("c2", "Percent change reached -15%.", True),
    ("c3", "Net count recorded -500 units.", True),
    ("c4", "Output rose 120% year over year.", False),
    ("c5", "Investment planned at $11 billion.", False),
    ("c6", "Capacity target set to 2.5 GW.", False),
    ("c7", "Grid load hit 1450% surge.", True),
    ("c8", "Funding stood at -10 million.", True),
    ("c9", "Yield improved by 18.5 percent.", False),
    ("c10", "Pipeline covers 4 regional hubs.", False),
]


@pytest.mark.parametrize("cid,stmt,expect_warn", METRIC_CASES)
def test_cases_01_to_10_metric_sanity(cid: str, stmt: str, expect_warn: bool):
    warn = check_claim_metric_sanity(ClaimNode(claim_id=cid, statement=stmt, claim_type="FACT"))
    assert (warn is not None) is expect_warn


# --- Cases 11-20: Confidence scoring & contradiction penalty ---
CONFIDENCE_CASES = [
    (["s1", "s2"], 0.9, 0.85, [], True),
    (["s1", "s2"], 0.9, 0.85, ["s3"], False),
    (["s1", "s2"], 0.9, 0.85, ["s3", "s4"], False),
    (["missing_id"], 0.9, 0.85, [], False),
    ([], 0.9, 0.9, [], False),
    (["s1", "s2", "s3"], 0.88, 0.86, [], True),
    (["s1", "s2"], 0.75, 0.75, ["s3", "s4"], False),
    (["s1", "s2"], 0.95, 0.90, [], True),
    (["s1", "s2"], 0.80, 0.80, ["s3"], False),
    (["s1", "s2"], 0.66, 0.66, [], True),
]


@pytest.mark.parametrize("sup_ids,c1,c2,ref_ids,expect_high", CONFIDENCE_CASES)
def test_cases_11_to_20_confidence_scoring(sup_ids, c1, c2, ref_ids, expect_high):
    sources = {
        "s1": _src("s1", "reuters.example", "Headline A", cred=c1),
        "s2": _src("s2", "ap.example", "Headline B", cred=c2),
        "s3": _src("s3", "counter1.example", "Counter A", cred=0.9),
        "s4": _src("s4", "counter2.example", "Counter B", cred=0.9),
    }
    claim = ClaimNode(
        claim_id="c_test",
        statement="Test claim statement.",
        claim_type="FACT",
        supporting_source_ids=sup_ids,
        refuting_source_ids=ref_ids,
    )
    score = compute_claim_confidence(claim, sources)
    assert 0.0 <= score <= 1.0
    assert (score >= 0.65) is expect_high


# --- Cases 21-30: Drift gate & stance classifier ---
STANCE_CASES = [
    ("India fab invests $11 billion", "India fab delayed amid subsidy dispute", 4, "REFUTES"),
    ("India fab invests $11 billion", "PM Modi highlights chip ambition", 4, "SUPPORTS"),
    ("India fab invests $11 billion", "Revised filing puts budget at $4 billion", 2, "REFUTES"),
    ("India fab invests $11 billion", "Supply chain bottleneck causes shift", 3, "CAUSES"),
    ("India fab invests $11 billion", "Regional jobs and suppliers expand", 5, "IMPACTS"),
    ("India fab invests $11 billion", "Independent report confirms plant timeline", 1, "SUPPORTS"),
    ("India fab invests $11 billion", "Project cancelled after review", 2, "REFUTES"),
    ("India fab invests $11 billion", "Component ecosystem grows steadily", 1, "SUPPORTS"),
    ("India fab invests $11 billion", "Raw material shortage triggers delay", 3, "REFUTES"),
    ("India fab invests $11 billion", "Skilled workforce demand rises", 5, "IMPACTS"),
]


@pytest.mark.parametrize("parent_txt,child_txt,depth,expected_rel", STANCE_CASES)
def test_cases_21_to_30_stance_and_drift(parent_txt, child_txt, depth, expected_rel):
    rel = classify_edge_relation(parent_txt, child_txt, depth=depth)
    assert rel == expected_rel

    root = [ClaimNode(claim_id="r0", statement="India semiconductor fab output grows", claim_type="FACT", entities=["India semiconductor fab"], supporting_source_ids=["s1"])]
    anchors = _anchor_tokens(root)
    assert _passes_drift_gate("India semiconductor fab expands commercial output", anchors) is True
    assert _passes_drift_gate("Texas TSMC plant breaks ground", anchors) is False


# --- Cases 31-40: Claim extraction, script & grounding ---
SCRIPT_CASES = [
    ("India semiconductor fab 2026", "FACT"),
    ("Clean energy grid expansion", "FACT"),
    ("Port logistics modernization", "FACT"),
    ("Semiconductor supply chain", "CAUSE"),
    ("EV battery manufacturing", "FACT"),
    ("Digital public infrastructure", "FACT"),
    ("Rail freight corridor update", "FACT"),
    ("Solar module capacity push", "FACT"),
    ("Data center power demand", "CAUSE"),
    ("Export manufacturing hubs", "AFFECTED_GROUP"),
]


@pytest.mark.parametrize("topic,ctype", SCRIPT_CASES)
def test_cases_31_to_40_extraction_and_grounding(topic: str, ctype: str):
    srcs = [
        _src("s1", "outlet1.example", f"{topic} reaches milestone"),
        _src("s2", "outlet2.example", f"Analysts review {topic} progress"),
    ]
    claims = extract_claims_from_sources(topic, srcs, max_claims=3)
    assert len(claims) == 3

    v_claim = ClaimNode(
        claim_id="c_ver",
        statement=claims[0].statement,
        claim_type=ctype,
        supporting_source_ids=["s1", "s2"],
        confidence_score=0.9,
        verification_status="VERIFIED",
    )
    class _FastDummyProvider:
        def generate_text(self, *args, **kwargs):
            return ''
    script = generate_4beat_script(topic, [v_claim], provider=_FastDummyProvider())
    assert len(script.beats) == 4
    passed, ratio, _ = audit_script_grounding(script, [v_claim])
    assert passed is True
    assert ratio >= 0.75


# --- Cases 41-50: Language routing, syndication clustering & media/ffprobe audit ---
LANG_CASES = [
    ("India semiconductor fab 2026", "en"),
    ("భారతదేశ సెమీకండక్టర్ ఫ్యాబ్ 2026", "te"),
    ("भारत सेमीकंडक्टर फैब 2026", "hi"),
    ("Clean energy grid update", "en"),
    ("ఆంధ్రప్రదేశ్ పారిశ్రామిక అభివృద్ధి", "te"),
    ("महाराष्ट्र औद्योगिक निवेश", "hi"),
    ("Global chip supply chain", "en"),
    ("సెమీకండక్టర్ పరిశ్రమ వార్తలు", "te"),
    ("सेमीकंडक्टर उत्पादन रिपोर्ट", "hi"),
    ("Semiconductor manufacturing hub", "en"),
]


@pytest.mark.parametrize("sample_text,expected_lang", LANG_CASES)
def test_cases_41_to_50_language_routing_and_hygiene(sample_text: str, expected_lang: str):
    assert detect_language(sample_text) == expected_lang
    route = select_tts_route(sample_text, forced_backend="pyttsx3")
    assert route.language == expected_lang
    assert route.backend == "pyttsx3"

    dup_sources = apply_syndication_and_bot_hygiene([
        _src("a", "wire.example", "Identical story title", excerpt="Same text", bot=0.05),
        _src("b", "wire2.example", "Identical story title", excerpt="Same text", bot=0.05),
    ])
    assert len(dup_sources) == 2
    assert dup_sources[0].cluster_id is not None
    assert dup_sources[0].cluster_id == dup_sources[1].cluster_id
    assert dup_sources[1].bot_or_spam_risk > 0.05


def test_generated_mp4_has_valid_streams_via_ffprobe(tmp_path: Path):
    if shutil.which("ffprobe") is None:
        pytest.skip("ffprobe not found on PATH")

    c1 = ClaimNode(
        claim_id="c1",
        statement="India semiconductor fab moves to commercial output.",
        claim_type="FACT",
        supporting_source_ids=["s1", "s2"],
        confidence_score=0.9,
        verification_status="VERIFIED",
    )
    script = generate_4beat_script("India semiconductor fab 2026", [c1])
    mp4, srt = render_video_from_cards(script, str(tmp_path / "media_check"), aspect_mode="9:16")

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", mp4],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(probe.stdout)
    codec_types = {s.get("codec_type") for s in info.get("streams", [])}
    assert "video" in codec_types
    assert Path(srt).read_text(encoding="utf-8").strip() != ""
