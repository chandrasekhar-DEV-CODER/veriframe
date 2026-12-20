import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote_plus, urlparse

import httpx

from veriframe.state.models import SourceDoc
from veriframe.storage.cache_store import CacheStore


def decompose_queries(prompt: str) -> list[str]:
    clean = " ".join(prompt.strip().split())
    return [
        clean,
        f"{clean} latest news analysis",
        f"{clean} causes impact who affected",
    ]


def fetch_rss_sources(
    prompt: str,
    cache: CacheStore | None = None,
    max_items_per_query: int = 5,
    timeout_sec: float = 8.0,
) -> list[SourceDoc]:
    """Fetches public RSS search results for decomposed sub-queries with SHA-256 caching."""
    queries = decompose_queries(prompt)
    cache = cache or CacheStore()
    docs: list[SourceDoc] = []
    seen_hashes: set[str] = set()

    headers = {"User-Agent": "veriframe-research-bot/0.1 (+https://github.com/veriframe)"}
    with httpx.Client(timeout=timeout_sec, headers=headers, follow_redirects=True) as client:
        for q_idx, query in enumerate(queries):
            cache_key = cache.make_key("rss_search", query)
            xml_text = cache.get(cache_key)

            if xml_text is None and not cache.replay_mode:
                feed_url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
                try:
                    resp = client.get(feed_url)
                    resp.raise_for_status()
                    xml_text = resp.text
                    cache.set(cache_key, xml_text)
                except Exception:
                    continue

            if not xml_text:
                continue

            try:
                root = ET.fromstring(xml_text)
            except ET.ParseError:
                continue

            items = root.findall(".//item")[:max_items_per_query]
            for item_idx, item in enumerate(items):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = (item.findtext("description") or "").strip()
                if not title and not desc:
                    continue

                domain = urlparse(link).netloc or "news.google.com"
                content_hash = hashlib.sha256(f"{title}|{link}".encode("utf-8")).hexdigest()[:16]
                if content_hash in seen_hashes:
                    continue
                seen_hashes.add(content_hash)

                docs.append(
                    SourceDoc(
                        source_id=f"src_q{q_idx}_{item_idx}_{content_hash[:6]}",
                        url=link or "https://example.invalid",
                        domain=domain,
                        title=title,
                        excerpt=desc[:500],
                        published_at=datetime.now(timezone.utc),
                        credibility_weight=0.75,
                        content_hash=content_hash,
                    )
                )

    return docs
