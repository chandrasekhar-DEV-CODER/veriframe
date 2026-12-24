from __future__ import annotations

import json
import re
import urllib.request

from veriframe.state.evidence_graph import UnifiedEvidenceGraph


def _call_ollama(prompt: str, model: str = "llama3.2:3b", timeout: int = 45) -> str:
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.3, "num_predict": 320},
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


def _is_on_topic(topic: str, text: str) -> bool:
    t_words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", topic)}
    s_words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", text)}
    return bool(t_words & s_words) or any(w in text.lower() for w in ("quantum", "budget", "crore", "million", "export"))


def write_broadcast_beats(
    graph: UnifiedEvidenceGraph,
    max_duration_sec: int = 40,
    model: str = "llama3.2:3b",
) -> list[dict] | None:
    """Use local LLM to turn verified/contested claims into a natural 4-beat anchor script."""
    topic = graph.topic
    on_topic_claims = [
        c for c in graph.verified_claims
        if _is_on_topic(topic, c.statement)
    ][:8]
    if not on_topic_claims:
        return None

    facts_block = "\n".join(
        f"- [{c.verification_status}] ({c.category}) {c.statement}"
        for c in on_topic_claims
    )
    target_words = max(45, int(max_duration_sec * 1.9))

    prompt = (
        f"You are a crisp TV news anchor writing a {max_duration_sec}-second briefing (around {target_words} words total) on: {topic}.\n"
        f"Motto: {graph.motto}\n"
        f"Facts:\n{facts_block}\n\n"
        f"Rules:\n"
        f"1. Write EXACTLY 4 short spoken beats as a JSON array of objects with keys: tag, spoken, caption.\n"
        f"2. Beat 1: Hook/Intro. Beat 2: Core Event. Beat 3: Causes/Timeline/Contested debate. Beat 4: Impact/Takeaway.\n"
        f"3. Drop any unrelated facts not directly about {topic}. Do NOT cut sentences mid-way.\n"
        f"4. Return ONLY valid JSON."
    )
    try:
        raw = _call_ollama(prompt, model=model)
        start, end = raw.find("["), raw.rfind("]")
        if start == -1 or end <= start:
            return None
        parsed = json.loads(raw[start : end + 1])
        if not isinstance(parsed, list) or len(parsed) < 2:
            return None
        beats: list[dict] = []
        for idx, item in enumerate(parsed[:4]):
            spoken = str(item.get("spoken", "")).strip()
            if not spoken:
                continue
            beats.append(
                {
                    "tag": str(item.get("tag", f"BEAT {idx+1}")).strip()[:42],
                    "spoken": spoken,
                    "caption": str(item.get("caption", spoken)).strip()[:90],
                    "is_presenter": idx == 0,
                }
            )
        return beats if len(beats) >= 2 else None
    except Exception:
        return None


def build_beats_with_fallback(
    graph: UnifiedEvidenceGraph,
    fallback_beats: list[dict],
    max_duration_sec: int = 40,
    model: str = "llama3.2:3b",
) -> list[dict]:
    """Use LLM 4-beat scriptwriter when available, else return existing deterministic beats."""
    llm_beats = write_broadcast_beats(graph, max_duration_sec=max_duration_sec, model=model)
    if llm_beats:
        return llm_beats
    return fallback_beats
