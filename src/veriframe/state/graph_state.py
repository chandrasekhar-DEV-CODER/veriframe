import operator
from typing import Annotated, Literal
from typing_extensions import TypedDict

from veriframe.state.models import (
    ClaimNode,
    MediaAsset,
    PipelineError,
    RunManifest,
    RunStatus,
    ScriptSpec,
    SourceDoc,
)


class VideoPipelineState(TypedDict):
    run_id: str
    output_dir: str
    prompt: str
    aspect_mode: Literal["9:16", "16:9"]
    target_duration_sec: int
    hitl_enabled: bool
    hitl_approved: bool
    replay_mode: bool
    max_depth: int
    expand_live: bool

    sub_queries: list[str]
    sources: Annotated[list[SourceDoc], operator.add]
    claims: Annotated[list[ClaimNode], operator.add]
    verified_claims: list[ClaimNode]
    media_assets: Annotated[list[MediaAsset], operator.add]

    script: ScriptSpec | None
    audit_feedback: list[str]
    script_retry_count: int

    degraded_mode: bool
    errors: Annotated[list[PipelineError], operator.add]
    status: RunStatus
    manifest: RunManifest | None
