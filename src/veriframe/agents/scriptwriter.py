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


def _trim_complete_sentence(text: str, max_chars: int = 220) -> str:
    """Trim text cleanly at a sentence boundary so voiceover never cuts off mid-sentence."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned if cleaned[-1] in ".!?" else cleaned + "."
    window = cleaned[:max_chars]
    last_end = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if last_end > 40:
        return window[: last_end + 1].strip()
    cut = window.rsplit(" ", 1)[0].strip()
    return (cut + ".") if cut and cut[-1] not in ".!?" else cut


def build_high_retention_beats(topic: str, claims: list[dict], max_beats: int = 4) -> list[dict]:
    """Build punchy VR Raja / Ajude-style 4-beat documentary script (auto-upgrades to Gemini when keyed)."""
    from veriframe.config.providers import detect_providers
    from veriframe.config.gemini_client import gemini_generate_json

    routing = detect_providers()
    if routing.llm_backend == "gemini":
        facts = "\n".join(
            f"- [{c.get('verification_status', 'UNCORROBORATED')}] {c.get('statement', '')}"
            for c in claims[:12]
            if c.get("statement")
        ) or f"- Topic: {topic}"
        prompt = (
            f"You are a high-retention investigative video scriptwriter (VR Raja / Ajude style) for '{topic}'.\n"
            f"Evidence notes:\n{facts}\n\n"
            "Return strictly JSON with key 'beats': a list of exactly 4 objects in order "
            "[HOOK, REVEAL, REALITY_CHECK, OUTRO]. Each object must have:\n"
            "- 'tag': 'HOOK' | 'REVEAL' | 'REALITY_CHECK' | 'OUTRO'\n"
            "- 'spoken': 1-2 punchy, natural spoken sentences (no 'Welcome to', no filler, max 28 words each)\n"
            "- 'caption': short 6-10 word on-screen headline\n"
            "- 'is_presenter': true for HOOK and OUTRO, false for REVEAL and REALITY_CHECK.\n"
            "Do not invent specific numbers or dates not supported by the topic or evidence."
        )
        gem = gemini_generate_json(prompt)
        if isinstance(gem, dict) and isinstance(gem.get("beats"), list) and len(gem["beats"]) >= 3:
            cleaned = []
            for b in gem["beats"][:max_beats]:
                if not isinstance(b, dict) or not b.get("spoken"):
                    continue
                cleaned.append({
                    "tag": str(b.get("tag", "BEAT")).upper(),
                    "spoken": _trim_complete_sentence(str(b["spoken"]), 220),
                    "caption": _trim_complete_sentence(str(b.get("caption") or b["spoken"]), 90),
                    "is_presenter": bool(b.get("is_presenter", False)),
                })
            if len(cleaned) >= 3:
                return cleaned

    t = (topic or "This development").strip()
    verified = [c for c in claims if str(c.get("verification_status", "")).upper() == "VERIFIED"]
    contested = [c for c in claims if str(c.get("verification_status", "")).upper() == "CONTESTED"]

    def _stmt(pool: list[dict], idx: int, fallback: str) -> str:
        if idx < len(pool) and pool[idx].get("statement"):
            return _trim_complete_sentence(str(pool[idx]["statement"]))
        return fallback

    hook_text = (
        f"Everyone is talking about {t}—but here is what the verified evidence actually shows."
        if contested
        else f"Here is the real story behind {t}, stripped of hype and cross-checked across sources."
    )
    reveal_text = _stmt(verified or claims, 0, f"Multiple reports now track major developments around {t}.")
    catch_text = (
        f"Reality check: {len(contested)} claims are still contested across outlets. "
        + _stmt(contested, 0, "Independent confirmation is still pending on key numbers.")
        if contested
        else _stmt(claims, 1, "Independent sources agree on the core direction, though full timelines remain under watch.")
    )
    outro_text = _stmt(claims, 2, f"Watch the official filings and budgets next—that will decide whether {t} delivers.")

    beats = [
        {"tag": "HOOK", "spoken": _trim_complete_sentence(hook_text), "caption": _trim_complete_sentence(hook_text, 120), "is_presenter": True},
        {"tag": "REVEAL", "spoken": reveal_text, "caption": _trim_complete_sentence(reveal_text, 120), "is_presenter": False},
        {"tag": "REALITY_CHECK", "spoken": _trim_complete_sentence(catch_text), "caption": _trim_complete_sentence(catch_text, 120), "is_presenter": False},
        {"tag": "OUTRO", "spoken": outro_text, "caption": _trim_complete_sentence(outro_text, 120), "is_presenter": True},
    ]
    return beats[:max_beats]
