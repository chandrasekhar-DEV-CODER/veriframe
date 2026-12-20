import re
from collections import defaultdict
from dataclasses import dataclass

from veriframe.agents.research_agent import fetch_rss_sources
from veriframe.hygiene.bot_syndication_filter import apply_syndication_and_bot_hygiene
from veriframe.hygiene.metric_sanity import extract_numbers_and_units
from veriframe.state.models import ClaimNode, SourceDoc
from veriframe.storage.cache_store import CacheStore
from veriframe.storage.graph_store import NetworkXGraphStore, compute_claim_confidence

_STOP = {
    "latest", "reporting", "on", "the", "a", "an", "and", "or", "in", "of",
    "to", "for", "with", "coverage", "highlights", "ongoing", "developments",
    "drivers", "around", "stakeholders", "audiences", "tracking", "should",
    "monitor", "verified", "updates", "review", "2025", "2026", "2027",
}

_REFUTE_MARKERS = {
    "delay", "delayed", "delays", "cancel", "cancelled", "canceled", "halt",
    "halted", "fail", "failed", "fails", "dispute", "disputed", "deny",
    "denied", "denies", "reject", "rejected", "miss", "missed", "slump",
    "drop", "dropped", "shortfall", "scrapped", "postponed", "opposition",
    "criticism", "critics", "contrary", "contradict", "debunk", "false",
}


def _extract_keywords(text: str, max_words: int = 4) -> str:
    tokens = re.findall(r"[A-Za-z0-9]{3,}", text)
    kept = [t for t in tokens if t.lower() not in _STOP]
    return " ".join(kept[:max_words]) or " ".join(tokens[:max_words])


def _anchor_tokens(root_claims: list[ClaimNode]) -> set[str]:
    text = " ".join(" ".join(c.entities) or c.statement for c in root_claims)
    tokens = re.findall(r"[A-Za-z]{3,}", text.lower())
    return {t for t in tokens if t not in _STOP}


def _passes_drift_gate(title: str, anchors: set[str], min_overlap: int = 2) -> bool:
    """Rejects off-topic child articles that drop too many root anchor keywords."""
    if not anchors:
        return True
    words = set(re.findall(r"[A-Za-z]{3,}", title.lower()))
    needed = min(min_overlap, len(anchors))
    return len(words & anchors) >= needed


def classify_edge_relation(parent_text: str, child_text: str, depth: int) -> str:
    """
    Classifies parent->child relation by actual text cues instead of hardcoding depth == 4:
    - REFUTES: child contains explicit contradiction/delay/failure cues or conflicting number+unit
    - CAUSES: layer 3 causal expansion without contradiction cues
    - IMPACTS: layer 5+ downstream impact expansion without contradiction cues
    - SUPPORTS: default corroborating link
    """
    child_tokens = set(re.findall(r"[A-Za-z]{3,}", child_text.lower()))
    if child_tokens & _REFUTE_MARKERS:
        return "REFUTES"

    p_nums = {unit: val for val, unit in extract_numbers_and_units(parent_text) if unit}
    c_nums = {unit: val for val, unit in extract_numbers_and_units(child_text) if unit}
    for unit, p_val in p_nums.items():
        if unit in c_nums and p_val > 0:
            ratio = abs(c_nums[unit] - p_val) / p_val
            if ratio >= 0.5:
                return "REFUTES"

    if depth == 3:
        return "CAUSES"
    if depth >= 5:
        return "IMPACTS"
    return "SUPPORTS"


@dataclass
class LayerEdge:
    parent_claim_id: str
    child_claim_id: str
    relation: str  # SUPPORTS | REFUTES | CAUSES | IMPACTS
    depth: int
    weight: float


def spawn_layer_queries(claim: ClaimNode, depth: int) -> list[str]:
    base = _extract_keywords(" ".join(claim.entities) or claim.statement, max_words=4)
    if depth == 1:
        return [f"{base} official confirmation"]
    if depth == 2:
        return [f"{base} government policy"]
    if depth == 3:
        return [f"{base} cause supply chain"]
    if depth == 4:
        return [f"{base} delay criticism challenge"]
    return [f"{base} jobs impact"]


def propagate_weights_bottom_up(
    claims: list[ClaimNode],
    sources_by_id: dict[str, SourceDoc],
    edges: list[LayerEdge],
    hop_decay: float = 0.85,
    contradiction_lambda: float = 1.25,
    max_iterations: int = 2,
) -> dict[str, float]:
    scores: dict[str, float] = {
        c.claim_id: min(
            0.92,
            compute_claim_confidence(
                c, sources_by_id, contradiction_lambda=contradiction_lambda
            ),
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
                    delta += 0.12 * e.weight * child_score * decay
                elif e.relation == "REFUTES":
                    delta -= 0.28 * e.weight * child_score * decay
            next_scores[parent_id] = max(0.0, min(0.95, round(base + delta, 4)))
        scores = next_scores

    return scores


def run_recursive_verification(
    root_claims: list[ClaimNode],
    initial_sources: list[SourceDoc],
    cache: CacheStore | None = None,
    max_depth: int = 5,
    expand_live: bool = False,
) -> tuple[list[ClaimNode], list[SourceDoc], list[LayerEdge], NetworkXGraphStore]:
    cache = cache or CacheStore(replay_mode=not expand_live)
    all_sources = apply_syndication_and_bot_hygiene(list(initial_sources))
    sources_by_id = {s.source_id: s for s in all_sources}
    all_claims = list(root_claims)
    edges: list[LayerEdge] = []
    anchors = _anchor_tokens(root_claims)
    seen_titles = {c.statement.lower() for c in root_claims}

    frontier = list(root_claims)
    for depth in range(1, max_depth + 1):
        if not frontier or not expand_live:
            break

        next_frontier: list[ClaimNode] = []
        for parent in frontier[:2]:
            for q in spawn_layer_queries(parent, depth):
                fetched = fetch_rss_sources(q, cache=cache, max_items_per_query=4)
                if not fetched:
                    continue
                cleaned = apply_syndication_and_bot_hygiene(fetched)
                on_topic = [
                    s for s in cleaned
                    if _passes_drift_gate(s.title, anchors)
                    and s.title.lower() not in seen_titles
                ]
                if not on_topic:
                    continue

                chosen = on_topic[0]
                seen_titles.add(chosen.title.lower())
                for src in on_topic[:2]:
                    sources_by_id[src.source_id] = src

                child_id = f"{parent.claim_id}_L{depth}_{len(all_claims)}"
                relation = classify_edge_relation(parent.statement, chosen.title, depth=depth)
                child = ClaimNode(
                    claim_id=child_id,
                    statement=chosen.title,
                    claim_type="CAUSE" if depth == 3 else ("AFFECTED_GROUP" if depth >= 5 else "FACT"),
                    horizon="NEAR_TERM" if depth >= 3 else "IMMEDIATE",
                    entities=parent.entities,
                    supporting_source_ids=[s.source_id for s in on_topic[:2]],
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
                        weight=chosen.credibility_weight * (1.0 - chosen.bot_or_spam_risk),
                    )
                )
        frontier = next_frontier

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
