from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VerifyModelSpec:
    provider: str
    model_id: str
    env_key: str
    supports_vision: bool
    priority: int


def is_verify_api_approved(explicit_override: bool | None = None) -> bool:
    if explicit_override is not None:
        return bool(explicit_override)
    return os.getenv("VERIFRAME_ALLOW_VERIFY_API", "0").strip().lower() in {"1", "true", "yes"}


def get_verify_api_chain(require_vision: bool = False) -> list[VerifyModelSpec]:
    primary = os.getenv("VERIFRAME_VERIFY_API_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    fallback = os.getenv("VERIFRAME_VERIFY_API_FALLBACK_MODEL", "gemini-2.0-flash-lite").strip()

    chain = [
        VerifyModelSpec(
            provider="gemini_api",
            model_id=primary,
            env_key="GEMINI_API_KEY",
            supports_vision=True,
            priority=1,
        )
    ]
    if fallback and fallback != primary:
        chain.append(
            VerifyModelSpec(
                provider="gemini_api",
                model_id=fallback,
                env_key="GEMINI_API_KEY",
                supports_vision=True,
                priority=2,
            )
        )

    chain.sort(key=lambda m: m.priority)
    configured: list[VerifyModelSpec] = []
    for spec in chain:
        if require_vision and not spec.supports_vision:
            continue
        if os.getenv(spec.env_key, "").strip():
            configured.append(spec)
    return configured


def _invoke_gemini_verify(
    spec: VerifyModelSpec,
    topic: str,
    claim_or_caption: str,
    image_path: Path | None = None,
) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    api_key = os.getenv(spec.env_key, "").strip()
    client = genai.Client(api_key=api_key)

    prompt = (
        f"Verify strictly if the content/image matches the topic '{topic}'. "
        f"Caption/Claim: '{claim_or_caption}'. "
        'Respond ONLY with JSON: {"relevant": true/false, "is_slide_or_logo": true/false, "reason": "short string"}'
    )
    contents: list[Any] = [prompt]
    if image_path is not None and Path(image_path).is_file():
        img_bytes = Path(image_path).read_bytes()
        mime = "image/png" if str(image_path).lower().endswith(".png") else "image/jpeg"
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type=mime))

    resp = client.models.generate_content(
        model=spec.model_id,
        contents=contents,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    raw = (getattr(resp, "text", None) or "").strip()
    parsed = json.loads(raw)
    return {
        "relevant": bool(parsed.get("relevant", False)),
        "is_slide_or_logo": bool(parsed.get("is_slide_or_logo", False)),
        "reason": str(parsed.get("reason", "")).strip(),
    }


def _local_heuristic_verify(
    topic: str,
    claim_or_caption: str,
    image_path: Path | None = None,
) -> dict[str, Any]:
    from veriframe.media.vision_filter import is_blocked_by_name_or_text, is_slide_or_ui_frame

    if image_path is not None and Path(image_path).is_file():
        if is_blocked_by_name_or_text(str(image_path.name)):
            return {"relevant": False, "is_slide_or_logo": True, "reason": "blocked_by_filename"}
        if is_slide_or_ui_frame(image_path):
            return {"relevant": False, "is_slide_or_logo": True, "reason": "detected_slide_or_ui_frame"}

    stop = {"and", "the", "for", "with", "from", "into", "over", "under", "news", "live", "mission", "missions"}
    topic_tokens = {
        t.strip(".,:;!?()[]{}\"'").lower()
        for t in (topic or "").split()
        if len(t.strip(".,:;!?()[]{}\"'")) >= 3 and t.strip(".,:;!?()[]{}\"'").lower() not in stop
    }
    hay = f"{claim_or_caption or ''} {image_path.name if image_path else ''}".lower()
    overlap = not topic_tokens or any(tok in hay for tok in topic_tokens)
    return {
        "relevant": overlap,
        "is_slide_or_logo": False,
        "reason": "local_token_overlap" if overlap else "local_no_topic_overlap",
    }


def verify_asset_with_priority(
    topic: str,
    claim_or_caption: str,
    image_path: Path | None = None,
    allow_api: bool | None = None,
) -> dict[str, Any]:
    """
    Priority verification & filtering:
      1. Primary API verifier (if approved + key set)
      2. Secondary API fallback verifier
      3. Deterministic local heuristic filter (always available)
    """
    approved = is_verify_api_approved(allow_api)
    chain = get_verify_api_chain(require_vision=image_path is not None)
    attempts: list[dict[str, Any]] = []

    if approved:
        for spec in chain:
            try:
                verdict = _invoke_gemini_verify(spec, topic, claim_or_caption, image_path=image_path)
                attempts.append({"mode": "api_chain", "model_id": spec.model_id, "ok": True})
                return {
                    **verdict,
                    "passed": bool(verdict["relevant"] and not verdict["is_slide_or_logo"]),
                    "stage": "api_chain",
                    "model_id": spec.model_id,
                    "attempts": attempts,
                }
            except Exception as exc:
                attempts.append({
                    "mode": "api_chain",
                    "model_id": spec.model_id,
                    "ok": False,
                    "error": str(exc),
                })

    local_verdict = _local_heuristic_verify(topic, claim_or_caption, image_path=image_path)
    attempts.append({"mode": "local_heuristic", "model_id": "vision_filter+tokens", "ok": True})
    return {
        **local_verdict,
        "passed": bool(local_verdict["relevant"] and not local_verdict["is_slide_or_logo"]),
        "stage": "local_heuristic_fallback",
        "model_id": "vision_filter+tokens",
        "attempts": attempts,
    }
