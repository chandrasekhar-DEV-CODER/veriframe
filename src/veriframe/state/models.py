from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field

VerificationStatus = Literal["VERIFIED", "DISPUTED", "REJECTED", "UNCORROBORATED"]
HorizonTag = Literal["IMMEDIATE", "NEAR_TERM", "STRUCTURAL"]
ClaimType = Literal["FACT", "CAUSE", "PROJECTED_IMPACT", "AFFECTED_GROUP"]
BeatId = Literal["HOOK", "WHAT_HAPPENED", "CAUSES_AND_TRAJECTORY", "AFFECTED_AND_AWARENESS"]
MediaType = Literal["IMAGE", "VIDEO", "CHART", "AUDIO_CUE"]
LicenseTier = Literal["PERMISSIVE", "EDITORIAL_CITED", "CARD_ONLY", "GEN_AI_FALLBACK", "RESTRICTED"]
RunStatus = Literal[
    "RUNNING",
    "AWAITING_HITL",
    "COMPLETED",
    "COMPLETED_DEGRADED",
    "ABORTED_UNVERIFIED",
    "FAILED",
]


class SourceDoc(BaseModel):
    source_id: str
    url: str
    domain: str
    title: str
    excerpt: str
    published_at: datetime | None = None
    credibility_weight: float = Field(ge=0.0, le=1.0, default=0.5)
    cluster_id: str | None = None
    bot_or_spam_risk: float = Field(ge=0.0, le=1.0, default=0.0)
    content_hash: str


class LeafReview(BaseModel):
    leaf_name: Literal["SOURCE_BOT_LEAF", "CONTRADICTION_METRIC_LEAF", "HORIZON_CONTEXT_LEAF"]
    passed: bool
    score_delta: float = 0.0
    flag_reason: str | None = None


class ClaimNode(BaseModel):
    claim_id: str
    statement: str
    claim_type: ClaimType
    horizon: HorizonTag = "IMMEDIATE"
    entities: list[str] = Field(default_factory=list)
    supporting_source_ids: list[str] = Field(default_factory=list)
    refuting_source_ids: list[str] = Field(default_factory=list)
    contradicts_claim_ids: list[str] = Field(default_factory=list)
    causes_claim_ids: list[str] = Field(default_factory=list)
    affected_groups: list[str] = Field(default_factory=list)
    leaf_reviews: list[LeafReview] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    verification_status: VerificationStatus = "UNCORROBORATED"
    metric_warning: str | None = None


class MediaAsset(BaseModel):
    asset_id: str
    uri: str
    local_path: str | None = None
    media_type: MediaType
    width: int = 0
    height: int = 0
    aspect_ratio: float = 0.0
    blur_score: float = 0.0
    visual_hash: str = ""
    context_safe: bool = True
    license_tier: LicenseTier = "EDITORIAL_CITED"
    relevance_score: float = Field(ge=0.0, le=1.0, default=0.0)
    priority_score: float = 0.0
    linked_claim_ids: list[str] = Field(default_factory=list)
    source_label: str = ""


class ScriptBeat(BaseModel):
    beat_id: BeatId
    target_window: str
    duration_sec: float
    narration: str
    visual_query: str
    cited_claim_ids: list[str] = Field(default_factory=list)
    selected_asset_id: str | None = None
    source_badge: str = ""
    audio_cue: str | None = None


class ScriptSpec(BaseModel):
    topic: str
    total_duration_sec: float = 60.0
    beats: list[ScriptBeat]
    grounded_ratio: float = 0.0


class PipelineError(BaseModel):
    stage: str
    code: str
    message: str
    recoverable: bool = True
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RunManifest(BaseModel):
    run_id: str
    prompt: str
    status: RunStatus
    degraded_mode: bool
    script_retry_count: int
    verified_claim_count: int
    rejected_or_disputed_count: int
    errors: list[PipelineError] = Field(default_factory=list)
    output_video_path: str | None = None
    subtitles_path: str | None = None
    graph_snapshot_path: str | None = None
    langsmith_run_id: str | None = None
