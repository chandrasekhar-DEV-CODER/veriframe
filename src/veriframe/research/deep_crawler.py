import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed


def _query_angles(topic: str) -> list[str]:
    return [
        f"{topic}",
        f"{topic} numbers budget investment specs capacity",
        f"{topic} timeline deadline MOU partners companies",
        f"{topic} exports startups hardware technology",
        f"{topic} criticism challenges risks delay",
        f"{topic} jobs students impact economy",
    ]


def _fetch_url(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) veriframe-research/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _parse_rss(xml_text: str, source_tag: str) -> list[dict]:
    items = []
    try:
        root = ET.fromstring(xml_text)
        for item in root.findall(".//item")[:8]:
            title = html.unescape((item.findtext("title") or "").strip())
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or "")).strip()
            src_el = item.find("source")
            publisher = (src_el.text.strip() if src_el is not None and src_el.text else source_tag)
            if title and link:
                items.append({
                    "title": title,
                    "url": link,
                    "publisher": publisher,
                    "published": pub,
                    "summary": re.sub(r"\s+", " ", desc)[:500],
                    "full_text": "",
                })
    except Exception:
        pass
    return items


def _extract_jina_text(url: str) -> str:
    if not url or "news.google.com/rss/articles/" in url:
        return ""
    try:
        jina_url = f"https://r.jina.ai/{url}"
        txt = _fetch_url(jina_url, timeout=10)
        txt = re.sub(r"\s+", " ", txt).strip()
        return txt[:3500] if len(txt) > 250 else ""
    except Exception:
        return ""


def deep_scrape_topic(topic: str, max_articles: int = 18) -> list[dict]:
    """Multi-angle RSS search across Google News & Bing News + parallel full-article extraction."""
    raw: list[dict] = []
    seen_titles: set[str] = set()

    for q in _query_angles(topic):
        enc = urllib.parse.quote_plus(q)
        feeds = [
            (f"https://news.google.com/rss/search?q={enc}&hl=en-IN&gl=IN&ceid=IN:en", "GoogleNews"),
            (f"https://www.bing.com/news/search?q={enc}&format=rss", "BingNews"),
        ]
        for url, tag in feeds:
            try:
                xml_text = _fetch_url(url, timeout=10)
                for art in _parse_rss(xml_text, tag):
                    norm = re.sub(r"\W+", "", art["title"].lower())[:55]
                    if norm and norm not in seen_titles:
                        seen_titles.add(norm)
                        raw.append(art)
            except Exception:
                continue

    selected = raw[:max_articles]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_extract_jina_text, a["url"]): a for a in selected}
        for fut in as_completed(futs):
            art = futs[fut]
            full = fut.result()
            if full:
                art["full_text"] = full
    return selected
