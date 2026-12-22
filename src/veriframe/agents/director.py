from typing import Literal

from pydantic import BaseModel, Field

from veriframe.state.models import ClaimNode

StoryTone = Literal[
    "URGENT_BRIEF",
    "MOTIVATING_AWARENESS",
    "INVESTIGATIVE_DEEPDIVE",
]


class EditorialPlan(BaseModel):
    tone: StoryTone
    target_duration_sec: int = Field(ge=60, le=180)
    target_word_count: int = Field(ge=130, le=450)
    pacing_cut_sec: float = Field(ge=2.5, le=6.0)
    voice_rate: str  # e.g., "+6%", "+0%", "-4%"
    voice_pitch: str  # e.g., "+2Hz", "+0Hz", "-2Hz"
    bgm_mood: Literal["tense_pulse", "uplifting_ambient", "investigative_minimal"]
    rationale: str


_MOTIVATION_CUES = {
    "aware", "awareness", "motivat", "inspire", "protect", "safety",
    "career", "skills", "future", "opportunity", "students", "health", "jobs",
}
_URGENT_CUES = {
    "breaking", "crisis", "ban", "delay", "shortage", "crash",
    "attack", "alert", "outage", "emergency", "tariff", "sanction",
}


def build_editorial_plan(prompt: str, verified_claims: list[ClaimNode]) -> EditorialPlan:
    """
    Decides tone, video duration (60-180s), pacing, voice prosody, and BGM mood
    from topic intent and actual evidence density.
    """
    text = f"{prompt} " + " ".join(c.statement for c in verified_claims)
    low = text.lower()
    claim_count = len(verified_claims)
    has_dispute = any(
        c.verification_status == "DISPUTED" or bool(c.contradicts_claim_ids)
        for c in verified_claims
    )
    has_cause = any(c.claim_type == "CAUSE" for c in verified_claims)

    if claim_count <= 2 and not has_dispute:
        duration = 65
    elif claim_count <= 4:
        duration = 100
    elif claim_count <= 7:
        duration = 140
    else:
        duration = 175

    target_words = max(130, min(420, int(duration * 2.35)))

    if any(k in low for k in _URGENT_CUES) and not has_cause:
        return EditorialPlan(
            tone="URGENT_BRIEF",
            target_duration_sec=duration,
            target_word_count=target_words,
            pacing_cut_sec=3.0,
            voice_rate="+6%",
            voice_pitch="+2Hz",
            bgm_mood="tense_pulse",
            rationale="Urgent keywords detected without deep multi-cause tree; tight, crisp pacing.",
        )

    if any(k in low for k in _MOTIVATION_CUES) and not has_dispute:
        return EditorialPlan(
            tone="MOTIVATING_AWARENESS",
            target_duration_sec=duration,
            target_word_count=target_words,
            pacing_cut_sec=4.0,
            voice_rate="+2%",
            voice_pitch="+1Hz",
            bgm_mood="uplifting_ambient",
            rationale="Awareness/opportunity cues detected; warm, motivating cadence.",
        )

    return EditorialPlan(
        tone="INVESTIGATIVE_DEEPDIVE",
        target_duration_sec=max(duration, 90 if has_dispute or has_cause else duration),
        target_word_count=max(target_words, 210 if has_dispute or has_cause else target_words),
        pacing_cut_sec=4.5,
        voice_rate="-2%",
        voice_pitch="-1Hz",
        bgm_mood="investigative_minimal",
        rationale="Multi-layered or disputed evidence detected; measured analytical pacing.",
    )
