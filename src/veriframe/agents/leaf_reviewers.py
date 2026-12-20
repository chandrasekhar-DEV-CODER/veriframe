from veriframe.hygiene.metric_sanity import check_claim_metric_sanity
from veriframe.state.models import ClaimNode, LeafReview, SourceDoc


def run_source_bot_leaf(
    claim: ClaimNode, sources_by_id: dict[str, SourceDoc], min_independent: int = 2
) -> LeafReview:
    sup_docs = [sources_by_id[sid] for sid in claim.supporting_source_ids if sid in sources_by_id]
    if not sup_docs:
        return LeafReview(
            leaf_name="SOURCE_BOT_LEAF",
            passed=False,
            score_delta=-0.5,
            flag_reason="No supporting sources found",
        )

    clusters = {d.cluster_id or d.source_id for d in sup_docs}
    high_bot_docs = [d for d in sup_docs if d.bot_or_spam_risk >= 0.5]

    if len(clusters) < min_independent:
        return LeafReview(
            leaf_name="SOURCE_BOT_LEAF",
            passed=False,
            score_delta=-0.25,
            flag_reason=f"Only {len(clusters)} independent source cluster(s); need {min_independent}",
        )

    if len(high_bot_docs) == len(sup_docs):
        return LeafReview(
            leaf_name="SOURCE_BOT_LEAF",
            passed=False,
            score_delta=-0.4,
            flag_reason="All supporting sources flagged as high bot/spam risk",
        )

    return LeafReview(leaf_name="SOURCE_BOT_LEAF", passed=True, score_delta=0.05)


def run_contradiction_metric_leaf(claim: ClaimNode) -> LeafReview:
    warning = check_claim_metric_sanity(claim)
    if warning:
        return LeafReview(
            leaf_name="CONTRADICTION_METRIC_LEAF",
            passed=False,
            score_delta=-0.35,
            flag_reason=warning,
        )

    if claim.contradicts_claim_ids or claim.refuting_source_ids:
        return LeafReview(
            leaf_name="CONTRADICTION_METRIC_LEAF",
            passed=False,
            score_delta=-0.2,
            flag_reason="Claim has linked contradictions or refuting sources",
        )

    return LeafReview(leaf_name="CONTRADICTION_METRIC_LEAF", passed=True, score_delta=0.05)


def run_horizon_context_leaf(claim: ClaimNode) -> LeafReview:
    if claim.claim_type == "PROJECTED_IMPACT" and claim.horizon == "IMMEDIATE":
        return LeafReview(
            leaf_name="HORIZON_CONTEXT_LEAF",
            passed=False,
            score_delta=-0.1,
            flag_reason="Projected impact tagged as IMMEDIATE; review time horizon",
        )
    return LeafReview(leaf_name="HORIZON_CONTEXT_LEAF", passed=True, score_delta=0.0)


def review_claim_leaves(
    claim: ClaimNode, sources_by_id: dict[str, SourceDoc], min_independent: int = 2
) -> list[LeafReview]:
    return [
        run_source_bot_leaf(claim, sources_by_id, min_independent=min_independent),
        run_contradiction_metric_leaf(claim),
        run_horizon_context_leaf(claim),
    ]
