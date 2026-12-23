from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class MediaItem:
    media_type: str  # "image" | "video"
    source_url: str
    local_path: str
    width: int = 0
    height: int = 0
    relevance_score: float = 0.0


@dataclass
class SourceEvidenceTree:
    source_id: str
    seed_url: str
    final_url: str
    domain: str
    title: str
    status: str  # "OK" | "BLOCKED_OR_PAYWALLED" | "ERROR"
    full_text: str
    line_count: int
    long_summary: str = ""
    child_urls_followed: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    why_it_arose: list[str] = field(default_factory=list)
    reasons_and_root_causes: list[str] = field(default_factory=list)
    historical_timeline: list[str] = field(default_factory=list)
    budgets_and_figures: list[str] = field(default_factory=list)
    actors_and_quotes: list[str] = field(default_factory=list)
    media: list[MediaItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VerifiedClaimNode:
    claim_id: str
    statement: str
    category: str  # "FACT" | "QUOTE" | "CAUSE" | "BUDGET" | "TIMELINE" | "PROJECTION"
    verification_status: str  # "VERIFIED" | "CONTESTED" | "UNCORROBORATED"
    confidence: float
    supporting_source_ids: list[str] = field(default_factory=list)
    conflicting_notes: list[str] = field(default_factory=list)


@dataclass
class UnifiedEvidenceGraph:
    topic: str
    motto: str
    source_trees: list[SourceEvidenceTree] = field(default_factory=list)
    verified_claims: list[VerifiedClaimNode] = field(default_factory=list)
    expanded_search_queries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
