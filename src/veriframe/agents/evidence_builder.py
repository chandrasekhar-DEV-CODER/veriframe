from __future__ import annotations

import json
import re
import urllib.request
from collections import defaultdict

from veriframe.agents.deep_crawler import is_clean_fact_line
from veriframe.config.router import BackendPlan
from veriframe.state.evidence_graph import (
    SourceEvidenceTree,
    UnifiedEvidenceGraph,
    VerifiedClaimNode,
)


def _call_ollama_json(model_name: str, prompt: str, timeout: int = 25) -> dict | None:
    model = model_name.split(":", 1)[1] if ":" in model_name else model_name
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            raw_out = (body.get("response") or "").strip()
            if not raw_out:
                return None
            return json.loads(raw_out)
    except Exception:
        return None


def _heuristic_populate_tree(tree: SourceEvidenceTree) -> SourceEvidenceTree:
    clean_lines = [ln.strip() for ln in tree.full_text.splitlines() if is_clean_fact_line(ln)]
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", " ".join(clean_lines))
        if is_clean_fact_line(s)
    ]

    tokens = re.findall(
        r"\b[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b|\b[A-Z][a-zA-Z0-9]{2,}\b",
        " ".join(clean_lines),
    )
    seen_kw: set[str] = set()
    for t in tokens:
        low = t.lower()
        if low not in seen_kw and len(low) > 2:
            seen_kw.add(low)
            tree.keywords.append(t)
        if len(tree.keywords) >= 12:
            break

    for s in sentences:
        sl = s.lower()
        if any(k in sl for k in ("unveil", "launch", "announc", "trigger", "spark", "arose", "today", "new")):
            if len(tree.why_it_arose) < 3:
                tree.why_it_arose.append(s)
        if any(k in sl for k in ("because", "due to", "driven by", "root", "aims to", "seek", "push")):
            if len(tree.reasons_and_root_causes) < 3:
                tree.reasons_and_root_causes.append(s)
        if any(
            k in sl
            for k in (
                "2020", "2021", "2022", "2023", "2024", "2025", "2026",
                "history", "earlier", "previously", "started",
            )
        ):
            if len(tree.historical_timeline) < 3:
                tree.historical_timeline.append(s)
        if re.search(
            r"(?:₹|\$|rs\.?|inr|usd|crore|lakh|billion|million|\d+\s*-?\s*qubit|\d+%)", sl
        ):
            if len(tree.budgets_and_figures) < 4:
                tree.budgets_and_figures.append(s)
        if any(k in sl for k in (" said", " officials", " government", " minister", " researcher", '"', "“")):
            if len(tree.actors_and_quotes) < 3:
                tree.actors_and_quotes.append(s)

    return tree


def enrich_source_tree(tree: SourceEvidenceTree, plan: BackendPlan) -> SourceEvidenceTree:
    if tree.status != "OK" or not tree.full_text.strip():
        return tree

    if plan.llm_backend.startswith("ollama:"):
        clean_lines = [ln for ln in tree.full_text.splitlines() if is_clean_fact_line(ln)]
        excerpt = "\n".join(clean_lines)[:2800]
        prompt = (
            "Extract structured JSON from this article excerpt. Ignore footers/cookies/ads. "
            "Keys must be lists of strings:\n"
            '{"keywords":[],"entities":[],"why_it_arose":[],"reasons_and_root_causes":[],'
            '"historical_timeline":[],"budgets_and_figures":[],"actors_and_quotes":[]}\n'
            f"TEXT:\n{excerpt}"
        )
        parsed = _call_ollama_json(plan.llm_backend, prompt)
        if isinstance(parsed, dict):
            for key in (
                "keywords",
                "entities",
                "why_it_arose",
                "reasons_and_root_causes",
                "historical_timeline",
                "budgets_and_figures",
                "actors_and_quotes",
            ):
                vals = parsed.get(key)
                if isinstance(vals, list):
                    setattr(
                        tree,
                        key,
                        [str(v).strip() for v in vals if is_clean_fact_line(str(v))][:6],
                    )

    if isinstance(parsed, dict) and isinstance(parsed.get("long_summary"), str):
        s_val = parsed["long_summary"].strip()
        if is_clean_fact_line(s_val):
            tree.long_summary = s_val[:1200]

    if not tree.keywords and not tree.reasons_and_root_causes:
        _heuristic_populate_tree(tree)

    if not tree.long_summary:
        parts = (
            tree.why_it_arose[:2]
            + tree.reasons_and_root_causes[:2]
            + tree.historical_timeline[:1]
            + tree.budgets_and_figures[:1]
            + tree.actors_and_quotes[:1]
        )
        dedup = []
        for p in parts:
            if p not in dedup and is_clean_fact_line(p):
                dedup.append(p)
        tree.long_summary = " ".join(dedup)[:1200]

    return tree


def build_unified_evidence_graph(
    topic: str,
    source_trees: list[SourceEvidenceTree],
    plan: BackendPlan,
    motto: str | None = None,
) -> UnifiedEvidenceGraph:
    resolved_motto = (
        motto.strip()
        if motto and motto.strip()
        else f"Investigate '{topic}' end-to-end: what arose, why, root causes, timeline, budgets, and cross-source truth."
    )

    enriched = [enrich_source_tree(t, plan) for t in source_trees]

    kw_pool: list[str] = []
    junk_kw = {"chief", "minister", "official", "published", "updated", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    for t in enriched:
        for kw in t.keywords:
            if kw.lower() not in {x.lower() for x in kw_pool} and kw.lower() not in junk_kw:
                kw_pool.append(kw)
    top_kw = " ".join(kw_pool[:4]) if kw_pool else topic
    expanded_queries = [
        f"{topic} root cause background timeline",
        f"{topic} budget funding investment",
        f"{top_kw} official statement debate",
    ]

    stmt_sources: dict[str, set[str]] = defaultdict(set)
    stmt_meta: dict[str, tuple[str, str]] = {}

    for t in enriched:
        if t.status != "OK":
            continue
        buckets = [
            ("TRIGGER", t.why_it_arose),
            ("CAUSE", t.reasons_and_root_causes),
            ("TIMELINE", t.historical_timeline),
            ("BUDGET", t.budgets_and_figures),
            ("QUOTE", t.actors_and_quotes),
        ]
        for cat, items in buckets:
            for item in items:
                if not is_clean_fact_line(item):
                    continue
                norm_key = re.sub(r"\W+", " ", item.lower()).strip()[:80]
                if len(norm_key) < 12:
                    continue
                stmt_sources[norm_key].add(t.domain or t.source_id)
                if norm_key not in stmt_meta:
                    stmt_meta[norm_key] = (cat, item)

    verified_claims: list[VerifiedClaimNode] = []
    for idx, (norm_key, domains) in enumerate(stmt_sources.items(), start=1):
        cat, statement = stmt_meta[norm_key]
        dom_count = len(domains)
        if dom_count >= 2:
            status = "VERIFIED"
            conf = min(0.95, round(0.65 + 0.12 * dom_count, 2))
        else:
            status = "UNCORROBORATED"
            conf = 0.52

        verified_claims.append(
            VerifiedClaimNode(
                claim_id=f"claim_{idx:03d}",
                statement=statement,
                category=cat,
                verification_status=status,
                confidence=conf,
                supporting_source_ids=sorted(domains),
            )
        )

    verified_claims = _mark_contested_claims(verified_claims)
    verified_claims.sort(key=lambda c: c.confidence, reverse=True)

    return UnifiedEvidenceGraph(
        topic=topic,
        motto=resolved_motto,
        source_trees=enriched,
        verified_claims=verified_claims[:20],
        expanded_search_queries=expanded_queries,
    )


def _extract_numeric_tokens(text: str) -> set[str]:
    low = text.lower()
    nums = set(re.findall(r"(?:₹|\$|rs\.?\s*)?\d+(?:\.\d+)?\s*(?:crore|lakh|billion|million|qubit|%|usd|inr)?", low))
    return {n.strip() for n in nums if any(ch.isdigit() for ch in n) and len(n.strip()) >= 1}


def _mark_contested_claims(claims: list[VerifiedClaimNode]) -> list[VerifiedClaimNode]:
    """Flag claims across different domains that share keywords/category but disagree on numbers."""
    for i in range(len(claims)):
        a = claims[i]
        a_nums = _extract_numeric_tokens(a.statement)
        if not a_nums:
            continue
        a_words = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", a.statement)}
        for j in range(i + 1, len(claims)):
            b = claims[j]
            if a.category != b.category:
                continue
            if set(a.supporting_source_ids) & set(b.supporting_source_ids):
                continue
            b_nums = _extract_numeric_tokens(b.statement)
            if not b_nums or a_nums == b_nums:
                continue
            b_words = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", b.statement)}
            if len(a_words & b_words) >= 3:
                a.verification_status = "CONTESTED"
                b.verification_status = "CONTESTED"
                a.confidence = min(a.confidence, 0.58)
                b.confidence = min(b.confidence, 0.58)
    return claims


def build_two_pass_evidence_graph(
    topic: str,
    temp_evidence_dir,
    plan: BackendPlan,
    max_sources_pass1: int = 12,
    max_sources_pass2: int = 8,
    max_child_links_per_source: int = 2,
    motto: str | None = None,
) -> UnifiedEvidenceGraph:
    from veriframe.agents.deep_crawler import crawl_sources_to_temp_evidence

    pass1_trees = crawl_sources_to_temp_evidence(
        topic,
        temp_evidence_dir,
        max_sources=max_sources_pass1,
        max_child_links_per_source=max_child_links_per_source,
    )
    pass1_graph = build_unified_evidence_graph(topic, pass1_trees, plan, motto=motto)

    seen_urls = {t.final_url for t in pass1_trees if t.final_url}
    pass2_trees = crawl_sources_to_temp_evidence(
        topic,
        temp_evidence_dir / "pass2",
        max_sources=max_sources_pass2,
        max_child_links_per_source=1,
        extra_queries=pass1_graph.expanded_search_queries[:3],
    )
    merged = list(pass1_trees)
    for t in pass2_trees:
        if t.final_url and t.final_url not in seen_urls:
            seen_urls.add(t.final_url)
            merged.append(t)

    return build_unified_evidence_graph(topic, merged, plan, motto=motto)
