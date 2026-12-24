import json
from pathlib import Path


class VisualManifest:
    """Tracks used images/clips per run so the renderer avoids repeating visuals."""

    def __init__(self, manifest_path: str | Path):
        self.path = Path(manifest_path)
        self.used_images: list[str] = []
        self.used_clips: list[str] = []
        self.cooldown_map: dict[str, int] = {}

    def pick_next(self, candidates: list[Path], cut_index: int, is_video: bool = False, cooldown: int = 8) -> Path | None:
        if not candidates:
            return None
        used_list = self.used_clips if is_video else self.used_images
        used_set = set(used_list)

        # 1. Prefer strictly unused assets first
        for c in candidates:
            key = c.name.lower()
            if key not in used_set:
                self._record(c, cut_index, is_video)
                return c

        # 2. If all assets were used at least once, pick the one outside the cooldown window (LRU)
        best = None
        best_gap = -1
        for c in candidates:
            key = c.name.lower()
            last_idx = self.cooldown_map.get(key, -9999)
            gap = cut_index - last_idx
            if gap >= cooldown and gap > best_gap:
                best = c
                best_gap = gap

        chosen = best or min(candidates, key=lambda c: self.cooldown_map.get(c.name.lower(), -9999))
        self._record(chosen, cut_index, is_video)
        return chosen

    def _record(self, path: Path, cut_index: int, is_video: bool) -> None:
        key = path.name.lower()
        target = self.used_clips if is_video else self.used_images
        if key not in target:
            target.append(key)
        self.cooldown_map[key] = cut_index

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "unique_images_used": len(self.used_images),
            "unique_clips_used": len(self.used_clips),
            "used_images": self.used_images,
            "used_clips": self.used_clips,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
