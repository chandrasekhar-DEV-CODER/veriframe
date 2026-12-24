import re
from veriframe.config.providers import detect_providers
from veriframe.config.gemini_client import gemini_generate_json

_SOURCE_LEAK_RE = re.compile(
    r"\b(?:source\s*[:\-–—]|according to\s+(?:theprint|india today|the hindu|livemint|moneycontrol|firstpost|wion|business standard|swarajya|the hans india|dd news|news on air|republic world|bing news|google news)|from\s+(?:theprint|india today|the hindu|livemint|moneycontrol|firstpost|wion|business standard))\b[^.!?]*[.!?]?",
    re.IGNORECASE,
)


def _trim_complete_sentence(text: str, max_len: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len]
    for punct in (". ", "! ", "? ", "; ", ", "):
        idx = cut.rfind(punct)
        if idx > int(max_len * 0.45):
            return cut[: idx + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "..."


def _sanitize_spoken_line(line: str, seen_phrases: set[str]) -> str:
    s = _SOURCE_LEAK_RE.sub(" ", line or "")
    # Remove trailing " - Publisher Name" patterns often found in news headlines
    s = re.sub(
        r"\s+[-–—]\s+(?:ThePrint|India Today|The Hindu|Livemint|Moneycontrol(?:\.com)?|Firstpost|WION|Business Standard|Swarajya|The Hans India|DD News|News On AIR|Republic World|Adda247)\b.*$",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s+", " ", s).strip(" ,;-")
    if not s:
        return ""

    # Deduplicate repeated sentences or overlapping n-gram clauses
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    kept_parts: list[str] = []
    for p in parts:
        norm = re.sub(r"[^a-z0-9]+", " ", p.lower()).strip()
        words = norm.split()
        if len(words) >= 5:
            sig = " ".join(words[:7])
            if sig in seen_phrases or norm in seen_phrases:
                continue
            seen_phrases.add(sig)
            seen_phrases.add(norm)
        kept_parts.append(p)

    merged = " ".join(kept_parts).strip()
    if merged and merged[-1] not in ".!?":
        merged += "."
    return _trim_complete_sentence(merged, 230)


def build_high_retention_beats(topic: str, claims: list[dict], max_beats: int = 4) -> list[dict]:
    """
    Build tight, non-repetitive documentary beats (HOOK, REVEAL, REALITY_CHECK, OUTRO).
    Auto-upgrades to Gemini when GEMINI_API_KEY is configured; never speaks source names aloud.
    """
    routing = detect_providers()
    seen_phrases: set[str] = set()
    t = (topic or "This development").strip()

    evidence_lines = []
    for c in claims[:16]:
        stmt = str(c.get("statement") or "").strip()
        if not stmt:
            continue
        # Strip explicit "(source: ...)" tags before passing facts so the LLM doesn't read them aloud
        stmt_clean = re.sub(r"\s*\(source:[^)]*\)", "", stmt, flags=re.IGNORECASE).strip()
        if stmt_clean:
            evidence_lines.append(f"- {stmt_clean}")

    if routing.llm_backend == "gemini":
        facts_block = "\n".join(evidence_lines[:12]) if evidence_lines else f"- Topic: {t}"
        prompt = (
            f"You are a sharp investigative documentary scriptwriter (VR Raja / Ajude style) on '{t}'.\n"
            f"Extracted reporting notes:\n{facts_block}\n\n"
            "Write strictly JSON with key 'beats': a list of 4 objects in order "
            "[HOOK, REVEAL, REALITY_CHECK, OUTRO].\n"
            "STRICT RULES:\n"
            "1. NEVER say 'source', 'according to', publisher names, or 'welcome to'.\n"
            "2. NEVER repeat the same sentence or phrase across beats.\n"
            "3. Ground concrete milestones, initiatives, or claims in the reporting notes without inventing fake statistics or dates.\n"
            "4. Each beat needs:\n"
            "   - 'tag': 'HOOK' | 'REVEAL' | 'REALITY_CHECK' | 'OUTRO'\n"
            "   - 'spoken': 1-2 crisp, natural spoken sentences (max 32 words)\n"
            "   - 'caption': concise 5-8 word lower-third headline\n"
            "   - 'use_presenter': true for HOOK and OUTRO, false for REVEAL and REALITY_CHECK"
        )
        gem = gemini_generate_json(prompt)
        if isinstance(gem, dict) and isinstance(gem.get("beats"), list):
            out: list[dict] = []
            for b in gem["beats"][:max_beats]:
                if not isinstance(b, dict):
                    continue
                spoken = _sanitize_spoken_line(str(b.get("spoken") or ""), seen_phrases)
                if not spoken:
                    continue
                cap = _sanitize_spoken_line(str(b.get("caption") or spoken), set()).rstrip(".")
                out.append({
                    "tag": str(b.get("tag") or "BEAT").upper(),
                    "spoken": spoken,
                    "caption": _trim_complete_sentence(cap, 72),
                    "use_presenter": bool(b.get("use_presenter", False)),
                })
            if len(out) >= 3:
                return out

    # Zero-cost deterministic fallback with anti-repetition & zero spoken sources
    highlights = []
    for line in evidence_lines:
        raw = line.lstrip("- ").strip()
        cleaned = _sanitize_spoken_line(raw, seen_phrases)
        if cleaned and len(cleaned.split()) >= 6:
            highlights.append(cleaned)
        if len(highlights) >= 2:
            break

    h1 = highlights[0] if len(highlights) >= 1 else f"Major developments are accelerating around {t}."
    h2 = highlights[1] if len(highlights) >= 2 else f"Execution details and institutional backing for {t} are now drawing closer scrutiny."

    beats = [
        {
            "tag": "HOOK",
            "spoken": _sanitize_spoken_line(f"Why is {t} suddenly commanding attention right now, and what actually changes on the ground?", seen_phrases),
            "caption": _trim_complete_sentence(f"Why {t} Matters Now", 72),
            "use_presenter": True,
        },
        {
            "tag": "REVEAL",
            "spoken": h1,
            "caption": _trim_complete_sentence(h1.rstrip("."), 72),
            "use_presenter": False,
        },
        {
            "tag": "REALITY_CHECK",
            "spoken": _sanitize_spoken_line(f"{h2} Announcements alone do not guarantee timelines, funding flow, or real-world delivery.", seen_phrases),
            "caption": _trim_complete_sentence("Execution vs. Announcements", 72),
            "use_presenter": False,
        },
        {
            "tag": "OUTRO",
            "spoken": _sanitize_spoken_line(f"Watch how {t} moves from announcements to measurable milestones before taking a side.", seen_phrases),
            "caption": _trim_complete_sentence("What to Watch Next", 72),
            "use_presenter": True,
        },
    ]
    return [b for b in beats if b["spoken"]][:max_beats]
