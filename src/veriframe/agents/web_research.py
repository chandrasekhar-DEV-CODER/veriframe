import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from veriframe.config.providers import _load_dotenv_if_present, is_real_api_key

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def _build_query_fanout(topic: str) -> list[str]:
    """Expand one topic into 5 investigative angles for broader multi-source coverage."""
    t = topic.strip()
    return [
        t,
        f"{t} latest news",
        f"{t} budget funding investment",
        f"{t} timeline launch milestones",
        f"{t} criticism challenges reality check",
    ]


def _fetch_google_news_rss(query: str, max_items: int = 12, timeout_sec: int = 12) -> list[dict]:
    q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    req = urllib.request.Request(url, headers=HEADERS)
    items: list[dict] = []
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read()
        root = ET.fromstring(raw)
        for node in root.findall(".//item")[:max_items]:
            title = _strip_tags(node.findtext("title") or "")
            link = (node.findtext("link") or "").strip()
            pub_date = (node.findtext("pubDate") or "").strip()
            source = _strip_tags(node.findtext("source") or "Google News")
            desc = _strip_tags(node.findtext("description") or "")
            if title and link:
                items.append({
                    "title": title,
                    "url": link,
                    "source": source,
                    "published": pub_date,
                    "summary": desc,
                    "angle": query,
                    "status": "OK",
                })
    except Exception:
        pass
    return items


def _fetch_bing_news_rss(query: str, max_items: int = 10, timeout_sec: int = 12) -> list[dict]:
    q = urllib.parse.quote(query)
    url = f"https://www.bing.com/news/search?q={q}&format=rss"
    req = urllib.request.Request(url, headers=HEADERS)
    items: list[dict] = []
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read()
        root = ET.fromstring(raw)
        for node in root.findall(".//item")[:max_items]:
            title = _strip_tags(node.findtext("title") or "")
            link = (node.findtext("link") or "").strip()
            pub_date = (node.findtext("pubDate") or "").strip()
            source = _strip_tags(node.findtext("{http://www.bing.com/schema/news}Source") or "Bing News")
            desc = _strip_tags(node.findtext("description") or "")
            if title and link:
                items.append({
                    "title": title,
                    "url": link,
                    "source": source,
                    "published": pub_date,
                    "summary": desc,
                    "angle": query,
                    "status": "OK",
                })
    except Exception:
        pass
    return items


def _fetch_tavily(topic: str, max_items: int = 10, timeout_sec: int = 15) -> list[dict]:
    _load_dotenv_if_present()
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not is_real_api_key(key):
        return []
    payload = {
        "api_key": key,
        "query": topic,
        "topic": "news",
        "max_results": max_items,
        "include_answer": False,
    }
    req = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [
            {
                "title": str(r.get("title") or "").strip(),
                "url": str(r.get("url") or "").strip(),
                "source": "Tavily",
                "published": str(r.get("published_date") or ""),
                "summary": str(r.get("content") or "")[:600],
                "angle": topic,
                "status": "OK",
            }
            for r in data.get("results", [])
        ]
    except Exception:
        return []


def _extract_excerpt_jina(url: str, max_chars: int = 900, timeout_sec: int = 12) -> str:
    if not url or "news.google.com/rss/articles/" in url:
        return ""
    jina_url = f"https://r.jina.ai/{url}"
    req = urllib.request.Request(jina_url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
        return re.sub(r"\s+", " ", text).strip()[:max_chars]
    except Exception:
        return ""


def live_web_research(topic: str, max_results: int = 32) -> list[dict]:
    """
    Broad multi-source investigative retrieval:
    1. Tavily (if real key supplied in .env)
    2. 5-angle fan-out across Google News RSS + Bing News RSS in parallel
    3. Deduplicate by normalized title
    4. Parallel Jina Reader excerpt extraction for direct non-redirect URLs
    """
    queries = _build_query_fanout(topic)
    collected: list[dict] = _fetch_tavily(topic, max_items=10)

    def _run_angle(q: str) -> list[dict]:
        return _fetch_google_news_rss(q, max_items=12) + _fetch_bing_news_rss(q, max_items=10)

    with ThreadPoolExecutor(max_workers=6) as pool:
        for batch in pool.map(_run_angle, queries):
            collected.extend(batch)

    deduped: list[dict] = []
    seen_titles: set[str] = set()
    for item in collected:
        norm = re.sub(r"[^a-z0-9]+", " ", item.get("title", "").lower()).strip()
        if not norm or norm in seen_titles:
            continue
        seen_titles.add(norm)
        deduped.append(item)
        if len(deduped) >= max_results:
            break

    # Enrich up to 8 direct URLs with Jina excerpts
    direct_indices = [
        i for i, it in enumerate(deduped)
        if len(it.get("summary", "")) < 120 and "news.google.com/rss/articles/" not in it.get("url", "")
    ][:8]

    def _enrich(idx: int) -> tuple[int, str]:
        return idx, _extract_excerpt_jina(deduped[idx].get("url", ""))

    if direct_indices:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for idx, excerpt in pool.map(_enrich, direct_indices):
                if excerpt:
                    deduped[idx]["summary"] = excerpt

    return deduped
