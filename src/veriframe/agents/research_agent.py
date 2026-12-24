import hashlib
import logging
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlparse

import httpx

from veriframe.state.models import SourceDoc

logger = logging.getLogger(__name__)

_LOCALE_MAP = {
    "en": ("en-IN", "IN", "IN:en"),
    "te": ("te", "IN", "IN:te"),
    "hi": ("hi", "IN", "IN:hi"),
}

_TRUSTED_DOMAINS = {
    "reuters.com": 0.95,
    "bbc.com": 0.92,
    "bbc.co.uk": 0.92,
    "thehindu.com": 0.88,
    "economictimes.indiatimes.com": 0.86,
    "electronics.economictimes.indiatimes.com": 0.86,
    "livemint.com": 0.86,
    "indianexpress.com": 0.86,
    "ndtv.com": 0.82,
    "eenadu.net": 0.82,
    "sakshi.com": 0.78,
    "andhrajyothy.com": 0.78,
}


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_source_id(url: str, title: str) -> str:
    digest = hashlib.sha1(f"{url}|{title}".encode("utf-8")).hexdigest()[:10]
    return f"src_{digest}"


def _extract_domain(url: str) -> str:
    host = (urlparse(url).hostname or "unknown.source").lower()
    return host.removeprefix("www.")


def _credibility_for_domain(domain: str) -> float:
    if domain in _TRUSTED_DOMAINS:
        return _TRUSTED_DOMAINS[domain]
    for known, score in _TRUSTED_DOMAINS.items():
        if domain.endswith("." + known):
            return score
    return 0.62


def _parse_rss_xml(xml_text: str, limit: int = 8) -> list[SourceDoc]:
    docs: list[SourceDoc] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        logger.warning("RSS XML parse failed: %s", exc)
        return docs

    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        if not title or not link:
            continue
        source_el = item.find("source")
        source_url = source_el.attrib.get("url", "") if source_el is not None else ""
        domain = _extract_domain(source_url) if source_url else _extract_domain(link)
        docs.append(
            SourceDoc(
                source_id=_make_source_id(link, title),
                url=link,
                domain=domain,
                title=title,
                excerpt=desc or title,
                content_hash=_content_hash(f'{title}|{desc or title}'),
                credibility_weight=_credibility_for_domain(domain),
            )
        )
    return docs


def fetch_google_news_rss(topic: str, lang: str = "en", limit: int = 8) -> list[SourceDoc]:
    hl, gl, ceid = _LOCALE_MAP.get(lang.lower().split("-")[0], _LOCALE_MAP["en"])
    url = f"https://news.google.com/rss/search?q={quote(topic)}&hl={hl}&gl={gl}&ceid={ceid}"
    try:
        with httpx.Client(timeout=15.0, headers={"User-Agent": "VeriFrame/0.2"}) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return _parse_rss_xml(resp.text, limit=limit)
    except Exception as exc:
        logger.warning("Google News RSS fetch failed for '%s' (%s): %s", topic, lang, exc)
        return []


def fetch_youtube_channel_rss(channel_id: str, limit: int = 5) -> list[SourceDoc]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={quote(channel_id.strip())}"
    docs: list[SourceDoc] = []
    try:
        with httpx.Client(timeout=15.0, headers={"User-Agent": "VeriFrame/0.2"}) as client:
            resp = client.get(url)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
            ns = {"atom": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/"}
            for entry in root.findall("atom:entry", ns)[:limit]:
                title = (entry.findtext("atom:title", "", ns) or "").strip()
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                desc = (entry.findtext("media:group/media:description", "", ns) or "").strip()
                if not title or not link:
                    continue
                docs.append(
                    SourceDoc(
                        source_id=_make_source_id(link, title),
                        url=link,
                        domain="youtube.com",
                        title=title,
                        excerpt=desc[:500] or title,
                        content_hash=_content_hash(f'{title}|{desc[:500] or title}'),
                        credibility_weight=0.58,
                    )
                )
    except Exception as exc:
        logger.warning("YouTube RSS fetch failed for '%s': %s", channel_id, exc)
    return docs


def build_seed_source(seed_text: str, seed_url: str = "manual://social-seed") -> SourceDoc:
    domain = _extract_domain(seed_url) if seed_url.startswith("http") else "unverified.social"
    return SourceDoc(
        source_id=_make_source_id(seed_url, seed_text),
        url=seed_url,
        domain=domain,
        title=seed_text[:160].strip(),
        excerpt=seed_text.strip(),
        content_hash=_content_hash(seed_text.strip()),
        credibility_weight=0.35,
    )


def gather_sources_for_topic(
    topic: str,
    lang: str = "en",
    limit: int = 8,
    seed_text: str | None = None,
    seed_url: str | None = None,
    youtube_channel_ids: list[str] | None = None,
) -> list[SourceDoc]:
    docs: list[SourceDoc] = []
    if seed_text and seed_text.strip():
        docs.append(build_seed_source(seed_text.strip(), seed_url or "manual://social-seed"))

    docs.extend(fetch_google_news_rss(topic=topic, lang=lang, limit=limit))

    for ch_id in (youtube_channel_ids or []):
        docs.extend(fetch_youtube_channel_rss(ch_id, limit=4))

    seen: set[str] = set()
    unique: list[SourceDoc] = []
    for d in docs:
        if d.source_id not in seen:
            seen.add(d.source_id)
            unique.append(d)
    return unique


def fetch_rss_sources(query: str, max_items: int = 8, timeout_sec: int = 10) -> list[dict]:
    """Fetch recent RSS news entries matching query with safe network/parse fallbacks."""
    import urllib.parse
    import urllib.request
    import xml.etree.ElementTree as ET

    if not query or not query.strip() or max_items <= 0:
        return []

    encoded = urllib.parse.quote_plus(query.strip())
    feed_urls = [
        f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en",
    ]
    items: list[dict] = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; VeriFrame/1.0)"}

    for url in feed_urls:
        if len(items) >= max_items:
            break
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            for node in root.findall(".//item"):
                if len(items) >= max_items:
                    break
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                pub_date = (node.findtext("pubDate") or "").strip()
                desc = (node.findtext("description") or "").strip()
                if title or link:
                    items.append(
                        {
                            "title": title,
                            "url": link,
                            "published": pub_date,
                            "summary": desc,
                            "source": "rss",
                        }
                    )
        except Exception:
            continue

    return items[:max_items]
