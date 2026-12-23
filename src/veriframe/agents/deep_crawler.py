from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from veriframe.state.evidence_graph import MediaItem, SourceEvidenceTree

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_JUNK_URL_MARKERS = (
    "/login",
    "/signin",
    "/signup",
    "/subscribe",
    "/privacy",
    "/terms",
    "/cookie",
    "/advertise",
    "news.google.com",
    "duckduckgo.com",
    "doubleclick.net",
    "facebook.com/sharer",
    "twitter.com/intent",
    "x.com/intent",
    "t.me/share",
    "whatsapp.com/send",
)

_BOILERPLATE_LINE_PATTERNS = (
    r"help center",
    r"terms of service",
    r"privacy policy",
    r"cookie policy",
    r"ads info",
    r"x corp\.",
    r"all rights reserved",
    r"sign in",
    r"subscribe now",
    r"add as a preferred source",
    r"follow us on",
    r"download our app",
    r"access \d+ free stories",
    r"sign-up/manage",
    r"newsletter subscriptions",
    r"discounts & offers",
    r"early access to",
    r"get notified by email",
    r"published\s*-\s*[a-z]+\s+\d+",
    r"published\s+on\s*[a-z]*\d+",
)

_BAD_MEDIA_TOKENS = (
    "logo",
    "sprite",
    "icon",
    "avatar",
    "tracking",
    "1x1",
    "banner",
    "promo",
    "subscribe",
    "preferred-source",
    "google-news",
    "default-image",
    "placeholder",
    "watermark",
    "since-1928",
)

_DIRECT_RSS_FEEDS = [
    "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss",
    "https://www.thehindu.com/sci-tech/feeder/default.rss",
    "https://indianexpress.com/section/india/feed/",
    "https://indianexpress.com/section/technology/feed/",
    "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
]


def is_clean_fact_line(line: str) -> bool:
    s = " ".join(line.split()).strip()
    if len(s) < 35:
        return False
    low = s.lower()
    if any(re.search(pat, low) for pat in _BOILERPLATE_LINE_PATTERNS):
        return False
    return True


def score_image_relevance(
    url: str, alt_text: str, topic: str, width: int = 0, height: int = 0
) -> float:
    combined = f"{url.lower()} {alt_text.lower()}"
    if any(bt in combined for bt in _BAD_MEDIA_TOKENS):
        return -10.0
    if width > 0 and height > 0:
        if width < 500 or height < 280:
            return -5.0
        ratio = width / max(height, 1)
        if ratio < 0.75 or ratio > 2.4:
            return -4.0
    topic_words = {w.lower() for w in re.findall(r"[A-Za-z0-9-]+", topic) if len(w) > 3}
    score = 1.0
    for w in topic_words:
        if w in combined:
            score += 2.0
    return round(score, 2)


def _image_dimensions(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            return im.size
    except Exception:
        return (0, 0)


def build_query_variants(query: str) -> list[str]:
    clean = " ".join(query.split()).strip()
    if not clean:
        return []
    words = [w for w in re.findall(r"[A-Za-z0-9-]+", clean) if len(w) > 2]
    variants = [clean]
    if len(words) >= 3:
        variants.append(" ".join(words[:3]))
        variants.append(" ".join(words[-3:]))
    variants.append(f"{clean} funding budget timeline")
    variants.append(f"{clean} reason background launch")
    out: list[str] = []
    seen: set[str] = set()
    for v in variants:
        k = v.lower().strip()
        if k and k not in seen:
            seen.add(k)
            out.append(v.strip())
    return out[:6]


def is_same_topic_link(
    query: str, anchor_text: str, target_url: str, base_domain: str
) -> tuple[bool, float]:
    q_tokens = {t.lower() for t in re.findall(r"[A-Za-z0-9-]+", query) if len(t) > 3}
    hay = f"{anchor_text} {target_url}".lower()
    if not target_url.startswith(("http://", "https://")):
        return False, 0.0
    if any(m in target_url.lower() for m in _JUNK_URL_MARKERS):
        return False, 0.0
    overlap = sum(1 for tok in q_tokens if tok in hay)
    same_domain = bool(base_domain and base_domain.lower() in target_url.lower())
    score = overlap + (0.5 if same_domain else 0.0)
    return (overlap >= 1), round(score, 2)


def _fetch_url_bytes(url: str, timeout: int = 10) -> tuple[int, str, bytes]:
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        import httpx  # type: ignore

        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            return resp.status_code, str(resp.url), resp.content
    except Exception:
        pass

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200) or 200
            final_url = resp.geturl() or url
            body = resp.read()
            return status, final_url, body
    except urllib.error.HTTPError as exc:
        return exc.code or 403, url, b""
    except Exception:
        return 0, url, b""


def _discover_from_ddgs_batch(queries: list[str], per_query: int = 15) -> list[str]:
    urls: list[str] = []
    try:
        from ddgs import DDGS  # type: ignore
    except Exception:
        try:
            from duckduckgo_search import DDGS  # type: ignore
        except Exception:
            return urls

    try:
        with DDGS() as d:
            for q in queries:
                for item in d.news(q, max_results=per_query) or []:
                    u = (item.get("url") or item.get("href") or "").strip()
                    if u.startswith(("http://", "https://")) and u not in urls:
                        urls.append(u)
                for item in d.text(q, max_results=per_query) or []:
                    u = (item.get("href") or item.get("url") or "").strip()
                    if u.startswith(("http://", "https://")) and u not in urls:
                        urls.append(u)
    except Exception:
        pass
    return urls


def _discover_from_direct_rss(query: str, max_results: int = 20) -> list[str]:
    q_tokens = {t.lower() for t in re.findall(r"[A-Za-z0-9-]+", query) if len(t) > 3}
    urls: list[str] = []
    for feed_url in _DIRECT_RSS_FEEDS:
        st, _, raw = _fetch_url_bytes(feed_url, timeout=8)
        if st != 200 or not raw:
            continue
        try:
            root = ET.fromstring(raw)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                desc = (item.findtext("description") or "").strip()
                link = (item.findtext("link") or "").strip()
                hay = f"{title} {desc} {link}".lower()
                if not link.startswith(("http://", "https://")):
                    continue
                overlap = sum(1 for tok in q_tokens if tok in hay)
                if overlap >= 1 and link not in urls:
                    urls.append(link)
                    if len(urls) >= max_results:
                        return urls
        except Exception:
            continue
    return urls


def _discover_from_hn(query: str, hits: int = 15) -> list[str]:
    hn_url = (
        f"https://hn.algolia.com/api/v1/search?query={urllib.parse.quote(query)}"
        f"&tags=story&hitsPerPage={min(hits, 40)}"
    )
    st, _, raw = _fetch_url_bytes(hn_url, timeout=8)
    if st != 200 or not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        urls: list[str] = []
        for hit in data.get("hits") or []:
            u = (hit.get("url") or "").strip()
            if u.startswith(("http://", "https://")) and u not in urls:
                urls.append(u)
        return urls
    except Exception:
        return []


def discover_candidate_urls(queries: list[str] | str, max_sources: int = 30) -> list[str]:
    base_queries = [queries] if isinstance(queries, str) else [q for q in queries if q.strip()]
    expanded: list[str] = []
    seen_q: set[str] = set()
    for q in base_queries:
        for v in build_query_variants(q):
            if v.lower() not in seen_q:
                seen_q.add(v.lower())
                expanded.append(v)

    urls: list[str] = []
    seen_u: set[str] = set()

    def _add(u: str) -> None:
        clean = u.strip()
        if (
            clean.startswith(("http://", "https://"))
            and not any(m in clean.lower() for m in _JUNK_URL_MARKERS)
            and clean not in seen_u
        ):
            seen_u.add(clean)
            urls.append(clean)

    for u in _discover_from_ddgs_batch(expanded, per_query=15):
        _add(u)
        if len(urls) >= max_sources:
            return urls[:max_sources]

    for q in expanded:
        for u in _discover_from_direct_rss(q, max_results=max_sources):
            _add(u)
            if len(urls) >= max_sources:
                return urls[:max_sources]

        for u in _discover_from_hn(q, hits=min(15, max_sources)):
            _add(u)
            if len(urls) >= max_sources:
                return urls[:max_sources]

    return urls[:max_sources]


def _extract_text_and_media_candidates(
    html_text: str, base_url: str
) -> tuple[str, str, list[tuple[str, str]], list[tuple[str, str]], list[str]]:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else ""

    body_text = ""
    try:
        import trafilatura  # type: ignore

        extracted = trafilatura.extract(html_text, include_comments=False, include_tables=False)
        if extracted and len(extracted.strip()) > 120:
            body_text = extracted.strip()
    except Exception:
        body_text = ""

    if not body_text:
        paras = re.findall(r"<p[^>]*>(.*?)</p>", html_text, re.IGNORECASE | re.DOTALL)
        cleaned_paras = []
        for p in paras:
            txt = re.sub(r"<[^>]+>", " ", p)
            txt = html.unescape(re.sub(r"\s+", " ", txt)).strip()
            if is_clean_fact_line(txt):
                cleaned_paras.append(txt)
        body_text = "\n".join(cleaned_paras)

    links: list[tuple[str, str]] = []
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html_text, re.IGNORECASE | re.DOTALL
    ):
        href = urllib.parse.urljoin(base_url, html.unescape(m.group(1).strip()))
        anchor = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).strip()
        links.append((anchor, href))

    img_candidates: list[tuple[str, str]] = []
    seen_imgs: set[str] = set()
    for m in re.finditer(r"<img\b([^>]*)>", html_text, re.IGNORECASE):
        attrs = m.group(1)
        src_m = re.search(r'\bsrc=["\']([^"\']+)["\']', attrs, re.IGNORECASE)
        if not src_m:
            continue
        src = urllib.parse.urljoin(base_url, html.unescape(src_m.group(1).strip()))
        alt_m = re.search(r'\balt=["\']([^"\']*)["\']', attrs, re.IGNORECASE)
        alt_txt = html.unescape(alt_m.group(1)).strip() if alt_m else ""
        if src.startswith(("http://", "https://")) and src not in seen_imgs:
            seen_imgs.add(src)
            img_candidates.append((src, alt_txt))

    vid_urls: list[str] = []
    for m in re.finditer(r'<(?:video|source)[^>]+src=["\']([^"\']+)["\']', html_text, re.IGNORECASE):
        src = urllib.parse.urljoin(base_url, html.unescape(m.group(1).strip()))
        if src.startswith(("http://", "https://")) and src not in vid_urls:
            vid_urls.append(src)

    return title, body_text, links, img_candidates, vid_urls


def _save_capped_media(
    media_dir: Path,
    img_candidates: list[tuple[str, str]],
    vid_urls: list[str],
    topic: str,
) -> list[MediaItem]:
    media_dir.mkdir(parents=True, exist_ok=True)
    saved: list[MediaItem] = []

    ranked_imgs = sorted(
        img_candidates,
        key=lambda item: score_image_relevance(item[0], item[1], topic),
        reverse=True,
    )

    img_count = 0
    for u, alt in ranked_imgs:
        if img_count >= 3:
            break
        if score_image_relevance(u, alt, topic) < 0:
            continue
        st, _, data = _fetch_url_bytes(u, timeout=8)
        if st == 200 and len(data) > 6000:
            ext = ".jpg"
            if ".png" in u.lower():
                ext = ".png"
            elif ".webp" in u.lower():
                ext = ".webp"
            out_p = media_dir / f"img_{img_count + 1}{ext}"
            out_p.write_bytes(data)
            w, h = _image_dimensions(out_p)
            rel_score = score_image_relevance(u, alt, topic, width=w, height=h)
            if rel_score < 0:
                out_p.unlink(missing_ok=True)
                continue
            saved.append(
                MediaItem(
                    media_type="image",
                    source_url=u,
                    local_path=str(out_p),
                    width=w,
                    height=h,
                    relevance_score=rel_score,
                )
            )
            img_count += 1

    vid_count = 0
    for u in vid_urls:
        if vid_count >= 1:
            break
        if any(bad in u.lower() for bad in _BAD_MEDIA_TOKENS):
            continue
        st, _, data = _fetch_url_bytes(u, timeout=10)
        if st == 200 and len(data) > 50000:
            out_p = media_dir / "vid_1.mp4"
            out_p.write_bytes(data)
            saved.append(
                MediaItem(
                    media_type="video",
                    source_url=u,
                    local_path=str(out_p),
                    relevance_score=2.0,
                )
            )
            vid_count += 1

    return saved


def crawl_sources_to_temp_evidence(
    query: str,
    temp_evidence_dir: Path,
    max_sources: int = 30,
    max_child_links_per_source: int = 3,
    extra_queries: list[str] | None = None,
) -> list[SourceEvidenceTree]:
    temp_evidence_dir.mkdir(parents=True, exist_ok=True)
    all_queries = [query, *(extra_queries or [])]
    seed_urls = discover_candidate_urls(all_queries, max_sources=max_sources)
    trees: list[SourceEvidenceTree] = []
    domain_last_hit: dict[str, float] = {}

    for idx, url in enumerate(seed_urls, start=1):
        source_id = f"source_{idx:02d}"
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc.lower()

        prev = domain_last_hit.get(domain, 0.0)
        wait = 0.4 - (time.time() - prev)
        if wait > 0:
            time.sleep(min(wait, 0.4))
        domain_last_hit[domain] = time.time()

        status, final_url, raw = _fetch_url_bytes(url, timeout=10)
        final_domain = urllib.parse.urlparse(final_url).netloc.lower() or domain

        if status in (401, 403, 429, 451) or not raw:
            trees.append(
                SourceEvidenceTree(
                    source_id=source_id,
                    seed_url=url,
                    final_url=final_url,
                    domain=final_domain,
                    title="",
                    status=(
                        "BLOCKED_OR_PAYWALLED"
                        if status in (401, 403, 429, 451)
                        else "ERROR"
                    ),
                    full_text="",
                    line_count=0,
                )
            )
            continue

        html_str = raw.decode("utf-8", errors="ignore")
        title, body_text, links, img_cands, vid_urls = _extract_text_and_media_candidates(
            html_str, final_url
        )
        followed: list[str] = []

        scored_children: list[tuple[float, str]] = []
        for anchor, child_url in links:
            ok, sc = is_same_topic_link(query, anchor, child_url, final_domain)
            if ok and child_url != final_url:
                scored_children.append((sc, child_url))
        scored_children.sort(key=lambda x: x[0], reverse=True)

        extra_chunks: list[str] = []
        for _, child_url in scored_children[:max_child_links_per_source]:
            if child_url in followed:
                continue
            followed.append(child_url)
            c_st, c_final, c_raw = _fetch_url_bytes(child_url, timeout=8)
            if c_st == 200 and c_raw:
                _, c_body, _, c_imgs, c_vids = _extract_text_and_media_candidates(
                    c_raw.decode("utf-8", errors="ignore"), c_final
                )
                if c_body:
                    extra_chunks.append(c_body)
                for ic in c_imgs:
                    if ic[0] not in {x[0] for x in img_cands}:
                        img_cands.append(ic)
                for vu in c_vids:
                    if vu not in vid_urls:
                        vid_urls.append(vu)

        combined_text = "\n".join([t for t in [body_text, *extra_chunks] if t]).strip()
        lines = [ln.strip() for ln in combined_text.splitlines() if is_clean_fact_line(ln)]
        media_items = _save_capped_media(
            temp_evidence_dir / "media" / source_id, img_cands, vid_urls, query
        )

        tree = SourceEvidenceTree(
            source_id=source_id,
            seed_url=url,
            final_url=final_url,
            domain=final_domain,
            title=title,
            status="OK" if lines else "ERROR",
            full_text="\n".join(lines),
            line_count=len(lines),
            child_urls_followed=followed,
            media=media_items,
        )
        trees.append(tree)
        (temp_evidence_dir / f"{source_id}.json").write_text(
            json.dumps(tree.to_dict(), indent=2), encoding="utf-8"
        )

    return trees
