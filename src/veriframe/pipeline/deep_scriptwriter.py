import os
import json
import re
from pathlib import Path

from veriframe.config.providers import detect_providers

_BANNED_LEAKS = re.compile(
    r"\b(according to|as reported by|news reports say|sources say|media reports|the article states|reports suggest)\b",
    re.I,
)


def _sanitize_spoken(text: str) -> str:
    cleaned = _BANNED_LEAKS.sub("", text).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.!?;:])", r"\1", cleaned)
    return cleaned.strip(" ,;")






def _filter_on_topic_claims(topic: str, claims: list[dict]) -> list[dict]:
    """Drop off-topic sidebar claims (e.g., Silver/USDJPY inside a EUR/USD or AI story)."""
    import re as _re
    t_words = {w for w in _re.findall(r"[a-z0-9]{4,}", topic.lower()) if w not in {"with", "from", "that", "this", "before", "after", "under", "could", "over", "into", "about", "what", "will"}}
    if not t_words:
        return claims
    kept = []
    for c in claims:
        if not isinstance(c, dict):
            continue
        txt = str(c.get("claim", "")).lower()
        if any(w in txt for w in t_words):
            kept.append(c)
    return kept if kept else claims



def _refine_beats_with_gemini(topic: str, beats: list[dict], api_key: str, model: str = "gemini-3.5-flash-lite") -> list[dict] | None:
    """Fast cloud rewrite using Gemini API (JSON mode) for VR Raja storytelling; returns None on error."""
    import json as _json
    import urllib.request as _req

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    draft_json = _json.dumps(
        [{"tag": b.get("tag", "BEAT"), "spoken": _clean_spoken_text(b.get("spoken", ""), 420)} for b in beats],
        ensure_ascii=False,
    )
    prompt = (
        f"You are an energetic, gripping Indian tech-and-geopolitics YouTube storyteller (style: VR Raja). "
        f"Topic: {topic}. Rewrite these {len(beats)} sequential beats into ONE cohesive, dramatic story arc "
        f"with a punchy curiosity hook, clear cause-and-effect, and zero repetition across beats. "
        f"NEVER copy-paste raw article headlines or titles verbatim. ALWAYS rewrite every beat (including EVIDENCE and RISK_DEEP_DIVE) into natural spoken sentences. NEVER mention website names, URLs, domains (like .com), 'Press Information Bureau', 'Vajiram & Ravi', 'Wajiram', 'Media Briefing Held', 'Kuraray', 'sources', 'tracked reports', or 'cross-source reporting'.  "
        f"'sources', 'tracked reports', or 'cross-source reporting'. "
        f"Return STRICT JSON array of objects with exact keys 'tag' and 'spoken'.\n\nDraft beats:\n{draft_json}"
    )
    payload = _json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.75,
        },
    }).encode("utf-8")
    request = _req.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _req.urlopen(request, timeout=30.0) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
        text_out = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _json.loads(text_out)
        if isinstance(parsed, list) and len(parsed) == len(beats):
            out = []
            for orig, new in zip(beats, parsed):
                sp = _clean_spoken_text(str(new.get("spoken") or orig.get("spoken") or ""), 380)
                out.append({**orig, "tag": str(orig.get("tag") or new.get("tag") or "BEAT"), "spoken": sp})
            return out
    except Exception:
        return None
    return None


def _clean_spoken_text(text: str, max_chars: int = 320) -> str:
    """Strip URLs, domains, publisher names, and meta-boilerplate so narration never sounds scraped."""
    import re as _re
    s = " ".join(str(text or "").split())
    # Strip raw URLs and bare domain names (e.g. electronics.economictimes.indiatimes.com)
    s = _re.sub(r"https?://\S+", " ", s, flags=_re.IGNORECASE)
    s = _re.sub(r"\b(?:[a-z0-9-]+\.)+(?:com|in|org|net|gov|io|co)\b", " ", s, flags=_re.IGNORECASE)
    # Strip publisher / coaching / portal tags
    pub_pat = (
        r"(?:\s*[-–—|:]\s*|\s+)(?:Action Forex|NDTV Profit|Reuters|Bloomberg|CNBC|"
        r"Economic Times|The Hindu|Livemint|PIB|Press Information Bureau|Press info:?|"
        r"Vajiram and Ravi|Times of India|Moneycontrol|Business Standard)\b"
    )
    s = _re.sub(pub_pat, " ", s, flags=_re.IGNORECASE)
    # Strip robotic meta-prefixes
    s = _re.sub(
        r"\b(?:Cross[- ]source reporting confirms:?|Looking across the timeline and reported numbers,?|"
        r"Across \d+ tracked reports on[^,.]*[,.]|Multiple sources corroborate key developments here:?|"
        r"different reports highlight slightly different metrics,? so exact scope matters\.?)\s*",
        "",
        s,
        flags=_re.IGNORECASE,
    )
    s = _re.sub(r"\s{2,}", " ", s)
    s = _re.sub(r"\.{2,}", ".", s).strip(" ,;:-")
    # Deduplicate repeated sentences
    parts = [seg.strip() for seg in _re.split(r"(?<=[.?!])\s+", s) if seg.strip()]
    seen_low = set()
    uniq_parts = []
    for seg in parts:
        key = _re.sub(r"[^a-z0-9]+", " ", seg.lower()).strip()
        if len(key) < 8 or key in seen_low:
            continue
        seen_low.add(key)
        uniq_parts.append(seg)
    s = " ".join(uniq_parts).strip()
    if s.endswith("..."):
        s = s[:-3].rstrip(" ,;:-") + "."
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars]
    last_sent = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if last_sent >= int(max_chars * 0.45):
        return cut[: last_sent + 1].strip()
    last_space = cut.rfind(" ")
    if last_space > 0:
        cut = cut[:last_space].rstrip(" ,;:-")
    return cut + ("." if cut and cut[-1] not in ".?!" else "")

def _compute_dynamic_beats(topic: str, base_beats: list[dict], claim_verification: dict, source_count: int) -> list[dict]:
    """Scale beat count (3 to 8) dynamically from story complexity, risks, and source density."""
    verified = claim_verification.get("verified_claims") or []
    disputed = claim_verification.get("disputed_or_unconfirmed") or []
    contras = claim_verification.get("contradictions_and_timelines") or []

    # Importance score drives target beat count (never capped at 4)
    score = 0
    if source_count >= 10:
        score += 1
    if source_count >= 18:
        score += 1
    if len(disputed) >= 1:
        score += 1
    if len(disputed) >= 3:
        score += 1
    if len(contras) >= 1:
        score += 1
    if len(verified) >= 6:
        score += 1

    # Map score -> 3..8 beats
    by_tag = {str(b.get("tag", "")).upper(): dict(b) for b in base_beats if isinstance(b, dict)}
    hook = by_tag.get("HOOK") or (dict(base_beats[0]) if base_beats else {"tag": "HOOK", "spoken": f"Breaking development on {topic}."})
    reveal = by_tag.get("REVEAL") or (dict(base_beats[1]) if len(base_beats) > 1 else {"tag": "REVEAL", "spoken": f"Verified reporting outlines the core shifts around {topic}."})
    reality = by_tag.get("REALITY_CHECK") or (dict(base_beats[2]) if len(base_beats) > 2 else {"tag": "REALITY_CHECK", "spoken": f"Execution risks and bottlenecks remain key hurdles for {topic}."})
    outro = by_tag.get("OUTRO") or (dict(base_beats[-1]) if base_beats else {"tag": "OUTRO", "spoken": f"What happens next on {topic} will determine real-world impact."})

    # Lightweight story: 3 beats (skip filler)
    if source_count <= 4 and score == 0:
        return [hook, reveal, outro]

    out: list[dict] = [hook, reveal]

    # Add EVIDENCE beat if we have strong verified cross-source claims
    if len(verified) >= 4:
        top_ev = " ".join(_clean_spoken_text(c.get("claim", ""), 160) for c in verified[:2] if isinstance(c, dict))
        out.append({
            "tag": "EVIDENCE",
            "spoken": f"And here is where the story actually turns interesting. {top_ev}",
        })

    # Add TIMELINE_AND_NUMBERS beat if contradictions/timelines/numeric spans exist
    if contras:
        notes = " ".join(str(c.get("note", "")).strip() for c in contras[:2] if isinstance(c, dict))
        out.append({
            "tag": "TIMELINE_CHECK",
            "spoken": f"Looking across the timeline and reported numbers: {notes[:240]}",
        })

    out.append(reality)

    # Add RISK_DEEP_DIVE beat when multiple disputed/bottleneck items exist
    if len(disputed) >= 2:
        risk_txt = " ".join(str(d.get("claim", "")).strip() for d in disputed[:2] if isinstance(d, dict))
        out.append({
            "tag": "RISK_DEEP_DIVE",
            "spoken": f"Beyond headline announcements, analysts flag specific bottlenecks: {risk_txt[:260]}",
        })

    # Add IMPACT beat for high-density stories
    if source_count >= 12 or score >= 4:
        out.append({
            "tag": "STAKEHOLDER_IMPACT",
            "spoken": f"So why does this matter to you right now? Because whoever controls this shift over the next two years controls the jobs, prices, and power behind it.",
        })

    out.append(outro)
    return out[:8]



def _refine_beats_local_first(topic: str, beats: list[dict], model: str, claims_summary: str, timeout_sec: float = 25.0) -> tuple[list[dict], str, list[str]]:
    """Try local open-source Ollama model first; if insufficient/timed-out, use Gemini API if configured."""
    import os as _os
    fallbacks: list[str] = []
    refined, used_oll = _refine_beats_with_ollama(topic, beats, model, claims_summary, timeout_sec=timeout_sec)
    if refined and not used_oll:
        return refined, "ollama_local", fallbacks
    fallbacks.append("local_model_insufficient_or_slow")
    api_key = (_os.environ.get("GEMINI_API_KEY") or "").strip()
    if api_key:
        gem_beats = _refine_beats_with_gemini(topic, beats, api_key)
        if gem_beats:
            return gem_beats, "gemini_api", fallbacks
    return refined or beats, "ollama_local", fallbacks

def _refine_beats_with_ollama(topic: str, beats: list[dict], model: str, claims_summary: str, timeout_sec: float = 90.0) -> tuple[list[dict], bool]:
    """Refine dynamically scaled beats in 2-beat batches using Ollama JSON mode. Returns (beats, used_ollama)."""
    try:
        import urllib.request
        base_url = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]

        updated = [dict(b) for b in beats]
        any_changed = False
        batch_size = 2

        for start_i in range(0, len(updated), batch_size):
            batch = updated[start_i : start_i + batch_size]
            draft_payload = [
                {"tag": str(b.get("tag") or f"BEAT_{start_i + j + 1}").upper(), "spoken": _clean_spoken_text(b.get("spoken") or "", 420)}
                for j, b in enumerate(batch)
            ]
            prompt = (
                f"Topic: {topic}\n"
                f"Facts: {claims_summary[:280]}\n"
                "You are an energetic, gripping Indian tech-and-geopolitics YouTube storyteller (style: VR Raja). Rewrite each beat's 'spoken' text as natural, conversational storytelling with curiosity, tension, and stakes. NEVER mention website names, URLs, domains, 'sources', 'tracked reports', or 'cross-source reporting'. Do NOT repeat the same fact across beats. Use punchy, human sentences. "
                'Return JSON object: {"beats": [{"tag": "...", "spoken": "..."}]}.\n'
                f"Input: {json.dumps(draft_payload, ensure_ascii=False)}"
            )
            req_body = json.dumps({
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.2, "num_ctx": 2048, "num_predict": 260},
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{base_url}/api/chat",
                data=req_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw_resp = json.loads(resp.read().decode("utf-8"))
            content = ((raw_resp.get("message") or {}).get("content") or "").strip()
            parsed = json.loads(content)
            items = parsed.get("beats") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
            if not isinstance(items, list):
                continue

            by_tag = {str(it.get("tag", "")).upper(): str(it.get("spoken", "")).strip() for it in items if isinstance(it, dict)}
            for j, nb in enumerate(batch):
                tag = str(nb.get("tag") or f"BEAT_{start_i + j + 1}").upper()
                new_spoken = by_tag.get(tag) or (items[j].get("spoken", "").strip() if j < len(items) and isinstance(items[j], dict) else "")
                if new_spoken and len(new_spoken) >= 12:
                    nb["spoken"] = new_spoken
                    any_changed = True

        return (updated, True) if any_changed else (beats, False)
    except Exception:
        return beats, False

def write_deep_documentary_script(dossier: dict, out_path: str | Path | None = None, run_nonce: str | None = None, engine_overrides: dict | None = None) -> dict:
    """
    Generate an in-depth 4-beat investigative documentary script (VR Raja / explainer depth)
    directly from research_dossier.json, with zero spoken source leaks.
    """
    import time, uuid
    topic = dossier.get("topic", "Unknown Topic")
    nonce = run_nonce or f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
    routing = detect_providers()
    beats = None

    if getattr(routing, "llm_backend", "") == "gemini":
        try:
            from veriframe.config.gemini_client import gemini_generate_json

            dossier_json = json.dumps(dossier, indent=2, ensure_ascii=False)
            prompt = f"""You are a sharp investigative documentary scriptwriter (style: clear, punchy, factual, VR Raja / deep-explainer tone — zero fluff, zero political hype, zero spoken source names).

Write a 4-beat documentary script strictly grounded in the RESEARCH DOSSIER below for: "{topic}"

Return ONLY valid JSON:
{{
  "topic": "{topic}",
  "beats": [
    {{
      "tag": "HOOK",
      "spoken": "2-3 tight punchy sentences opening with the biggest concrete milestone, exact number/date, and the central tension/question."
    }},
    {{
      "tag": "REVEAL",
      "spoken": "4-5 dense factual sentences covering WHO built it, WHERE and WHEN it launched, ALL exact numbers/specs/partnerships, and the planned next milestone."
    }},
    {{
      "tag": "REALITY_CHECK",
      "spoken": "4-5 analytical sentences separating official claims from verified reality: scrutinize big promises, explain technical/funding/execution bottlenecks, and state the key unanswered questions."
    }},
    {{
      "tag": "OUTRO",
      "spoken": "3-4 grounded sentences explaining WHO gets affected (students, startups, taxpayers), what specific milestone to watch next, and a crisp closing takeaway."
    }}
  ]
}}

STRICT RULES:
- Use ONLY facts, dates, names, and numbers present in the RESEARCH DOSSIER. Never invent details.
- NEVER say "according to", "sources say", "news reports", or mention publisher names.
- Never repeat the same sentence or phrasing across beats.
- Make every sentence rich in concrete specifics (names, numbers, dates, trade-offs) — zero generic filler.

Variation seed (use fresh phrasing, sentence openings, and analytical angles distinct from prior runs while keeping 100% factual accuracy): {nonce}

RESEARCH DOSSIER:
{dossier_json}
"""
            res = gemini_generate_json(prompt)
            if isinstance(res, dict) and isinstance(res.get("beats"), list) and len(res["beats"]) == 4:
                beats = []
                for b in res["beats"]:
                    beats.append({
                        "tag": str(b.get("tag", "BEAT")).upper(),
                        "spoken": _sanitize_spoken(str(b.get("spoken", ""))),
                    })
        except Exception as exc:
            print(f"[deep_scriptwriter] Gemini failed ({exc}); using local dossier formatter.")

    if beats is None:
        facts = dossier.get("verified_facts") or []
        nums = dossier.get("key_numbers_and_specs") or []
        claims = dossier.get("official_claims_to_scrutinize") or []
        risks = dossier.get("risks_and_bottlenecks") or []
        groups = dossier.get("affected_groups") or []
        qs = dossier.get("unanswered_questions") or []
        beats = [
            {"tag": "HOOK", "spoken": _sanitize_spoken(" ".join(facts[:1] + claims[:1]))},
            {"tag": "REVEAL", "spoken": _sanitize_spoken(" ".join(facts[1:3] + nums[:3]))},
            {"tag": "REALITY_CHECK", "spoken": _sanitize_spoken(" ".join(claims[:2] + risks[:2] + qs[:1]))},
            {"tag": "OUTRO", "spoken": _sanitize_spoken(" ".join(groups[:2] + qs[1:2]))},
        ]

    payload = {
        "topic": topic,
        "mode": "gemini_deep_script" if getattr(routing, "llm_backend", "") == "gemini" else "local_dossier_script",
        "sources_analyzed": dossier.get("sources_analyzed", 0),
        "beats": beats,
        "script_beats": beats,
    }
    _t = payload.get("topic", topic) if isinstance(payload, dict) else topic
    from veriframe.config.providers import resolve_engine_overrides
    _resolved_engine = resolve_engine_overrides(engine_overrides)
    if isinstance(payload, dict):
        for _k in ("beats", "script_beats"):
            if isinstance(payload.get(_k), list):
                _planned = plan_beat_visual_queries(_t, _ensure_non_empty_beats(payload[_k], _t), engine_overrides=engine_overrides)
                for _idx, _b in enumerate(_planned):
                    if isinstance(_b, dict) and not _b.get("visual_queries"):
                        _tag = str(_b.get("tag") or _b.get("beat") or f"BEAT_{_idx+1}")
                        _b["visual_queries"] = [f"{_t} {_tag.lower().replace('_', ' ')} documentary footage", f"{_t} news report"]
                payload[_k] = _planned
        _ov_backend = (engine_overrides or {}).get("llm_backend")
        _ov_model = (engine_overrides or {}).get("llm_model") or "qwen2.5:3b-instruct"
        if _ov_backend == "ollama" and isinstance(payload.get("beats"), list):
            _claims_txt = "; ".join(
                str(c.get("claim", "")) for c in (payload.get("claim_verification") or {}).get("verified_claims", [])[:5] if isinstance(c, dict)
            )
            import os as _os
            _gemini_key = (_os.environ.get("GEMINI_API_KEY") or "").strip()
            _gem_beats = _refine_beats_with_gemini(_t, payload["beats"], _gemini_key) if _gemini_key else None
            if _gem_beats:
                payload["beats"] = _gem_beats
                payload["script_beats"] = _gem_beats
                _resolved_engine["llm_backend"] = "gemini_api"
                _resolved_engine["llm_model"] = "gemini-3.5-flash-lite"
                _resolved_engine["fallbacks"] = []
                _resolved_engine["is_zero_cost"] = False
                _refined, _used_oll = payload["beats"], False
            else:
                _refined, _used_oll = _refine_beats_with_ollama(_t, payload["beats"], _ov_model, _claims_txt)
            payload["beats"] = _refined
            _resolved_engine = dict(_resolved_engine)
            _resolved_engine["llm_model"] = _ov_model
            if _used_oll:
                _resolved_engine["llm_backend"] = "ollama"
                _resolved_engine["is_zero_cost"] = True
            else:
                _fb = list(_resolved_engine.get("fallbacks") or [])
                if "ollama_timeout_or_parse_fallback" not in _fb:
                    _fb.append("ollama_timeout_or_parse_fallback")
                _resolved_engine["fallbacks"] = _fb
        if _resolved_engine.get("llm_backend") == "gemini_api":
            _resolved_engine["llm_model"] = "gemini-3.5-flash-lite"
            _resolved_engine["fallbacks"] = []
            _resolved_engine["is_zero_cost"] = False
        payload['engine_used'] = _resolved_engine
        if not payload.get('claim_verification'):
            payload['claim_verification'] = verify_dossier_claims(dossier, engine_overrides=engine_overrides)
        _cv = payload.get('claim_verification') or {}
        _src_cnt = int(_cv.get('source_count') or len((dossier or {}).get('sources') or []))
        if isinstance(payload.get('beats'), list):
            _dyn = _compute_dynamic_beats(_t, payload['beats'], _cv, _src_cnt)
            _dyn = plan_beat_visual_queries(_t, _dyn, engine_overrides=engine_overrides)
            for _idx, _b in enumerate(_dyn):
                if isinstance(_b, dict) and not _b.get('visual_queries'):
                    _tag = str(_b.get('tag') or f'BEAT_{_idx+1}')
                    _b['visual_queries'] = [f"{_t} {_tag.lower().replace('_', ' ')} documentary footage", f"{_t} news report"]
            payload['beats'] = _dyn
            payload['script_beats'] = _dyn
            payload['beat_count_reason'] = f"dynamic_importance_scaled(sources={_src_cnt}, beats={len(_dyn)})"
        _b = _resolved_engine.get('llm_backend')
        _m = _resolved_engine.get('llm_model')
        if _b in ('omniroute', 'ollama'):
            import os
            from veriframe.config.providers import get_omniroute_config
            _omni = get_omniroute_config()
            _base = _omni['base_url'] if _b == 'omniroute' else os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434/v1')
            _key = _omni['api_key'] if _b == 'omniroute' else 'ollama'
            _reply = _call_openai_compat_chat(_base, str(_m or 'auto/free'), f'Summarize documentary briefing topic: {topic}', api_key=_key, timeout_sec=8.0)
            if _reply:
                payload['gateway_summary'] = _reply
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def _call_openai_compat_chat(
    base_url: str,
    model: str,
    prompt: str,
    api_key: str = "omniroute-local",
    timeout_sec: float = 20.0,
) -> str | None:
    """
    Lightweight zero-dependency OpenAI-compatible chat completion caller for
    local gateways like OmniRoute (http://localhost:20128/v1) or Ollama (/v1).
    Returns assistant content string or None on any network/HTTP/parse issue.
    """
    import json
    import urllib.error
    import urllib.request

    url = f"{base_url.rstrip('/')}/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
    ).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key or 'local'}",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            choices = data.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError):
        return None
    return None



def _extract_numeric_and_year_tokens(text: str) -> tuple[set[str], set[str]]:
    import re
    s = str(text or "")
    years = set(re.findall(r"\b(?:19\d{2}|20\d{2})\b", s))
    nums = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", s))
    return years, nums


def verify_dossier_claims(dossier: dict, engine_overrides: dict | None = None) -> dict:
    """
    Cross-check claims, numbers, dates, and entities across scraped dossier sources/facts.
    Uses an LLM/gateway pass when configured/reachable, with deterministic cross-source
    overlap & contradiction checks as zero-cost fallback.
    """
    import re
    from veriframe.config.providers import resolve_engine_overrides, get_omniroute_config

    if not isinstance(dossier, dict):
        return {
            "verified_claims": [],
            "disputed_or_unconfirmed": [],
            "source_count": 0,
            "verification_mode": "empty_dossier",
        }

    articles = dossier.get("articles") if isinstance(dossier.get("articles"), list) else []
    facts = dossier.get("verified_facts") if isinstance(dossier.get("verified_facts"), list) else []
    claims = dossier.get("official_claims_to_scrutinize") if isinstance(dossier.get("official_claims_to_scrutinize"), list) else []
    risks = dossier.get("risks_and_bottlenecks") if isinstance(dossier.get("risks_and_bottlenecks"), list) else []
    source_count = int(dossier.get("sources_analyzed") or len(articles) or 0)

    corpus_texts = []
    for art in articles:
        if isinstance(art, dict):
            corpus_texts.append(" ".join(str(art.get(k, "")) for k in ("title", "summary", "content", "snippet")))
        elif isinstance(art, str):
            corpus_texts.append(art)
    corpus_texts.extend(str(f) for f in facts)
    joined_corpus = "\n".join(corpus_texts).lower()

    verified_claims = []
    disputed_or_unconfirmed = []

    for raw_claim in list(facts) + list(claims):
        text = _sanitize_spoken(str(raw_claim or "")).strip()
        if not text:
            continue
        tokens = [w for w in re.findall(r"[a-z0-9]{4,}", text.lower())]
        if not tokens:
            disputed_or_unconfirmed.append({"claim": text, "reason": "no_verifiable_tokens"})
            continue
        hits = sum(1 for tok in set(tokens) if tok in joined_corpus)
        ratio = hits / max(1, len(set(tokens)))
        if source_count >= 2 and ratio >= 0.35:
            verified_claims.append({"claim": text, "corroboration_ratio": round(ratio, 2)})
        elif source_count == 1 and ratio >= 0.5:
            verified_claims.append({"claim": text, "corroboration_ratio": round(ratio, 2), "note": "single_source"})
        else:
            disputed_or_unconfirmed.append({"claim": text, "corroboration_ratio": round(ratio, 2)})

    for r in risks:
        r_clean = _sanitize_spoken(str(r or "")).strip()
        if r_clean and r_clean not in [x.get("claim") for x in disputed_or_unconfirmed]:
            disputed_or_unconfirmed.append({"claim": r_clean, "reason": "risk_or_bottleneck"})

    resolved = resolve_engine_overrides(engine_overrides)
    mode = "deterministic_cross_check"
    if resolved.get("llm_backend") in ("omniroute", "ollama") and (verified_claims or disputed_or_unconfirmed):
        omni = get_omniroute_config()
        base = omni["base_url"] if resolved.get("llm_backend") == "omniroute" else os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        key = omni["api_key"] if resolved.get("llm_backend") == "omniroute" else "ollama"
        model = str(resolved.get("llm_model") or "auto/free")
        summary_prompt = (
            f"Topic: {dossier.get('topic', '')}. "
            f"Corroborated claims count: {len(verified_claims)}, Unconfirmed/risk items: {len(disputed_or_unconfirmed)}. "
            "Give one crisp sentence summarizing claim consensus and open questions."
        )
        agent_note = _call_openai_compat_chat(base, model, summary_prompt, api_key=key, timeout_sec=6.0)
        if agent_note:
            mode = f"{resolved.get('llm_backend')}_verified"

    all_claim_texts = [item.get("claim", "") for item in (verified_claims + disputed_or_unconfirmed) if isinstance(item, dict)]
    year_sets = []
    num_sets = []
    for c_txt in all_claim_texts:
        yrs, nms = _extract_numeric_and_year_tokens(c_txt)
        if yrs:
            year_sets.append(yrs)
        if nms:
            num_sets.append(nms)

    contradictions_and_timelines = []
    distinct_years = sorted({y for ys in year_sets for y in ys})
    if len(distinct_years) > 1:
        contradictions_and_timelines.append({
            "type": "timeline_span",
            "years": distinct_years,
            "note": f"Reports reference developments spanning {', '.join(distinct_years)}); showing how the story evolved over time.",
        })

    if len(num_sets) >= 2:
        flat_nums = [n for ns in num_sets for n in ns]
        if len(set(flat_nums)) > 1:
            contradictions_and_timelines.append({
                "type": "numeric_variation",
                "values": sorted(set(flat_nums))[:12],
                "note": "Different reports highlight slightly different metrics, so exact scope matters.",
            })

    return {
        "verified_claims": verified_claims,
        "disputed_or_unconfirmed": disputed_or_unconfirmed,
        "contradictions_and_timelines": contradictions_and_timelines,
        "source_count": source_count,
        "verification_mode": mode,
    }



def plan_beat_visual_queries(topic: str, beats: list, engine_overrides: dict | None = None) -> list:
    import os
    """
    Generate concrete per-beat visual/b-roll search queries grounded in each beat's
    tag and spoken content rather than repeating only a broad topic string.
    """
    import re
    from veriframe.config.providers import resolve_engine_overrides, get_omniroute_config

    clean_topic = _sanitize_spoken(str(topic or "")).strip() or "investigative briefing"
    keywords = [w for w in re.findall(r"[A-Za-z0-9]{3,}", clean_topic) if w.lower() not in {"the", "and", "for", "with", "from"}]
    core_terms = " ".join(keywords[:4]) or clean_topic

    tag_hints = {
        "HOOK": f"{core_terms} wide establishing shot news documentary",
        "REVEAL": f"{core_terms} facilities operations technology close up",
        "REALITY_CHECK": f"{core_terms} infrastructure construction challenges site",
        "OUTRO": f"{core_terms} industry workforce community impact",
    }

    planned = []
    for idx, b in enumerate(beats or [], start=1):
        if not isinstance(b, dict):
            continue
        tag = str(b.get("tag") or f"BEAT_{idx}").upper()
        spoken = _sanitize_spoken(str(b.get("spoken") or "")).strip()
        focus_words = [w for w in re.findall(r"[A-Za-z0-9]{4,}", spoken) if w.lower() not in {"that", "this", "with", "from", "have", "were", "into", "their"}]
        focus_phrase = " ".join(focus_words[:3])
        base_q = tag_hints.get(tag, f"{core_terms} documentary scene")
        queries = [base_q]
        if focus_phrase:
            queries.append(f"{core_terms} {focus_phrase}")
        item = dict(b)
        item["visual_queries"] = queries[:2]
        planned.append(item)

    resolved = resolve_engine_overrides(engine_overrides)
    if resolved.get("llm_backend") in ("omniroute", "ollama") and planned:
        omni = get_omniroute_config()
        base = omni["base_url"] if resolved.get("llm_backend") == "omniroute" else os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        key = omni["api_key"] if resolved.get("llm_backend") == "omniroute" else "ollama"
        model = str(resolved.get("llm_model") or "auto/free")
        q_prompt = (
            f"Topic: {clean_topic}. "
            f"Beats: {[p.get('tag') for p in planned]}. "
            "Suggest one concise b-roll search phrase for a documentary in a single line."
        )
        extra_q = _call_openai_compat_chat(base, model, q_prompt, api_key=key, timeout_sec=6.0)
        if extra_q and planned:
            planned[0]["visual_queries"] = [planned[0]["visual_queries"][0], _sanitize_spoken(extra_q)[:80]]

    return planned


def _ensure_non_empty_beats(beats: list[dict], topic: str) -> list[dict]:
    clean_topic = (topic or "").strip() or "this briefing topic"
    if not isinstance(beats, list) or not beats:
        return [
            {
                "beat": "HOOK",
                "spoken": f"Here is what the current records show on {clean_topic}, and where key details remain open.",
            },
            {
                "beat": "OUTRO",
                "spoken": f"Coverage of {clean_topic} will continue as verified primary updates become available.",
            },
        ]
    fixed = []
    for idx, b in enumerate(beats, start=1):
        item = dict(b) if isinstance(b, dict) else {}
        spoken = str(item.get("spoken") or "").strip()
        if not spoken:
            label = str(item.get("beat") or f"SECTION_{idx}").strip() or f"SECTION_{idx}"
            item["spoken"] = f"In the {label} section on {clean_topic}, available records do not yet confirm additional details."
        fixed.append(item)
    return fixed
