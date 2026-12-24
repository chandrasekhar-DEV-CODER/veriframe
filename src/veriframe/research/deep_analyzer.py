import json
import re
from pathlib import Path

from veriframe.config.providers import detect_providers


def _extract_local_dossier(topic: str, articles: list[dict]) -> dict:
    """Zero-cost local fallback dossier builder when no LLM key is available."""
    facts, numbers, claims = [], [], []
    seen = set()
    num_re = re.compile(
        r"\b(?:\$|₹|Rs\.?\s*)?\d[\d,\.]*\s*(?:crore|lakh|billion|million|trillion|qubit|qubits|MW|GW|acre|acres|km|%|percent|years?|months?|jobs?)?\b",
        re.I,
    )
    for art in articles[:25]:
        body = (art.get("full_text") or art.get("summary") or "").strip()
        title = (art.get("title") or "").strip()
        if not body and not title:
            continue
        for sent in re.split(r"(?<=[.!?])\s+", f"{title}. {body}"):
            s = sent.strip()
            if len(s) < 35 or len(s) > 260:
                continue
            key = re.sub(r"\W+", "", s.lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            if any(w in s.lower() for w in ("announced", "hails", "plans", "aims", "proposed", "target", "promise", "says", "claimed")):
                claims.append(s)
            elif num_re.search(s):
                numbers.append(s)
            else:
                facts.append(s)
    return {
        "topic": topic,
        "mode": "local_heuristic",
        "sources_analyzed": len(articles),
        "verified_facts": facts[:15],
        "key_numbers_and_specs": numbers[:15],
        "official_claims_to_scrutinize": claims[:12],
        "timeline_and_context": [],
        "risks_and_bottlenecks": [],
        "affected_groups": [],
        "unanswered_questions": [],
    }


def build_research_dossier(topic: str, articles: list[dict], out_path: str | Path | None = None) -> dict:
    """
    Analyze scraped full-text articles into a structured investigative dossier:
    verified facts, exact numbers/specs, claims vs. reality, risks, and affected groups.
    """
    routing = detect_providers()
    dossier = None

    if getattr(routing, "llm_backend", "") == "gemini" and articles:
        try:
            from veriframe.config.gemini_client import gemini_generate_json

            corpus_chunks = []
            for idx, art in enumerate(articles[:18], start=1):
                title = (art.get("title") or "").strip()
                pub = (art.get("source") or art.get("publisher") or "unknown").strip()
                text = (art.get("full_text") or art.get("summary") or "").strip()[:1400]
                if text:
                    corpus_chunks.append(f"[{idx}] {pub} | {title}\n{text}")
            corpus = "\n\n---\n\n".join(corpus_chunks)

            prompt = f"""You are an investigative research analyst. Analyze the multi-source articles below on:
"{topic}"

Return ONLY valid JSON with these exact keys:
{{
  "executive_summary": "3-4 dense factual sentences summarizing what actually happened and why it matters",
  "verified_facts": ["concrete fact with exact names/dates/places corroborated by the text"],
  "key_numbers_and_specs": ["exact figure/unit/budget/qubit count/timeline/capacity found in the text"],
  "official_claims_to_scrutinize": ["announcement, political claim, or PR promise that requires independent verification"],
  "timeline_and_context": ["historical milestone, prior MOU/policy, or national/global benchmark"],
  "risks_and_bottlenecks": ["technical, financial, supply-chain, talent, or execution obstacle"],
  "affected_groups": ["specific group (e.g. engineering students, local residents, startups, taxpayers) and HOW they are impacted"],
  "unanswered_questions": ["specific question the articles do NOT yet answer"]
}}

Rules:
- NEVER invent numbers, dates, or names not present in the articles.
- Be concrete and specific. Reject vague filler sentences.
- Separate confirmed delivery from announcements/MOUs.

ARTICLES:
{corpus}
"""
            res = gemini_generate_json(prompt)
            if isinstance(res, dict) and res.get("verified_facts"):
                dossier = {
                    "topic": topic,
                    "mode": "gemini_deep_analysis",
                    "sources_analyzed": len(articles),
                    **res,
                }
        except Exception as exc:
            print(f"[deep_analyzer] Gemini failed ({exc}); using local heuristic dossier.")

    if dossier is None:
        dossier = _extract_local_dossier(topic, articles)

    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dossier, indent=2, ensure_ascii=False), encoding="utf-8")
    return dossier
