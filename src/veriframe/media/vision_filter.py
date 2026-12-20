import hashlib
from pathlib import Path

from veriframe.state.models import MediaAsset


def _compute_blur_and_dims(local_path: str) -> tuple[float, int, int, str]:
    path = Path(local_path)
    if not path.exists():
        return 0.0, 0, 0, ""

    raw_hash = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    try:
        import cv2

        img = cv2.imread(str(path))
        if img is None:
            return 0.0, 0, 0, raw_hash
        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        return round(blur_score, 2), w, h, raw_hash
    except Exception:
        return 0.0, 0, 0, raw_hash


def filter_and_dedup_media(
    assets: list[MediaAsset], min_blur_score: float = 80.0
) -> list[MediaAsset]:
    """Filters out blurry, restricted, or duplicate visual assets."""
    seen_hashes: set[str] = set()
    passed: list[MediaAsset] = []

    for asset in assets:
        if asset.license_tier == "RESTRICTED" or not asset.context_safe:
            continue

        updated = asset
        if asset.local_path:
            blur, w, h, vhash = _compute_blur_and_dims(asset.local_path)
            if vhash and vhash in seen_hashes:
                continue
            if vhash:
                seen_hashes.add(vhash)

            aspect = round(w / h, 3) if h > 0 else 0.0
            if asset.media_type == "IMAGE" and blur < min_blur_score:
                continue

            updated = asset.model_copy(
                update={
                    "blur_score": blur,
                    "width": w,
                    "height": h,
                    "aspect_ratio": aspect,
                    "visual_hash": vhash,
                }
            )
        else:
            # Card / metadata-only fixture asset
            vhash = asset.visual_hash or hashlib.sha256(asset.uri.encode("utf-8")).hexdigest()[:16]
            if vhash in seen_hashes:
                continue
            seen_hashes.add(vhash)
            updated = asset.model_copy(update={"visual_hash": vhash})

        passed.append(updated)

    return passed
