import json
import math
from abc import ABC, abstractmethod
from collections import defaultdict
from pathlib import Path

import networkx as nx

from veriframe.state.models import ClaimNode, MediaAsset, SourceDoc


def compute_claim_confidence(
    claim: ClaimNode,
    sources_by_id: dict[str, SourceDoc],
    contradiction_lambda: float = 1.25,
) -> float:
    """Cluster-aware confidence score preventing syndicated duplicates from inflating support."""

    def effective_weight(source_ids: list[str]) -> float:
        clusters: dict[str, list[SourceDoc]] = defaultdict(list)
        for sid in source_ids:
            src = sources_by_id.get(sid)
            if not src:
                continue
            key = src.cluster_id or src.source_id
            clusters[key].append(src)

        total = 0.0
        for docs in clusters.values():
            best = max(d.credibility_weight * (1.0 - d.bot_or_spam_risk) for d in docs)
            total += best / math.sqrt(len(docs))
        return total

    sup = effective_weight(claim.supporting_source_ids)
    ref = effective_weight(claim.refuting_source_ids)
    raw = (sup - contradiction_lambda * ref) / (sup + 1e-6)
    return max(0.0, min(1.0, round(raw, 4)))


class GraphStore(ABC):
    @abstractmethod
    def upsert_source(self, source: SourceDoc) -> None: ...

    @abstractmethod
    def upsert_claim(self, claim: ClaimNode) -> None: ...

    @abstractmethod
    def upsert_media(self, asset: MediaAsset) -> None: ...

    @abstractmethod
    def get_verified_claims(self, min_confidence: float = 0.65) -> list[ClaimNode]: ...

    @abstractmethod
    def export_snapshot(self, output_path: str) -> str: ...


class NetworkXGraphStore(GraphStore):
    def __init__(self) -> None:
        self.graph = nx.MultiDiGraph()
        self.sources: dict[str, SourceDoc] = {}
        self.claims: dict[str, ClaimNode] = {}
        self.media: dict[str, MediaAsset] = {}

    def upsert_source(self, source: SourceDoc) -> None:
        self.sources[source.source_id] = source
        self.graph.add_node(source.source_id, kind="Source", **source.model_dump())

    def upsert_claim(self, claim: ClaimNode) -> None:
        self.claims[claim.claim_id] = claim
        self.graph.add_node(claim.claim_id, kind="Claim", **claim.model_dump())

        for sid in claim.supporting_source_ids:
            if sid in self.sources:
                self.graph.add_edge(sid, claim.claim_id, relation="SUPPORTS")
        for sid in claim.refuting_source_ids:
            if sid in self.sources:
                self.graph.add_edge(sid, claim.claim_id, relation="REFUTES")
        for cid in claim.contradicts_claim_ids:
            self.graph.add_edge(claim.claim_id, cid, relation="CONTRADICTS")
        for cid in claim.causes_claim_ids:
            self.graph.add_edge(claim.claim_id, cid, relation="CAUSES_OR_LEADS_TO")
        for entity in claim.entities:
            node_id = f"entity:{entity.lower().replace(' ', '_')}"
            self.graph.add_node(node_id, kind="Entity", name=entity)
            self.graph.add_edge(claim.claim_id, node_id, relation="MENTIONS")

    def upsert_media(self, asset: MediaAsset) -> None:
        self.media[asset.asset_id] = asset
        self.graph.add_node(asset.asset_id, kind="MediaAsset", **asset.model_dump())
        for cid in asset.linked_claim_ids:
            self.graph.add_edge(asset.asset_id, cid, relation="ILLUSTRATES")

    def get_verified_claims(self, min_confidence: float = 0.65) -> list[ClaimNode]:
        return [
            c
            for c in self.claims.values()
            if c.verification_status == "VERIFIED" and c.confidence_score >= min_confidence
        ]

    def export_snapshot(self, output_path: str) -> str:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "node_count": self.graph.number_of_nodes(),
            "edge_count": self.graph.number_of_edges(),
            "sources": [s.model_dump(mode="json") for s in self.sources.values()],
            "claims": [c.model_dump(mode="json") for c in self.claims.values()],
            "media": [m.model_dump(mode="json") for m in self.media.values()],
            "edges": [
                {"from": u, "to": v, "relation": data.get("relation", "LINK")}
                for u, v, data in self.graph.edges(data=True)
            ],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return str(path)
