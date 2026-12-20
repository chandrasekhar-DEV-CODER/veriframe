import os
from pathlib import Path
from typing import Any

import httpx
import yaml


def load_model_config(config_path: str = "config/pipeline.yaml") -> dict[str, Any]:
    path = Path(config_path)
    if not path.exists():
        return {
            "backend": "ollama",
            "fast_model": "llama3.2:3b",
            "smart_model": "qwen2.5:7b",
        }
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("models", {})


class ModelProvider:
    """Config-driven LLM adapter supporting local Ollama with zero-crash fallback."""

    def __init__(self, config_path: str = "config/pipeline.yaml") -> None:
        cfg = load_model_config(config_path)
        self.backend = os.getenv("MODEL_BACKEND", cfg.get("backend", "ollama"))
        self.fast_model = cfg.get("fast_model", "llama3.2:3b")
        self.smart_model = cfg.get("smart_model", "qwen2.5:7b")
        self.ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

    def generate_text(
        self, prompt: str, use_smart: bool = False, timeout_sec: float = 15.0
    ) -> str | None:
        if self.backend != "ollama":
            return None

        model = self.smart_model if use_smart else self.fast_model
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.post(
                    f"{self.ollama_base_url}/api/generate",
                    json={"model": model, "prompt": prompt, "stream": False},
                )
                resp.raise_for_status()
                return (resp.json().get("response") or "").strip() or None
        except Exception:
            return None
