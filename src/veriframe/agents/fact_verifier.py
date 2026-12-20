from veriframe.agents.leaf_reviewers import review_claim_leaves
from veriframe.hygiene.metric_sanity import check_claim_metric_sanity
from veriframe.state.models import ClaimNode, SourceDoc
from veriframe.storage.graph_store import compute_claim_confidence


def verify_claims(
    claims: list[ClaimNode],
    sources_by_id: dict[str, SourceDoc],
    min_confidence: float = 0.65,
    min_independent_sources: int = 2,
    contradiction_lambda: float = 1.25,
) -> tuple[list[ClaimNode], list[ClaimNode]]:
    scored_claims: list[ClaimNode] = []
    verified_claims: list[ClaimNode] = []

    for claim in claims:
        base_score = compute_claim_confidence(
            claim, sources_by_id, contradiction_lambda=contradiction_lambda
        )
        leaves = review_claim_leaves(
            claim, sources_by_id, min_independent=min_independent_sources
        )
        warning = check_claim_metric_sanity(claim)

        adjusted = base_score + sum(leaf.score_delta for leaf in leaves)
        final_score = max(0.0, min(1.0, round(adjusted, 4)))

        source_bot_leaf = next(l for l in leaves if l.leaf_name == "SOURCE_BOT_LEAF")
        contradiction_leaf = next(
            l for l in leaves if l.leaf_name == "CONTRADICTION_METRIC_LEAF"
        )

        if warning:
            status = "REJECTED"
        elif claim.refuting_source_ids and final_score < min_confidence:
            status = "DISPUTED"
        elif not source_bot_leaf.passed:
            status = "UNCORROBORATED"
        elif final_score >= min_confidence and contradiction_leaf.passed:
            status = "VERIFIED"
        elif final_score >= min_confidence * 0.6:
            status = "DISPUTED"
        else:
            status = "REJECTED"

        updated = claim.model_copy(
            update={
                "leaf_reviews": leaves,
                "confidence_score": final_score,
                "verification_status": status,
                "metric_warning": warning,
            }
        )
        scored_claims.append(updated)
        if status == "VERIFIED":
            verified_claims.append(updated)

    return scored_claims, verified_claims
