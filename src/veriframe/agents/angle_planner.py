from __future__ import annotations

import json
import urllib.request


def _ollama_generate(prompt: str, model: str = "llama3.2:3b", timeout: int = 25) -> str:
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 220},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return str(data.get("response", "")).strip()


def plan_core_angles(topic: str, model: str = "llama3.2:3b") -> list[str]:
    """Decompose a topic into 5 distinct investigative search angles before scraping."""
    fallback = [
        f"{topic} latest news overview",
        f"{topic} technology specifications milestones",
        f"{topic} budget funding investment cost",
        f"{topic} criticism challenges risks concerns",
        f"{topic} timeline history background",
    ]
    prompt = (
        f"You are an investigative news editor.\n"
        f"Break the topic '{topic}' into exactly 5 distinct search queries to find ALL angles "
        f"(overview, technology/details, budget/funding, criticism/challenges, timeline/history).\n"
        f"Avoid repeating only one politician's name. Return ONLY a JSON list of 5 strings."
    )
    try:
        raw = _ollama_generate(prompt, model=model)
        start, end = raw.find("["), raw.rfind("]")
        if start != -1 and end > start:
            items = json.loads(raw[start : end + 1])
            clean = [str(x).strip() for x in items if str(x).strip()][:5]
            if len(clean) >= 3:
                return clean
    except Exception:
        pass
    return fallback
