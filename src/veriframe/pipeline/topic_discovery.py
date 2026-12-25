from __future__ import annotations

import hashlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

RSS_FEEDS: dict[str, list[tuple[str, str]]] = {
    "india_tech": [
        ("google_news_india_tech", "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-IN&gl=IN&ceid=IN:en"),
        ("google_news_india_biz", "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-IN&gl=IN&ceid=IN:en"),
        ("economic_times_tech", "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms"),
    ],
    "india_policy": [
        ("google_news_india_nation", "https://news.google.com/rss/headlines/section/topic/NATION?hl=en-IN&gl=IN&ceid=IN:en"),
        ("the_hindu_national", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ],
    "global": [
        ("google_news_world", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"),
        ("google_news_sci", "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en"),
    ],
}


_NOISE_PATTERNS = re.compile(
    r"(\$\d+|\b\d+%\s*off\b|\bbundle\b|\bdeal[s]?\b|\bdiscount\b|\bcoupon\b|\bpromo\b|"
    r"\bbuy now\b|\blimited time\b|\bhoroscope\b|\bgift guide\b|\bblack friday\b|\bcyber monday\b|"
    r"\beur/usd\b|\busdjpy\b|\bgbp/usd\b|\bforex\b|\bchristmas pressure\b|\btechnical analysis\b)",
    re.IGNORECASE,
)

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "over", "into", "after",
    "amid", "says", "said", "will", "new", "more", "than", "about", "what", "how",
    "why", "india", "indian", "news", "times", "hindu", "economic", "today", "live",
    "updates", "update", "report", "reports", "2025", "2026", "2027",
}


@dataclass
class DiscoveredTopic:
    topic: str
    score: float
    feed_count: int
    sources: list[str]
    sample_headline: str
    category: str
    discovered_at: str


def _tokenize_title(title: str) -> list[str]:
    clean = re.sub(r"[^a-zA-Z0-9\s]", " ", title.lower())
    return [w for w in clean.split() if len(w) >= 4 and w not in _STOPWORDS]


def _fetch_rss_items(feed_name: str, url: str, timeout_sec: float = 10.0, limit: int = 20) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VeriFrame/1.0 (+local-research)"})
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            # Strip trailing " - Source Name" added by Google News RSS
            if " - " in title:
                title = title.rsplit(" - ", 1)[0].strip()
            if len(title) >= 18 and not _NOISE_PATTERNS.search(title):
                items.append({"feed": feed_name, "title": title, "link": link, "pubDate": pub})
    except Exception:
        return []
    return items


def discover_trending_topics(
    category: str = "india_tech",
    max_results: int = 5,
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    """Fetch live RSS feeds and rank topics by cross-feed convergence and headline substance."""
    selected_feeds: list[tuple[str, str]] = []
    if category == "all":
        for feeds in RSS_FEEDS.values():
            selected_feeds.extend(feeds)
    else:
        selected_feeds = list(RSS_FEEDS.get(category, RSS_FEEDS["india_tech"]))

    all_items: list[dict[str, str]] = []
    seen_hashes: set[str] = set()
    feed_status: dict[str, int] = {}

    for feed_name, url in selected_feeds:
        fetched = _fetch_rss_items(feed_name, url, timeout_sec=timeout_sec)
        feed_status[feed_name] = len(fetched)
        for it in fetched:
            sig = hashlib.md5(it["title"].lower().encode("utf-8")).hexdigest()
            if sig in seen_hashes:
                continue
            seen_hashes.add(sig)
            all_items.append(it)

    if not all_items:
        return {
            "ok": False,
            "category": category,
            "feed_status": feed_status,
            "topics": [],
            "top_topic": None,
        }

    # Count keyword convergence across distinct feeds
    token_feeds: dict[str, set[str]] = {}
    token_freq: Counter[str] = Counter()
    for it in all_items:
        toks = set(_tokenize_title(it["title"]))
        for t in toks:
            token_freq[t] += 1
            token_feeds.setdefault(t, set()).add(it["feed"])

    scored: list[DiscoveredTopic] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    seen_topic_keys: set[tuple[str, ...]] = set()

    for it in all_items:
        toks = _tokenize_title(it["title"])
        if len(toks) < 3:
            continue
        # Score rewards multi-feed corroboration + keyword recurrence
        cross_feed_bonus = sum(max(0, len(token_feeds.get(t, set())) - 1) * 2.5 for t in set(toks))
        freq_score = sum(token_freq.get(t, 0) for t in set(toks)) * 0.4
        score = round(cross_feed_bonus + freq_score, 2)
        key = tuple(sorted(set(toks))[:4])
        if key in seen_topic_keys:
            continue
        seen_topic_keys.add(key)
        unique_sources = sorted({f for t in set(toks) for f in token_feeds.get(t, set())})
        scored.append(
            DiscoveredTopic(
                topic=it["title"],
                score=score,
                feed_count=len(unique_sources),
                sources=unique_sources,
                sample_headline=it["title"],
                category=category,
                discovered_at=now_iso,
            )
        )

    scored.sort(key=lambda x: (x.feed_count, x.score), reverse=True)
    top = scored[:max_results]
    return {
        "ok": bool(top),
        "category": category,
        "feed_status": feed_status,
        "topics": [asdict(t) for t in top],
        "top_topic": asdict(top[0]) if top else None,
    }
