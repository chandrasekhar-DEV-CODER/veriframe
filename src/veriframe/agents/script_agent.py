import json
import logging
import re

from veriframe.agents.base import ModelProvider
from veriframe.agents.director import EditorialPlan, build_editorial_plan
from veriframe.state.models import ClaimNode, ScriptBeat, ScriptSpec

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://\S+|\b[a-z0-9.-]+\.(?:com|org|in|net|gov|io)\b", re.IGNORECASE)
_CODE_PREFIX_RE = re.compile(r"^[A-Z]{1,4}\d{3,}\s*\|\s*")
_TRAILING_OUTLET_RE = re.compile(r"\s+(?:[-–|])\s+(?:The\s+)?[A-Z][A-Za-z0-9.&\']+(?:\s+[A-Z][A-Za-z0-9.&\']+){0,3}\s*$")

_ALLOWED_BEATS = (
    "HOOK",
    "WHAT_HAPPENED",
    "CAUSES_AND_TRAJECTORY",
    "AFFECTED_AND_AWARENESS",
)


def clean_spoken_line(text: str) -> str:
    """Strips URLs, report IDs, and trailing outlet slugs so narration sounds human."""
    out = _CODE_PREFIX_RE.sub("", text.strip())
    out = _URL_RE.sub("", out)
    out = _TRAILING_OUTLET_RE.sub("", out)
    return " ".join(out.split()).strip(" ,–|")


def validate_script_quality(script: ScriptSpec) -> list[str]:
    """Returns concrete quality defects (empty list means ready to render)."""
    issues: list[str] = []
    seen_lines: set[str] = set()
    for beat in script.beats:
        text = beat.narration.strip()
        if not text:
            issues.append(f"{beat.beat_id}: empty narration")
            continue
        if _URL_RE.search(text):
            issues.append(f"{beat.beat_id}: raw URL/domain leaked into narration")
        norm = text.lower()
        if norm in seen_lines:
            issues.append(f"{beat.beat_id}: duplicate narration repeated across beats")
        seen_lines.add(norm)
    return issues


def _default_visual_query(topic: str, beat_id: str, statement: str) -> str:
    cleaned = clean_spoken_line(statement)
    words = [w for w in re.findall(r"[A-Za-z0-9]+", f"{topic} {cleaned}") if len(w) > 2]
    focus = " ".join(words[:5]) or topic
    return f"{focus} {beat_id.lower()} scene"


def _build_llm_script(
    topic: str,
    verified_claims: list[ClaimNode],
    plan: EditorialPlan,
    provider: ModelProvider,
) -> ScriptSpec | None:
    facts_block = "\n".join(
        f"- [{c.claim_id}] ({c.claim_type}, conf={c.confidence_score:.2f}): {clean_spoken_line(c.statement)}"
        for c in verified_claims[:8]
    )
    prompt = f"""You are a senior YouTube documentary scriptwriter.
Topic: {topic}
Tone: {plan.tone}
Target duration: {plan.target_duration_sec} seconds (~{plan.target_word_count} spoken words total)

Verified evidence (do NOT invent facts outside this list):
{facts_block}

Write a natural, human-spoken 4-beat script with ZERO URLs, ZERO report codes, ZERO debug labels, and NO repeated sentences across beats.
Return ONLY valid JSON matching this schema:
{{
  "beats": [
    {{"beat_id": "HOOK", "narration": ".", "duration_sec": 12, "visual_query": ".", "cited_claim_ids": ["."]}},
    {{"beat_id": "WHAT_HAPPENED", "narration": ".", "duration_sec": 35, "visual_query": ".", "cited_claim_ids": ["."]}},
    {{"beat_id": "CAUSES_AND_TRAJECTORY", "narration": ".", "duration_sec": 35, "visual_query": ".", "cited_claim_ids": ["."]}},
    {{"beat_id": "AFFECTED_AND_AWARENESS", "narration": ".", "duration_sec": 28, "visual_query": ".", "cited_claim_ids": ["."]}}
  ]
}}"""

    raw = provider.generate_text(prompt, use_smart=False, timeout_sec=30.0)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        beats_raw = data.get("beats", [])
        if len(beats_raw) != 4:
            return None
        beats: list[ScriptBeat] = []
        valid_ids = {c.claim_id for c in verified_claims}
        for idx, b in enumerate(beats_raw):
            cited = [cid for cid in b.get("cited_claim_ids", []) if cid in valid_ids]
            if not cited:
                cited = [verified_claims[0].claim_id]
            dur = max(6.0, float(b.get("duration_sec", plan.target_duration_sec / 4)))
            raw_id = str(b.get("beat_id", "")).upper()
            beat_id = raw_id if raw_id in _ALLOWED_BEATS else _ALLOWED_BEATS[idx]
            narration = clean_spoken_line(b.get("narration", ""))
            vis_query = clean_spoken_line(b.get("visual_query", "")) or _default_visual_query(
                topic, beat_id, narration or verified_claims[0].statement
            )
            beats.append(
                ScriptBeat(
                    beat_id=beat_id,
                    target_window=f"{idx + 1}/4",
                    narration=narration,
                    duration_sec=round(dur, 1),
                    visual_query=vis_query,
                    cited_claim_ids=cited,
                    source_badge=f"{len(cited)} verified claim(s)",
                )
            )
        spec = ScriptSpec(
            topic=topic,
            beats=beats,
            total_duration_sec=round(sum(b.duration_sec for b in beats), 1),
        )
        if not validate_script_quality(spec):
            return spec
    except Exception as exc:
        logger.warning("LLM script JSON parse failed, using deterministic editorial fallback: %s", exc)
    return None


def generate_4beat_script(
    topic: str,
    verified_claims: list[ClaimNode],
    provider: ModelProvider | None = None,
    plan: EditorialPlan | None = None,
) -> ScriptSpec:
    if not verified_claims:
        return ScriptSpec(topic=topic, beats=[], total_duration_sec=0.0)

    plan = plan or build_editorial_plan(topic, verified_claims)
    provider = provider or ModelProvider()

    llm_spec = _build_llm_script(topic, verified_claims, plan, provider)
    if llm_spec is not None:
        return llm_spec

    facts = [c for c in verified_claims if c.claim_type == "FACT"] or verified_claims
    causes = [c for c in verified_claims if c.claim_type == "CAUSE"]
    impacts = [c for c in verified_claims if c.claim_type == "AFFECTED_GROUP"]

    c_hook = facts[0]
    c_event = facts[1] if len(facts) > 1 else c_hook
    c_cause = causes[0] if causes else (facts[2] if len(facts) > 2 else c_hook)
    c_impact = impacts[0] if impacts else (facts[-1] if len(facts) > 1 else c_hook)

    d = round(plan.target_duration_sec / 4.0, 1)
    beats = [
        ScriptBeat(
            beat_id="HOOK",
            target_window="0-25%",
            narration=f"Here is what the verified reporting on {topic} actually shows right now.",
            duration_sec=max(8.0, round(d * 0.65, 1)),
            visual_query=_default_visual_query(topic, "HOOK", c_hook.statement),
            cited_claim_ids=[c_hook.claim_id],
            source_badge=f"VERIFIED ({c_hook.confidence_score:.2f})",
        ),
        ScriptBeat(
            beat_id="WHAT_HAPPENED",
            target_window="25-50%",
            narration=f"The core development is clear: {clean_spoken_line(c_event.statement)}.",
            duration_sec=d,
            visual_query=_default_visual_query(topic, "WHAT_HAPPENED", c_event.statement),
            cited_claim_ids=[c_event.claim_id],
            source_badge=f"VERIFIED ({c_event.confidence_score:.2f})",
        ),
        ScriptBeat(
            beat_id="CAUSES_AND_TRAJECTORY",
            target_window="50-75%",
            narration=f"Behind the headline, the key driver is this: {clean_spoken_line(c_cause.statement)}.",
            duration_sec=d,
            visual_query=_default_visual_query(topic, "CAUSES_AND_TRAJECTORY", c_cause.statement),
            cited_claim_ids=[c_cause.claim_id],
            source_badge=f"VERIFIED ({c_cause.confidence_score:.2f})",
        ),
        ScriptBeat(
            beat_id="AFFECTED_AND_AWARENESS",
            target_window="75-100%",
            narration=f"Going forward, keep an eye on how this plays out: {clean_spoken_line(c_impact.statement)}.",
            duration_sec=d,
            visual_query=_default_visual_query(topic, "AFFECTED_AND_AWARENESS", c_impact.statement),
            cited_claim_ids=[c_impact.claim_id],
            source_badge=f"VERIFIED ({c_impact.confidence_score:.2f})",
        ),
    ]
    return ScriptSpec(
        topic=topic,
        beats=beats,
        total_duration_sec=round(sum(b.duration_sec for b in beats), 1),
    )
