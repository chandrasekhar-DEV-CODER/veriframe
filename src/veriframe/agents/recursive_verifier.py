from collections import defaultdict
from dataclasses import dataclass

from veriframe.agents.research_agent import fetch_rss_sources
from veriframe.hygiene.bot_syndication_filter import apply_syndication_and_bot_hygiene
from veriframe.state.models import ClaimNode, SourceDoc
from veriframe.storage.cache_store import CacheStore
from veriframe.storage.graph_store import NetworkXGraphStore, compute_claim_confidence


@dataclass
class LayerEdge:
    parent_claim_id: str
    child_claim_id: str
    relation: str  # SUPPORTS | REFUTES | CAUSES | IMPACTS
    depth: int
    weight: float


def spawn_layer_queries(claim: ClaimNode, depth: int) -> list[str]:
    """Generates focused follow-up queries based on the target layer depth."""
    core = claim.statement[:80]
    if depth == 1:
        return [f"{core} official confirmation independent report"]
    if depth == 2:
        return [f"{core} primary source government filing press release"]
    if depth == 3:
        return [f"{core} root cause history why happened"]
    if depth == 4:
        return [f"{core} criticism contradiction opposing data"]
    return [f"{core} who is affected impact risk"]


def propagate_weights_bottom_up(
    claims: list[ClaimNode],
    sources_by_id: dict[str, SourceDoc],
    edges: list[LayerEdge],
    hop_decay: float = 0.88,
    contradiction_lambda: float = 1.25,
    max_iterations: int = 2,
) -> dict[str, float]:
    """
    Iteratively propagates weighted support and contradictions from lower layers
    (L1–L5) back up to parent claims (L0).
    """
    scores: dict[str, float] = {
        c.claim_id: compute_claim_confidence(
            c, sources_by_id, contradiction_lambda=contradiction_lambda
        )
        for c in claims
    }

    children_by_parent: dict[str, list[LayerEdge]] = defaultdict(list)
    for e in edges:
        children_by_parent[e.parent_claim_id].append(e)

    for _ in range(max_iterations):
        next_scores = dict(scores)
        for parent_id, child_edges in children_by_parent.items():
            base = scores.get(parent_id, 0.5)
            delta = 0.0
            for e in child_edges:
                child_score = scores.get(e.child_claim_id, 0.0)
                decay = hop_decay ** max(e.depth, 1)
                if e.relation in {"SUPPORTS", "CAUSES", "IMPACTS"}:
                    delta += 0.15 * e.weight * child_score * decay
                elif e.relation == "REFUTES":
                    delta -= 0.30 * e.weight * child_score * decay
            next_scores[parent_id] = max(0.0, min(1.0, round(base + delta, 4)))
        scores = next_scores

    return scores


def run_recursive_verification(
    root_claims: list[ClaimNode],
    initial_sources: list[SourceDoc],
    cache: CacheStore | None = None,
    max_depth: int = 5,
    expand_live: bool = False,
) -> tuple[list[ClaimNode], list[SourceDoc], list[LayerEdge], NetworkXGraphStore]:
    """
    Builds a hierarchical weighted evidence graph:
    - Top-Down: expands L0 claims down to max_depth (live RSS only if expand_live=True)
    - Bottom-Up: propagates support & contradiction weights back up to L0
    """
    cache = cache or CacheStore(replay_mode=not expand_live)
    all_sources = apply_syndication_and_bot_hygiene(list(initial_sources))
    sources_by_id = {s.source_id: s for s in all_sources}
    all_claims = list(root_claims)
    edges: list[LayerEdge] = []

    frontier = list(root_claims)
    for depth in range(1, max_depth + 1):
        if not frontier or not expand_live:
            break

        next_frontier: list[ClaimNode] = []
        for parent in frontier[:2]:  # cap branching factor for local laptop speed
            for q in spawn_layer_queries(parent, depth):
                fetched = fetch_rss_sources(q, cache=cache, max_items_per_query=2)
                if not fetched:
                    continue
                cleaned = apply_syndication_and_bot_hygiene(fetched)
                for src in cleaned:
                    sources_by_id[src.source_id] = src

                child_id = f"{parent.claim_id}_L{depth}_{len(all_claims)}"
                relation = "REFUTES" if depth == 4 else ("CAUSES" if depth == 3 else "SUPPORTS")
                child = ClaimNode(
                    claim_id=child_id,
                    statement=cleaned[0].title,
                    claim_type="CAUSE" if depth == 3 else ("AFFECTED_GROUP" if depth >= 5 else "FACT"),
                    horizon="NEAR_TERM" if depth >= 3 else "IMMEDIATE",
                    entities=parent.entities,
                    supporting_source_ids=[s.source_id for s in cleaned[:2]],
                    contradicts_claim_ids=[parent.claim_id] if relation == "REFUTES" else [],
                )
                all_claims.append(child)
                next_frontier.append(child)
                edges.append(
                    LayerEdge(
                        parent_claim_id=parent.claim_id,
                        child_claim_id=child_id,
                        relation=relation,
                        depth=depth,
                        weight=cleaned[0].credibility_weight * (1.0 - cleaned[0].bot_or_spam_risk),
                    )
                )
        frontier = next_frontier

    # Add cross-links if claims already reference each other in initial fixture/graph
    for c in all_claims:
        for cid in c.causes_claim_ids:
            edges.append(LayerEdge(parent_claim_id=cid, child_claim_id=c.claim_id, relation="CAUSES", depth=2, weight=0.8))
        for cid in c.contradicts_claim_ids:
            edges.append(LayerEdge(parent_claim_id=cid, child_claim_id=c.claim_id, relation="REFUTES", depth=3, weight=0.9))

    final_scores = propagate_weights_bottom_up(all_claims, sources_by_id, edges)
    updated_claims: list[ClaimNode] = []
    store = NetworkXGraphStore()

    for src in sources_by_id.values():
        store.upsert_source(src)

    for c in all_claims:
        score = final_scores.get(c.claim_id, c.confidence_score)
        status = "VERIFIED" if score >= 0.65 else ("DISPUTED" if score >= 0.40 else "REJECTED")
        updated = c.model_copy(update={"confidence_score": score, "verification_status": status})
        updated_claims.append(updated)
        store.upsert_claim(updated)

    return updated_claims, list(sources_by_id.values()), edges, store
