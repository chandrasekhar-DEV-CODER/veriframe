import hashlib
import json
from pathlib import Path
from typing import Any


class CacheStore:
    def __init__(self, cache_dir: str = ".cache", replay_mode: bool = False):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.replay_mode = replay_mode

    @staticmethod
    def make_key(namespace: str, payload: str) -> str:
        digest = hashlib.sha256(f"{namespace}:{payload}".encode("utf-8")).hexdigest()
        return f"{namespace}_{digest[:24]}"

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def set(self, key: str, value: Any) -> None:
        if self.replay_mode:
            return
        self._path(key).write_text(
            json.dumps(value, indent=2, default=str), encoding="utf-8"
        )
