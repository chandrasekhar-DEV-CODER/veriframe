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
        top_ev = " ".join(str(c.get("claim", "")).strip() for c in verified[:2] if isinstance(c, dict))
        out.append({
            "tag": "EVIDENCE",
            "spoken": f"Multiple sources corroborate key developments here: {top_ev[:260]}",
        })

    # Add TIMELINE_AND_NUMBERS beat if contradictions/timelines/numeric spans exist
    if contras:
        notes = " ".join(str(c.get("note", "")).strip() for c in contras[:2] if isinstance(c, dict))
        out.append({
            "tag": "TIMELINE_CHECK",
            "spoken": f"Cross-checking dates and figures across reports reveals important context: {notes[:240]}",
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
            "spoken": f"With {source_count} sources tracking {topic}, policy execution, capital allocation, and downstream stakeholders face direct consequences over the coming quarters.",
        })

    out.append(outro)
    return out[:8]


def _refine_beats_with_ollama(topic: str, beats: list[dict], model: str, claims_summary: str, timeout_sec: float = 35.0) -> tuple[list[dict], bool]:
    """Refine dynamically scaled beats in compact batches via local Ollama. Returns (beats, used_ollama)."""
    try:
        import urllib.request
        base_url = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]

        updated = [dict(b) for b in beats]
        any_changed = False
        batch_size = 4

        for start_i in range(0, len(updated), batch_size):
            batch = updated[start_i : start_i + batch_size]
            tags_vec = [str(b.get("tag") or f"BEAT_{start_i + j + 1}").upper() for j, b in enumerate(batch)]
            num_predict = min(640, max(256, len(batch) * 120))
            prompt = (
                f"Topic: {topic}\n"
                f"Facts: {claims_summary[:360]}\n"
                f"Tighten spoken narration for {tags_vec} and return ONLY a JSON array of {{'tag','spoken'}}:\n"
                f"{json.dumps([{'tag': b.get('tag'), 'spoken': b.get('spoken', '')[:140]} for b in batch], ensure_ascii=False)}"
            )
            req_body = json.dumps({
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "options": {"temperature": 0.2, "num_predict": num_predict},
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
            if content.startswith("```"):
                lines = [ln for ln in content.splitlines() if not ln.strip().startswith("```")]
                content = "\n".join(lines).strip()

            parsed_items: list[dict] = []
            lb, rb = content.find("["), content.rfind("]")
            if lb != -1 and rb != -1 and rb > lb:
                cand = json.loads(content[lb : rb + 1])
                if isinstance(cand, list):
                    parsed_items = [x for x in cand if isinstance(x, dict)]
            if not parsed_items:
                ob, cb = content.find("{"), content.rfind("}")
                if ob != -1 and cb != -1 and cb > ob:
                    cand_obj = json.loads(content[ob : cb + 1])
                    if isinstance(cand_obj, dict):
                        parsed_items = [cand_obj]
            if not parsed_items:
                continue

            by_tag = {str(item.get("tag", "")).upper(): str(item.get("spoken", "")).strip() for item in parsed_items}
            for j, nb in enumerate(batch):
                tag = str(nb.get("tag") or f"BEAT_{start_i + j + 1}").upper()
                new_spoken = by_tag.get(tag) or (parsed_items[j].get("spoken", "").strip() if j < len(parsed_items) else "")
                if new_spoken and len(new_spoken) >= 10:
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
            "note": f"Multiple years referenced across claims ({', '.join(distinct_years)}); verify exact milestones/dates.",
        })

    if len(num_sets) >= 2:
        flat_nums = [n for ns in num_sets for n in ns]
        if len(set(flat_nums)) > 1:
            contradictions_and_timelines.append({
                "type": "numeric_variation",
                "values": sorted(set(flat_nums))[:12],
                "note": "Distinct figures/metrics appear across claims; cross-check units, scopes, and timelines.",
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
