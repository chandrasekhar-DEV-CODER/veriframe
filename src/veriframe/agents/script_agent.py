from veriframe.state.models import ClaimNode, ScriptBeat, ScriptSpec


def _pick_claims(claims: list[ClaimNode], claim_type: str, fallback: list[ClaimNode]) -> list[ClaimNode]:
    matched = [c for c in claims if c.claim_type == claim_type]
    return matched if matched else fallback[:1]


def generate_4beat_script(topic: str, verified_claims: list[ClaimNode]) -> ScriptSpec:
    """
    Constructs a strict 4-beat 60-second script strictly from VERIFIED claims.
    Every beat carries explicit cited_claim_ids.
    """
    if not verified_claims:
        return ScriptSpec(topic=topic, total_duration_sec=0.0, beats=[], grounded_ratio=0.0)

    ordered = sorted(verified_claims, key=lambda c: c.confidence_score, reverse=True)
    facts = _pick_claims(ordered, "FACT", ordered)
    causes = _pick_claims(ordered, "CAUSE", ordered)
    impacts = _pick_claims(ordered, "AFFECTED_GROUP", ordered)

    hook_claim = facts[0]
    what_claims = facts[:2]
    cause_claims = causes[:2]
    impact_claims = impacts[:2]

    def badge_for(c_list: list[ClaimNode]) -> str:
        ids = ",".join(c.claim_id for c in c_list)
        return f"VERIFIED [{ids}]"

    beats = [
        ScriptBeat(
            beat_id="HOOK",
            target_window="0-10s",
            duration_sec=10.0,
            narration=f"Breaking check on {topic}: {hook_claim.statement}",
            visual_query=f"{topic} headline verified visual",
            cited_claim_ids=[hook_claim.claim_id],
            source_badge=badge_for([hook_claim]),
            audio_cue="subtle_news_intro",
        ),
        ScriptBeat(
            beat_id="WHAT_HAPPENED",
            target_window="10-25s",
            duration_sec=15.0,
            narration=" ".join(c.statement for c in what_claims),
            visual_query=f"{topic} event scene data chart",
            cited_claim_ids=[c.claim_id for c in what_claims],
            source_badge=badge_for(what_claims),
            audio_cue="soft_bed",
        ),
        ScriptBeat(
            beat_id="CAUSES_AND_TRAJECTORY",
            target_window="25-45s",
            duration_sec=20.0,
            narration="Why this matters and where it points next: "
            + " ".join(c.statement for c in cause_claims),
            visual_query=f"{topic} timeline causes forecast graphic",
            cited_claim_ids=[c.claim_id for c in cause_claims],
            source_badge=badge_for(cause_claims),
            audio_cue="soft_bed",
        ),
        ScriptBeat(
            beat_id="AFFECTED_AND_AWARENESS",
            target_window="45-60s",
            duration_sec=15.0,
            narration="Who is affected and what to watch: "
            + " ".join(c.statement for c in impact_claims),
            visual_query=f"{topic} impact summary awareness card",
            cited_claim_ids=[c.claim_id for c in impact_claims],
            source_badge=badge_for(impact_claims),
            audio_cue="subtle_outro",
        ),
    ]

    return ScriptSpec(
        topic=topic,
        total_duration_sec=sum(b.duration_sec for b in beats),
        beats=beats,
        grounded_ratio=1.0,
    )
