from dataclasses import dataclass


@dataclass(frozen=True)
class RSSFeed:
    name: str
    url: str
    language: str   # "en", "te", "hi", "ta", "kn", "ml"
    region: str     # "IN", "GLOBAL", "AP"
    category: str   # "general", "tech", "business", "world", "politics"
    credibility: float = 0.85


# Core starter registry (expandable to 200+ feeds by appending entries or loading JSON)
RSS_FEEDS: list[RSSFeed] = [
    # --- India English (National & Tech/Business) ---
    RSSFeed("The Hindu National", "https://www.thehindu.com/news/national/feeder/default.rss", "en", "IN", "general", 0.92),
    RSSFeed("The Hindu Business", "https://www.thehindu.com/business/feeder/default.rss", "en", "IN", "business", 0.92),
    RSSFeed("The Hindu Sci-Tech", "https://www.thehindu.com/sci-tech/feeder/default.rss", "en", "IN", "tech", 0.92),
    RSSFeed("Indian Express India", "https://indianexpress.com/section/india/feed/", "en", "IN", "general", 0.90),
    RSSFeed("Indian Express Tech", "https://indianexpress.com/section/technology/feed/", "en", "IN", "tech", 0.90),
    RSSFeed("Times of India Top", "https://timesofindia.indiatimes.com/rssfeedstopstories.cms", "en", "IN", "general", 0.84),
    RSSFeed("NDTV India", "https://feeds.feedburner.com/ndtvnews-india-news", "en", "IN", "general", 0.86),
    RSSFeed("NDTV Tech", "https://feeds.feedburner.com/gadgets360-latest", "en", "IN", "tech", 0.84),
    RSSFeed("Economic Times Tech", "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms", "en", "IN", "tech", 0.88),
    RSSFeed("Livemint News", "https://www.livemint.com/rss/news", "en", "IN", "business", 0.88),
    RSSFeed("Hindustan Times India", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "en", "IN", "general", 0.85),
    RSSFeed("PIB India Releases", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", "en", "IN", "politics", 0.95),
    # --- Andhra Pradesh / Telugu ---
    RSSFeed("The Hindu AP", "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss", "en", "AP", "general", 0.92),
    RSSFeed("Eenadu Latest (Google RSS)", "https://news.google.com/rss/search?q=site:eenadu.net&hl=te&gl=IN&ceid=IN:te", "te", "AP", "general", 0.86),
    RSSFeed("Sakshi Latest (Google RSS)", "https://news.google.com/rss/search?q=site:sakshi.com&hl=te&gl=IN&ceid=IN:te", "te", "AP", "general", 0.80),
    RSSFeed("Andhra Jyothy (Google RSS)", "https://news.google.com/rss/search?q=site:andhrajyothy.com&hl=te&gl=IN&ceid=IN:te", "te", "AP", "general", 0.80),
    RSSFeed("TV9 Telugu (Google RSS)", "https://news.google.com/rss/search?q=site:tv9telugu.com&hl=te&gl=IN&ceid=IN:te", "te", "AP", "general", 0.78),
    # --- Hindi ---
    RSSFeed("BBC Hindi", "https://feeds.bbci.co.uk/hindi/rss.xml", "hi", "IN", "general", 0.90),
    RSSFeed("Dainik Bhaskar (Google RSS)", "https://news.google.com/rss/search?q=site:bhaskar.com&hl=hi&gl=IN&ceid=IN:hi", "hi", "IN", "general", 0.84),
    RSSFeed("Aaj Tak (Google RSS)", "https://news.google.com/rss/search?q=site:aajtak.in&hl=hi&gl=IN&ceid=IN:hi", "hi", "IN", "general", 0.82),
    # --- Tamil / Kannada / Malayalam ---
    RSSFeed("BBC Tamil", "https://feeds.bbci.co.uk/tamil/rss.xml", "ta", "IN", "general", 0.90),
    RSSFeed("The Hindu Tamil (Google RSS)", "https://news.google.com/rss/search?q=site:hindutamil.in&hl=ta&gl=IN&ceid=IN:ta", "ta", "IN", "general", 0.86),
    RSSFeed("Kannada Prabha (Google RSS)", "https://news.google.com/rss/search?q=site:kannadaprabha.com&hl=kn&gl=IN&ceid=IN:kn", "kn", "IN", "general", 0.82),
    RSSFeed("Manorama Online (Google RSS)", "https://news.google.com/rss/search?q=site:manoramaonline.com&hl=ml&gl=IN&ceid=IN:ml", "ml", "IN", "general", 0.86),
    # --- International / Global ---
    RSSFeed("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", "en", "GLOBAL", "world", 0.93),
    RSSFeed("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml", "en", "GLOBAL", "tech", 0.93),
    RSSFeed("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "en", "GLOBAL", "world", 0.87),
    RSSFeed("TechCrunch", "https://techcrunch.com/feed/", "en", "GLOBAL", "tech", 0.85),
    RSSFeed("The Verge", "https://www.theverge.com/rss/index.xml", "en", "GLOBAL", "tech", 0.84),
    RSSFeed("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "en", "GLOBAL", "tech", 0.88),
    RSSFeed("Reuters World (Google RSS)", "https://news.google.com/rss/search?q=site:reuters.com+world&hl=en-US&gl=US&ceid=US:en", "en", "GLOBAL", "world", 0.95),
    RSSFeed("AP News (Google RSS)", "https://news.google.com/rss/search?q=site:apnews.com&hl=en-US&gl=US&ceid=US:en", "en", "GLOBAL", "world", 0.95),
    RSSFeed("Bloomberg Tech (Google RSS)", "https://news.google.com/rss/search?q=site:bloomberg.com+technology&hl=en-US&gl=US&ceid=US:en", "en", "GLOBAL", "tech", 0.92),
    RSSFeed("MIT Technology Review", "https://www.technologyreview.com/feed/", "en", "GLOBAL", "tech", 0.91),
    RSSFeed("Nature News", "https://www.nature.com/nature.rss", "en", "GLOBAL", "tech", 0.96),
]


def select_feeds_for_request(
    topic: str,
    language: str = "en",
    include_global: bool = True,
    max_feeds: int = 20,
) -> list[RSSFeed]:
    """Select the highest-credibility relevant feeds based on user topic, region, and language."""
    lang = (language or "en").strip().lower()
    low_topic = (topic or "").lower()
    is_ap = any(k in low_topic for k in ("andhra", "amaravati", "vizag", "visakhapatnam", "vijayawada", "tirupati"))
    is_tech = any(k in low_topic for k in ("quantum", "ai", "chip", "semiconductor", "space", "isro", "tech", "software"))

    selected: list[RSSFeed] = []
    for f in RSS_FEEDS:
        if f.language == lang:
            selected.append(f)
        elif is_ap and f.region == "AP":
            selected.append(f)
        elif f.region == "IN" and f.language == "en" and (is_tech or f.category in ("general", "business")):
            selected.append(f)
        elif include_global and f.region == "GLOBAL" and (is_tech and f.category == "tech" or f.category == "world"):
            selected.append(f)

    # Deduplicate by URL and sort by credibility descending
    seen = set()
    uniq = []
    for f in sorted(selected, key=lambda x: x.credibility, reverse=True):
        if f.url not in seen:
            seen.add(f.url)
            uniq.append(f)
    return uniq[:max_feeds]


def load_extended_feeds(catalog_file: str = "config/rss_feeds_catalog.json") -> list[RSSFeed]:
    """Load additional RSSFeed entries from JSON catalog if present (supports 200+ feeds)."""
    import json
    from pathlib import Path

    p = Path(catalog_file)
    if not p.exists():
        return list(RSS_FEEDS)
    try:
        rows = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return list(RSS_FEEDS)

    merged: list[RSSFeed] = list(RSS_FEEDS)
    seen_urls = {f.url for f in merged}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get("url"):
            continue
        url = str(row["url"]).strip()
        if url in seen_urls:
            continue
        seen_urls.add(url)
        merged.append(
            RSSFeed(
                name=str(row.get("name") or url),
                url=url,
                language=str(row.get("language") or "en").lower(),
                region=str(row.get("region") or "IN").upper(),
                category=str(row.get("category") or "general").lower(),
                credibility=float(row.get("credibility") or 0.82),
            )
        )
    return merged
