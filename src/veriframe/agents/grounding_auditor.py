from veriframe.state.models import ClaimNode, ScriptSpec


def audit_script_grounding(
    script: ScriptSpec, verified_claims: list[ClaimNode]
) -> tuple[bool, float, list[str]]:
    """
    Checks that every beat cites only VERIFIED claim IDs.
    Returns (passed, grounded_ratio, feedback_list).
    """
    if not script.beats:
        return False, 0.0, ["Script contains zero beats."]

    valid_ids = {c.claim_id for c in verified_claims if c.verification_status == "VERIFIED"}
    feedback: list[str] = []
    grounded_beats = 0

    for beat in script.beats:
        if not beat.cited_claim_ids:
            feedback.append(f"Beat {beat.beat_id} has no cited_claim_ids.")
            continue

        invalid = [cid for cid in beat.cited_claim_ids if cid not in valid_ids]
        if invalid:
            feedback.append(f"Beat {beat.beat_id} cites unverified/unknown claim(s): {invalid}.")
            continue

        grounded_beats += 1

    ratio = round(grounded_beats / len(script.beats), 4)
    passed = ratio == 1.0 and not feedback
    return passed, ratio, feedback


def trim_ungrounded_citations(script: ScriptSpec, verified_claims: list[ClaimNode]) -> ScriptSpec:
    """Deterministic fallback when max grounding retries are exhausted."""
    valid_ids = {c.claim_id for c in verified_claims if c.verification_status == "VERIFIED"}
    cleaned_beats = []
    for beat in script.beats:
        kept = [cid for cid in beat.cited_claim_ids if cid in valid_ids]
        if kept:
            cleaned_beats.append(
                beat.model_copy(
                    update={
                        "cited_claim_ids": kept,
                        "source_badge": f"VERIFIED [{','.join(kept)}]",
                    }
                )
            )
    ratio = round(len(cleaned_beats) / max(len(script.beats), 1), 4)
    return script.model_copy(
        update={
            "beats": cleaned_beats,
            "total_duration_sec": sum(b.duration_sec for b in cleaned_beats),
            "grounded_ratio": ratio,
        }
    )
