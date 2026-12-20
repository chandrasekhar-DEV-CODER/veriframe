import re
from veriframe.state.models import SourceDoc


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    return set(words)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def estimate_bot_or_spam_risk(source: SourceDoc) -> float:
    text = f"{source.title} {source.excerpt}".strip()
    risk = 0.0
    if len(text) < 40:
        risk += 0.35
    exclamation_count = text.count("!")
    if exclamation_count >= 3:
        risk += 0.25
    upper_letters = sum(1 for ch in text if ch.isupper())
    alpha_letters = sum(1 for ch in text if ch.isalpha())
    if alpha_letters > 20 and (upper_letters / alpha_letters) > 0.45:
        risk += 0.25
    if any(tag in source.domain.lower() for tag in ("clickbait", "rumor", "anon-news")):
        risk += 0.20
    return min(1.0, round(risk, 3))


def apply_syndication_and_bot_hygiene(
    sources: list[SourceDoc], similarity_threshold: float = 0.65
) -> list[SourceDoc]:
    """Assigns cluster_id for near-duplicate/syndicated stories and scores bot/spam risk."""
    clusters: list[tuple[str, set[str]]] = []
    cleaned: list[SourceDoc] = []

    for idx, src in enumerate(sources):
        tokens = _tokenize(f"{src.title} {src.excerpt}")
        matched_cluster: str | None = None
        for cid, c_tokens in clusters:
            if _jaccard(tokens, c_tokens) >= similarity_threshold:
                matched_cluster = cid
                c_tokens |= tokens
                break

        if matched_cluster is None:
            matched_cluster = f"cluster_{idx + 1}"
            clusters.append((matched_cluster, tokens))

        bot_risk = max(src.bot_or_spam_risk, estimate_bot_or_spam_risk(src))
        cleaned.append(
            src.model_copy(
                update={
                    "cluster_id": matched_cluster,
                    "bot_or_spam_risk": bot_risk,
                }
            )
        )

    return cleaned
