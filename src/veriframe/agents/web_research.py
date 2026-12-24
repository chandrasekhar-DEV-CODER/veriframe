import html
import json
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


def _fetch_google_news_rss(topic: str, max_items: int = 8, timeout_sec: int = 12) -> list[dict]:
    """Free live news search via Google News RSS (zero API key required)."""
    q = urllib.parse.quote(topic)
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
                    "status": "OK",
                })
    except Exception:
        pass
    return items


def _fetch_tavily(topic: str, max_items: int = 6, timeout_sec: int = 15) -> list[dict]:
    """Optional BYOK upgrade when TAVILY_API_KEY is real."""
    import os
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
        out = []
        for r in data.get("results", []):
            out.append({
                "title": str(r.get("title") or "").strip(),
                "url": str(r.get("url") or "").strip(),
                "source": "Tavily",
                "published": str(r.get("published_date") or ""),
                "summary": str(r.get("content") or "")[:600],
                "status": "OK",
            })
        return out
    except Exception:
        return []


def _extract_excerpt_jina(url: str, max_chars: int = 900, timeout_sec: int = 12) -> str:
    """Use free r.jina.ai reader to pull clean article text for grounding."""
    if not url or "news.google.com/rss/articles/" in url:
        return ""
    jina_url = f"https://r.jina.ai/{url}"
    req = urllib.request.Request(jina_url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
        cleaned = re.sub(r"\s+", " ", text).strip()
        return cleaned[:max_chars]
    except Exception:
        return ""


def live_web_research(topic: str, max_results: int = 8) -> list[dict]:
    """
    Live multi-source retrieval:
    1. Tavily (if real key supplied in .env)
    2. Google News RSS Search (always free, live)
    3. Parallel Jina Reader excerpt extraction for direct non-redirect URLs
    """
    results = _fetch_tavily(topic, max_items=max_results)
    if len(results) < 3:
        gn = _fetch_google_news_rss(topic, max_items=max_results)
        seen = {r.get("title", "").lower() for r in results}
        for item in gn:
            if item["title"].lower() not in seen:
                results.append(item)
                seen.add(item["title"].lower())

    # Enrich non-redirect URLs with Jina body excerpts in parallel
    def _enrich(item: dict) -> dict:
        if len(item.get("summary", "")) < 120:
            excerpt = _extract_excerpt_jina(item.get("url", ""))
            if excerpt:
                item["summary"] = excerpt
        return item

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_enrich, results[:max_results]))

    return results
