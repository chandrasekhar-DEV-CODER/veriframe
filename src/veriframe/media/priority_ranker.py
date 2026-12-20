from veriframe.state.models import MediaAsset

_LICENSE_WEIGHT = {
    "PERMISSIVE": 1.0,
    "EDITORIAL_CITED": 0.85,
    "CARD_ONLY": 0.6,
    "GEN_AI_FALLBACK": 0.4,
    "RESTRICTED": 0.0,
}

_TYPE_WEIGHT = {
    "VIDEO": 1.0,
    "CHART": 0.9,
    "IMAGE": 0.8,
    "AUDIO_CUE": 0.5,
}


def rank_media_assets(assets: list[MediaAsset]) -> list[MediaAsset]:
    """Computes composite priority score and returns assets sorted highest first."""
    scored: list[MediaAsset] = []
    for asset in assets:
        lic_w = _LICENSE_WEIGHT.get(asset.license_tier, 0.5)
        type_w = _TYPE_WEIGHT.get(asset.media_type, 0.5)
        score = round(0.45 * asset.relevance_score + 0.35 * lic_w + 0.20 * type_w, 4)
        scored.append(asset.model_copy(update={"priority_score": score}))

    scored.sort(key=lambda a: a.priority_score, reverse=True)
    return scored
