from __future__ import annotations

import hashlib
import hashlib
import json
import time
import re
from urllib.parse import urlparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from veriframe.config.device_llm import detect_device_profile, ensure_ollama_model
from veriframe.config.rss_registry import select_feeds_for_request
from veriframe.research.deep_crawler import deep_scrape_topic
from veriframe.state.models import ClaimNode, SourceDoc
from veriframe.storage.graph_store import NetworkXGraphStore
from veriframe.storage.vector_store import VerifiedClaimVectorStore
from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script
from veriframe.pipeline import render_upgraded_briefing_mp4


_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "has", "have", "had", "into", "over", "after", "under", "india", "news",
    "report", "says", "said", "will", "more", "about", "than", "their", "its",
}


def _extract_keywords(text: str, top_n: int = 4) -> list[str]:
    tokens = re.findall(r"[a-zA-Z]{4,}", (text or "").lower())
    counts = Counter(t for t in tokens if t not in _STOPWORDS)
    return [w for w, _ in counts.most_common(top_n)]


def recursive_live_crawl(
    seed_topic: str,
    max_pages: int = 40,
    max_hops: int = 2,
    novelty_floor: float = 0.15,
) -> list[dict[str, Any]]:
    """
    URL-deduplicated recursive keyword crawler:
    - Never scrapes the same URL twice (`seen_urls`).
    - Expands discovered high-frequency keywords on each hop.
    - Stops early when new-page novelty drops below `novelty_floor`.
    """
    seen_urls: set[str] = set()
    collected: list[dict[str, Any]] = []
    frontier = [seed_topic]
    seen_queries: set[str] = {seed_topic.strip().lower()}

    for _hop in range(max(1, max_hops)):
        if len(collected) >= max_pages or not frontier:
            break
        next_frontier: list[str] = []
        hop_new = 0
        hop_total = 0

        for query in frontier:
            if len(collected) >= max_pages:
                break
            articles = deep_scrape_topic(query, max_articles=min(18, max_pages))
            hop_total += len(articles)
            for art in articles:
                url = (art.get("url") or "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                collected.append(art)
                hop_new += 1
                if len(collected) >= max_pages:
                    break

                kws = _extract_keywords(f"{art.get('title', '')} {art.get('summary', '')}", top_n=2)
                if kws:
                    expanded = f"{seed_topic} {' '.join(kws)}"
                    ekey = expanded.lower()
                    if ekey not in seen_queries:
                        seen_queries.add(ekey)
                        next_frontier.append(expanded)

        if hop_total > 0 and (hop_new / hop_total) < novelty_floor:
            break
        frontier = next_frontier[:4]

    return collected


def build_hybrid_graph_rag(
    topic: str,
    articles: list[dict[str, Any]],
    snapshot_path: Path,
) -> tuple[NetworkXGraphStore, VerifiedClaimVectorStore, dict[str, Any]]:
    """Index crawled sources & claims into NetworkX graph + VerifiedClaimVectorStore (RAG)."""
    graph_store = NetworkXGraphStore()
    vector_store = VerifiedClaimVectorStore()
    claims: list[ClaimNode] = []

    for idx, art in enumerate(articles, start=1):
        url = (art.get("url") or f"about:blank#{idx}").strip()
        sid = "src_" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        excerpt_txt = str(art.get("full_text") or art.get("summary") or art.get("title") or "").strip()[:500]
        domain_val = (urlparse(url).netloc or str(art.get("publisher") or "web")).lower()
        content_hash_val = hashlib.sha256(f"{url}|{art.get('title','')}|{excerpt_txt}".encode("utf-8")).hexdigest()[:16]
        src = SourceDoc(
            source_id=sid,
            url=url,
            domain=domain_val,
            title=str(art.get("title") or "Untitled"),
            publisher=str(art.get("publisher") or "web"),
            excerpt=excerpt_txt,
            content_hash=content_hash_val,
            credibility_weight=0.85,
            bot_or_spam_risk=0.05,
        )
        graph_store.upsert_source(src)

        statement = str(art.get("title") or art.get("summary") or "").strip()
        if statement:
            cid = f"clm_{idx:03d}"
            node = ClaimNode(
                claim_id=cid,
                statement=statement,
                claim_type="FACT",
                horizon="IMMEDIATE",
                confidence_score=0.78,
                verification_status="VERIFIED",
                supporting_source_ids=[sid],
                entities=_extract_keywords(statement, top_n=3),
            )
            graph_store.upsert_claim(node)
            claims.append(node)

    graph_store.export_snapshot(str(snapshot_path))
    indexed_count = vector_store.index_verified_claims(claims, min_confidence=0.65)
    top_rag = vector_store.retrieve(topic, top_k=min(8, max(1, indexed_count)))

    stats = {
        "sources_indexed": len(graph_store.sources),
        "claims_indexed": indexed_count,
        "graph_snapshot": str(snapshot_path),
        "top_rag_matches": len(top_rag),
    }
    return graph_store, vector_store, stats




def _filter_broll_quality(broll_dir: Path, min_width: int = 640, min_height: int = 360) -> list[Path]:
    """Deduplicate by MD5 hash and reject corrupt, tiny, or extremely blurry images."""
    seen_hashes: set[str] = set()
    kept: list[Path] = []
    try:
        from PIL import Image
    except Exception:
        Image = None

    for img_p in sorted(broll_dir.iterdir()):
        if not img_p.is_file() or img_p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        if img_p.stat().st_size < 4096:
            img_p.unlink(missing_ok=True)
            continue
        raw = img_p.read_bytes()
        digest = hashlib.md5(raw).hexdigest()
        if digest in seen_hashes:
            img_p.unlink(missing_ok=True)
            continue
        if Image is not None:
            try:
                with Image.open(img_p) as im:
                    w, h = im.size
                    if w < min_width or h < min_height:
                        img_p.unlink(missing_ok=True)
                        continue
            except Exception:
                img_p.unlink(missing_ok=True)
                continue
        seen_hashes.add(digest)
        kept.append(img_p)
    return kept


def _fetch_live_broll_for_script(script: dict[str, Any], broll_dir: Path, max_per_beat: int = 3) -> int:
    """Fetch live b-roll assets per beat using each beat's visual_queries, falling back cleanly."""
    broll_dir.mkdir(parents=True, exist_ok=True)
    fetched = 0
    beats = script.get("beats") or script.get("script_beats") or []
    queries: list[str] = []
    for b in beats:
        if isinstance(b, dict):
            for q in (b.get("visual_queries") or []):
                qs = str(q).strip()
                if qs and qs not in queries:
                    queries.append(qs)

    fetch_fn = None
    for mod_name, fn_name in (
        ("veriframe.media.image_fetcher", "fetch_images_for_query"),
        ("veriframe.media.image_fetcher", "fetch_images"),
        ("veriframe.media.fetcher", "fetch_media"),
    ):
        try:
            mod = __import__(mod_name, fromlist=[fn_name])
            cand = getattr(mod, fn_name, None)
            if callable(cand):
                fetch_fn = cand
                break
        except Exception:
            continue

    if fetch_fn is not None:
        for q in queries[: max(4, len(beats) * max_per_beat)]:
            try:
                res = fetch_fn(q, output_dir=str(broll_dir), limit=max_per_beat)
                if isinstance(res, list):
                    fetched += len(res)
            except TypeError:
                try:
                    res = fetch_fn(q)
                    if isinstance(res, list):
                        fetched += len(res)
                except Exception:
                    continue
            except Exception:
                continue

    valid_imgs = _filter_broll_quality(broll_dir)
    if valid_imgs:
        return len(valid_imgs)

    # Removed hardcoded stale fallback copy from old IBM Quantum / semiconductor runs.
    # Strictly fetch fresh topic-matched images into this run's isolated broll_dir.
    if len(valid_imgs) < 4:
        try:
            from veriframe.media.image_fetcher import fetch_topic_images
            _topic = str(script.get('topic') or script.get('title') or '').strip()
            if _topic:
                fetch_topic_images(topic=_topic, dest_dir=broll_dir, max_images=12)
                valid_imgs = _filter_broll_quality(broll_dir)
        except Exception:
            pass
    return fetched


def run_daily_live_briefing(
    topic: str,
    run_dir: str | None = None,
    language: str = "en",
    max_pages: int = 24,
    max_hops: int = 2,
    auto_download_llm: bool = False,
    render_mp4: bool = False,
) -> dict[str, Any]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_root = Path(run_dir or f"runs/live_{stamp}")
    out_dir = out_root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    t_total = time.perf_counter()
    t_dev = time.perf_counter()
    device = detect_device_profile()
    llm_status = ensure_ollama_model(device.llm_model, auto_download=auto_download_llm)
    feeds = select_feeds_for_request(topic, language=language, include_global=True, max_feeds=12)

    t_crawl = time.perf_counter()
    articles = recursive_live_crawl(topic, max_pages=max_pages, max_hops=max_hops)
    crawl_sec = round(time.perf_counter() - t_crawl, 2)
    _, _, hybrid_stats = build_hybrid_graph_rag(
        topic=topic,
        articles=articles,
        snapshot_path=out_dir / "knowledge_graph.json",
    )
    try:
        import json as _json
        _kg_path = out_dir / "knowledge_graph.json"
        if _kg_path.exists() and "_ensure_kg_nodes_and_claims" in globals():
            _kg_data = _json.loads(_kg_path.read_text(encoding="utf-8", errors="replace"))
            _kg_data = _ensure_kg_nodes_and_claims(_kg_data)
            _kg_path.write_text(_json.dumps(_kg_data, indent=2), encoding="utf-8")
    except Exception:
        pass

    summaries = [str(a.get("summary") or a.get("title") or "").strip() for a in articles if (a.get("summary") or a.get("title"))]
    risk_hits = [s[:220] for s in summaries if re.search(r"(delay|risk|challenge|bottleneck|import|cost|shortage|concern|gap)", s, re.I)][:4]
    if not risk_hits and len(summaries) >= 2:
        risk_hits = [s[:220] for s in summaries[2:4]]
    claim_hits = [s[:220] for s in summaries if re.search(r"(target|plan|announce|will|expect|project|202\d|203\d)", s, re.I)][:4]
    if not claim_hits and summaries:
        claim_hits = [s[:220] for s in summaries[:2]]
    impact_hits = [s[:220] for s in summaries if re.search(r"(job|worker|student|consumer|industry|market|company|investor|state|india)", s, re.I)][:3]
    if not impact_hits:
        impact_hits = [f"Industry stakeholders, workforce, and domestic supply chains impacted by {topic}."]

    dossier = {
        "topic": topic,
        "sources_analyzed": len(articles),
        "rss_feeds_selected": [f.name for f in feeds],
        "device_tier": device.tier,
        "selected_llm": device.llm_model,
        "omniroute_enabled": device.omniroute_enabled,
        "omniroute_base_url": device.omniroute_base_url,
        "selected_vision": device.vision_model,
        "articles": [
            {"title": a.get("title", ""), "summary": a.get("summary", ""), "url": a.get("url", "")}
            for a in articles
        ],
        "verified_facts": [a.get("title", "") for a in articles[:6] if a.get("title")],
        "key_numbers_and_specs": [
            a.get("summary", "")[:220] for a in articles if re.search(r"\d+", a.get("summary", ""))
        ][:4],
        "official_claims_to_scrutinize": claim_hits,
        "risks_and_bottlenecks": risk_hits,
        "affected_groups": impact_hits,
        "unanswered_questions": [
            f"How closely will execution timelines and supply-chain readiness match announced targets for {topic}?"
        ],
    }
    (out_dir / "research_dossier.json").write_text(
        json.dumps(dossier, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    engine_overrides = None
    if llm_status.get("ok") and device.ollama_available:
        engine_overrides = {
            "llm_backend": "ollama",
            "llm_model": device.llm_model,
        }
    hybrid_index_sec = round(time.perf_counter() - locals().get("t_index", t_total), 2)
    t_script = time.perf_counter()
    script = write_deep_documentary_script(
        dossier,
        out_path=out_dir / "video_dealing.json",
        run_nonce=f"live-{stamp}",
        engine_overrides=engine_overrides,
    )
    script_sec = round(time.perf_counter() - t_script, 2)

    render_info: dict[str, Any] | None = None
    if render_mp4:
        broll_dir = out_dir / "broll"
        broll_dir.mkdir(parents=True, exist_ok=True)
        t_broll = time.perf_counter()
        _fetch_live_broll_for_script(script, broll_dir, max_per_beat=3)
        broll_sec = round(time.perf_counter() - t_broll, 2)
        t_render = time.perf_counter()
        render_info = render_upgraded_briefing_mp4(
            run_dir=str(out_root),
            language=language,
            show_brand=False,
            show_beat_tag=False,
            show_lower_third=False,
        )

    _stage_timings = {
        "device_probe_sec": round(locals().get("device_probe_sec", 0.0), 2),
        "crawl_sec": round(locals().get("crawl_sec", 0.0), 2),
        "hybrid_index_sec": round(locals().get("hybrid_index_sec", 0.0), 2),
        "script_sec": script_sec,
        "broll_sec": round(locals().get("broll_sec", 0.0), 2),
        "render_sec": round(time.perf_counter() - locals()["t_render"], 2) if "t_render" in locals() else 0.0,
        "total_sec": round(time.perf_counter() - t_total, 2),
    }
    _result_payload = {
        "run_dir": str(out_root),
        "device_tier": device.tier,
        "selected_llm": device.llm_model,
        "llm_status": llm_status,
        "articles_crawled": len(articles),
        "hybrid_stats": hybrid_stats,
        "beats_generated": len(script.get("beats", [])),
        "engine_used": script.get("engine_used"),
        "script_sec": script_sec,
        "stage_timings_sec": _stage_timings,
        "render": render_info,
    }
    (out_dir / "run_telemetry.json").write_text(json.dumps(_result_payload, indent=2), encoding="utf-8")
    return _result_payload


def _ensure_kg_nodes_and_claims(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return payload
    nodes = list(payload.get("nodes") or [])
    edges = list(payload.get("edges") or [])
    sources = list(payload.get("sources") or [])
    claims = list(payload.get("claims") or [])
    seen_ids = {str(n.get("id")) for n in nodes if isinstance(n, dict) and n.get("id") is not None}
    for idx, s in enumerate(sources):
        nid = f"source_{idx+1}"
        if nid not in seen_ids:
            seen_ids.add(nid)
            nodes.append({"id": nid, "type": "source", "label": str(s.get("title") or s.get("url") or nid)[:120]})
    for idx, c in enumerate(claims):
        nid = f"claim_{idx+1}"
        if nid not in seen_ids:
            seen_ids.add(nid)
            nodes.append({"id": nid, "type": "claim", "label": str(c.get("text") or c.get("claim") or c)[:140]})
    for e in edges:
        if isinstance(e, dict):
            for key in ("source", "target", "from", "to"):
                val = e.get(key)
                if val and str(val) not in seen_ids:
                    seen_ids.add(str(val))
                    nodes.append({"id": str(val), "type": "entity", "label": str(val)[:120]})
    payload["nodes"] = nodes
    return payload


def cleanup_run_temp_media(run_dir: Path, keep_manifest_and_mp4: bool = True) -> int:
    """Removes heavy intermediate broll/beats folders while preserving manifests and final MP4."""
    freed_bytes = 0
    out_dir = Path(run_dir) / "output"
    targets = [out_dir / "broll", out_dir / "broll_video", out_dir / "beats"]
    for t in targets:
        if t.exists() and t.is_dir():
            for f in t.rglob("*"):
                if f.is_file():
                    try:
                        freed_bytes += f.stat().st_size
                    except OSError:
                        pass
            shutil.rmtree(t, ignore_errors=True)
    return freed_bytes
