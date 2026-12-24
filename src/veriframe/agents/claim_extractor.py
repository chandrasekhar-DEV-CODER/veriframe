import json
import logging
import re

from veriframe.agents.base import ModelProvider
from veriframe.state.models import ClaimNode, SourceDoc

logger = logging.getLogger(__name__)

_ALLOWED_TYPES = {"FACT", "CAUSE", "AFFECTED_GROUP"}
_ALLOWED_HORIZONS = {"IMMEDIATE", "NEAR_TERM", "STRUCTURAL"}


def _clean_text(s: str) -> str:
    return " ".join((s or "").split()).strip()


def _fallback_claims(topic: str, sources: list[SourceDoc]) -> list[ClaimNode]:
    claims: list[ClaimNode] = []
    for idx, src in enumerate(sources[:cap], start=1):
        stmt = _clean_text(src.title or src.excerpt or f"{topic} update {idx}")
        if len(stmt) > 180:
            stmt = stmt[:177].rsplit(" ", 1)[0] + "..."
        ctype = ["FACT", "CAUSE", "AFFECTED_GROUP"][(idx - 1) % 3]
        claims.append(
            ClaimNode(
                claim_id=f"c_ext_{idx}",
                statement=stmt,
                claim_type=ctype,
                horizon="NEAR_TERM",
                supporting_source_ids=[src.source_id],
                confidence_score=max(0.4, min(0.95, float(src.credibility_weight or 0.7))),
                verification_status="UNCORROBORATED",
            )
        )
    return claims


def extract_claims_from_sources(
    topic: str,
    sources: list[SourceDoc],
    provider: ModelProvider | None = None,
    max_claims: int | None = None,
) -> list[ClaimNode]:
    if not sources:
        return []

    provider = provider or ModelProvider()
    cap = max(1, min(6, int(max_claims))) if max_claims is not None else 6
    valid_source_ids = {s.source_id for s in sources}

    source_lines = []
    for s in sources[:8]:
        body = _clean_text(s.excerpt or s.title)[:450]
        title = _clean_text(s.title)[:160]
        source_lines.append(f"[{s.source_id}] ({s.domain}) {title}: {body}")

    prompt = (
        f"Topic: {topic}\n"
        f"Extract up to {cap} concise, factual, non-redundant claims grounded strictly in the sources below.\n"
        "Classify each claim_type as FACT, CAUSE, or AFFECTED_GROUP, and horizon as IMMEDIATE, NEAR_TERM, or STRUCTURAL.\n"
        "Return ONLY a JSON object with key \"claims\": a list of objects having keys: "
        "statement, claim_type, horizon, supporting_source_ids.\n\n"
        "Sources:\n" + "\n".join(source_lines)
    )

    raw = provider.generate_text(prompt, use_smart=False, timeout_sec=90.0, response_format="json")
    if not raw:
        logger.warning("Ollama returned empty response for claim extraction on '%s'; using fallback.", topic)
        return _fallback_claims(topic, sources)

    try:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
        payload = json.loads(cleaned)
        items = payload.get("claims", payload) if isinstance(payload, dict) else payload
        if not isinstance(items, list) or not items:
            raise ValueError("No claims list in LLM JSON response")

        out: list[ClaimNode] = []
        for idx, item in enumerate(items[:cap], start=1):
            if not isinstance(item, dict):
                continue
            stmt = _clean_text(str(item.get("statement", "")))
            if not stmt:
                continue
            ctype = str(item.get("claim_type", "FACT")).upper()
            if ctype not in _ALLOWED_TYPES:
                ctype = "FACT"
            horizon = str(item.get("horizon", "NEAR_TERM")).upper()
            if horizon not in _ALLOWED_HORIZONS:
                horizon = "NEAR_TERM"
            raw_ids = item.get("supporting_source_ids") or []
            sup_ids = [str(sid) for sid in raw_ids if str(sid) in valid_source_ids]
            if not sup_ids:
                sup_ids = [sources[(idx - 1) % len(sources)].source_id]

            avg_cred = sum(
                float(s.credibility_weight or 0.7) for s in sources if s.source_id in sup_ids
            ) / max(1, len(sup_ids))

            out.append(
                ClaimNode(
                    claim_id=f"c_ext_{idx}",
                    statement=stmt,
                    claim_type=ctype,
                    horizon=horizon,
                    supporting_source_ids=sup_ids,
                    confidence_score=max(0.4, min(0.95, round(avg_cred, 2))),
                    verification_status="UNCORROBORATED",
                )
            )

        if out:
            return out
    except Exception as exc:
        logger.warning("Claim extraction JSON parse failed for '%s': %s", topic, exc)

    return _fallback_claims(topic, sources)
