import json
import re

from veriframe.agents.base import ModelProvider
from veriframe.state.models import ClaimNode, SourceDoc

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(text: str) -> str:
    return " ".join(_HTML_TAG_RE.sub(" ", text).split()).strip()


def extract_claims_from_sources(
    prompt: str,
    sources: list[SourceDoc],
    provider: ModelProvider | None = None,
) -> list[ClaimNode]:
    if not sources:
        return []

    provider = provider or ModelProvider()
    snippets = "\n".join(
        f"[{s.source_id}] ({s.domain}) {s.title} — {_clean_text(s.excerpt)[:220]}"
        for s in sources[:6]
    )
    llm_prompt = (
        f"Topic: {prompt}\n"
        "Extract 3 concise, verifiable claims strictly from the sources below.\n"
        "Return ONLY a JSON array of objects with keys: "
        "claim_id, statement, claim_type (FACT|CAUSE|AFFECTED_GROUP), "
        "horizon (IMMEDIATE|NEAR_TERM|STRUCTURAL), supporting_source_ids.\n\n"
        f"Sources:\n{snippets}"
    )

    raw = provider.generate_text(llm_prompt, use_smart=False)
    if raw:
        try:
            start = raw.find("[")
            end = raw.rfind("]") + 1
            if start != -1 and end > start:
                parsed = json.loads(raw[start:end])
                return [ClaimNode(**item) for item in parsed]
        except Exception:
            pass

    top_ids = [s.source_id for s in sources[:2]]
    s_fact = sources[0]
    s_cause = sources[1] if len(sources) > 1 else sources[0]
    s_impact = sources[2] if len(sources) > 2 else s_cause

    return [
        ClaimNode(
            claim_id="c_ext_1",
            statement=_clean_text(s_fact.title),
            claim_type="FACT",
            horizon="IMMEDIATE",
            entities=[prompt],
            supporting_source_ids=top_ids,
        ),
        ClaimNode(
            claim_id="c_ext_2",
            statement=_clean_text(s_cause.title),
            claim_type="CAUSE",
            horizon="NEAR_TERM",
            entities=[prompt],
            supporting_source_ids=[s_cause.source_id, s_fact.source_id]
            if s_cause.source_id != s_fact.source_id
            else top_ids,
        ),
        ClaimNode(
            claim_id="c_ext_3",
            statement=_clean_text(s_impact.title),
            claim_type="AFFECTED_GROUP",
            horizon="NEAR_TERM",
            entities=[prompt],
            supporting_source_ids=[s_impact.source_id, s_fact.source_id]
            if s_impact.source_id != s_fact.source_id
            else top_ids,
            affected_groups=["Industry stakeholders", "Regional workforce"],
        ),
    ]
