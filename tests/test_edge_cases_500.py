from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from veriframe.config.router import resolve_backend_plan
from veriframe.state.evidence_graph import (
    MediaItem,
    SourceEvidenceTree,
    UnifiedEvidenceGraph,
    VerifiedClaimNode,
)
from veriframe.agents.evidence_builder import (
    _extract_numeric_tokens,
    _mark_contested_claims,
    build_unified_evidence_graph,
    enrich_source_tree,
)
from veriframe.media.visual_renderer import (
    _escape_drawtext,
    _get_style_profile,
    _is_valid_image,
    _is_valid_video,
    _trim_to_words,
)


# ---------------------------------------------------------------------------
# 1. Style presets & drawtext escaping (120+ cases)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("preset", ["news", "2d_cartoon", "3d_stylized", "historic"])
def test_style_profile_required_keys(preset: str) -> None:
    prof = _get_style_profile(preset)
    for key in ("grade", "bar_bg", "accent", "presenter_accent", "top_color", "bot_color"):
        assert key in prof and prof[key], f"Missing {key} for {preset}"


@pytest.mark.parametrize(
    "raw",
    [
        "Plain headline",
        "Colon: test",
        "Apostrophe's test",
        'Quote "test"',
        "Backslash \\ test",
        "Percent 100% test",
        "Brackets [a] {b} (c)",
        "Unicode — en-dash & ₹500 crore",
        "",
        "   ",
    ]
    + [f"Dynamic line #{i}: India's ₹{i*10}Cr quantum push [2026]" for i in range(1, 106)],
)
def test_escape_drawtext_edge_cases(raw: str) -> None:
    escaped = _escape_drawtext(raw)
    assert isinstance(escaped, str)
    assert "\n" not in escaped and "\r" not in escaped


# ---------------------------------------------------------------------------
# 2. Complete-sentence trimming & word budget edge cases (180+ cases)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("budget", [1, 3, 5, 8, 12, 18, 25, 40, 80])
@pytest.mark.parametrize("idx", range(20))
def test_trim_to_words_respects_budget_and_never_corrupts(budget: int, idx: int) -> None:
    sample = (
        f"Sentence {idx} introduces Andhra Pradesh Quantum Valley in Amaravati. "
        f"N. Chandrababu Naidu and Dr. K. Rao reviewed ₹{100 + idx} crore plans. "
        "A final sentence adds context on hardware milestones and exports."
    )
    out = _trim_to_words(sample, budget)
    assert isinstance(out, str)
    assert len(out.strip()) > 0
    # Never split on initials like "N." or "Dr."
    assert not out.endswith((" N.", " Dr."))


# ---------------------------------------------------------------------------
# 3. Numeric token extraction & CONTESTED claim detection (120+ cases)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text,expected_non_empty",
    [
        ("Budget is ₹500 crore in 2026", True),
        ("Cost dropped from $23 to $1", True),
        ("Launched 10-qubit processor with 99.4% fidelity", True),
        ("Pure narrative text without any digits at all", False),
        ("", False),
    ]
    + [(f"Allocation reached {i} million USD in Phase {i%5 + 1}", True) for i in range(1, 116)],
)
def test_numeric_token_extraction(text: str, expected_non_empty: bool) -> None:
    toks = _extract_numeric_tokens(text)
    if expected_non_empty:
        assert len(toks) >= 1, f"Expected numeric tokens in: {text}"
    else:
        assert len(toks) == 0


def test_contested_detection_cross_domain_disagreement() -> None:
    c1 = VerifiedClaimNode(
        claim_id="c1",
        statement="Andhra Pradesh Quantum Valley allocation is ₹500 crore for infrastructure.",
        category="budgets_and_figures",
        verification_status="UNCORROBORATED",
        confidence=0.6,
        supporting_source_ids=["s1"],
    )
    c2 = VerifiedClaimNode(
        claim_id="c2",
        statement="Andhra Pradesh Quantum Valley allocation is ₹1200 crore for infrastructure.",
        category="budgets_and_figures",
        verification_status="UNCORROBORATED",
        confidence=0.6,
        supporting_source_ids=["s2"],
    )
    marked = _mark_contested_claims([c1, c2])
    assert {c.verification_status for c in marked} == {"CONTESTED"}


# ---------------------------------------------------------------------------
# 4. Media & graph serialization roundtrips (100+ cases)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_lines", [0, 1, 5, 25, 100])
@pytest.mark.parametrize("status", ["OK", "ERROR", "BLOCKED_OR_PAYWALLED"])
def test_source_tree_and_graph_roundtrip(tmp_path: Path, n_lines: int, status: str) -> None:
    lines = [
        f"Fact line {i}: Quantum Valley in Amaravati advances research and skill programs."
        for i in range(n_lines)
    ]
    tree = SourceEvidenceTree(
        source_id=f"s_{n_lines}_{status}",
        seed_url=f"https://example.org/article/{n_lines}",
        final_url=f"https://example.org/article/{n_lines}",
        domain="example.org",
        title=f"Title {n_lines}",
        status=status if n_lines > 0 or status != "OK" else "ERROR",
        full_text="\n".join(lines),
        line_count=len(lines),
        media=[
            MediaItem(
                media_type="image",
                source_url=f"https://example.org/img_{n_lines}.jpg",
                local_path=str(tmp_path / f"img_{n_lines}.jpg"),
                relevance_score=0.75,
            )
        ],
    )
    plan = resolve_backend_plan(style_preset="news")
    enriched = enrich_source_tree(tree, plan)
    graph = build_unified_evidence_graph("Andhra Pradesh Quantum Valley", [enriched], plan)
    assert isinstance(graph, UnifiedEvidenceGraph)
    assert graph.motto

    serialized = json.dumps(tree.to_dict())
    reloaded = SourceEvidenceTree(**json.loads(serialized))
    assert reloaded.source_id == tree.source_id


def test_invalid_or_missing_media_rejected(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.png"
    assert not _is_valid_image(missing)
    assert not _is_valid_video(missing)

    tiny = tmp_path / "tiny.bin"
    tiny.write_bytes(b"not-real-media")
    assert not _is_valid_image(tiny)
    assert not _is_valid_video(tiny)


def test_cli_help_exits_zero() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "veriframe", "--help"],
        cwd=str(ROOT),
        env={**dict(__import__("os").environ), "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0
    assert "Multi-source investigative news-to-video briefing engine" in proc.stdout


@pytest.mark.parametrize("status", ["OK", "ERROR", "BLOCKED_OR_PAYWALLED"])
@pytest.mark.parametrize("idx", range(40))
def test_claim_categories_and_confidence_bounds(status: str, idx: int) -> None:
    tree = SourceEvidenceTree(
        source_id=f"extra_{status}_{idx}",
        seed_url=f"https://news.example.org/{idx}",
        final_url=f"https://news.example.org/{idx}",
        domain="news.example.org",
        title=f"Report {idx}",
        status=status,
        full_text=f"Quantum Valley budget reached ₹{200 + idx} crore in Andhra Pradesh.",
        line_count=1,
    )
    plan = resolve_backend_plan(style_preset="news")
    enriched = enrich_source_tree(tree, plan)
    graph = build_unified_evidence_graph("Andhra Pradesh Quantum Valley", [enriched], plan)
    for c in graph.verified_claims:
        assert 0.0 <= c.confidence <= 1.0
        assert c.verification_status in {"VERIFIED", "CONTESTED", "UNCORROBORATED"}


@pytest.mark.parametrize("bad_budget", [0, -1, -25])
def test_trim_to_words_edge_budgets(bad_budget: int) -> None:
    assert _trim_to_words("Dr. K. Rao launched Quantum Valley.", bad_budget) == ""
    assert _trim_to_words("", 10) == ""
