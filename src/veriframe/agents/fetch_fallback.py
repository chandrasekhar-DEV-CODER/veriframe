import urllib.request
from urllib.parse import quote

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9,te;q=0.8",
}


def fetch_with_jina_fallback(url: str, timeout_sec: int = 12) -> tuple[str, str]:
    """Fetch URL text with browser headers, falling back to free r.jina.ai markdown reader.

    Returns (text, source_mode) where source_mode is 'direct', 'jina_reader', or 'failed'.
    """
    if not url or not url.startswith(("http://", "https://")):
        return "", "failed"

    # Attempt 1: direct HTTP fetch with realistic browser headers
    try:
        req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            if len(raw.strip()) >= 200:
                return raw, "direct"
    except Exception:
        pass

    # Attempt 2: free Jina Reader fallback (bypasses many 403/JS blocks with $0 API key)
    try:
        jina_url = f"https://r.jina.ai/{url}"
        req = urllib.request.Request(jina_url, headers={"User-Agent": DEFAULT_HEADERS["User-Agent"]})
        with urllib.request.urlopen(req, timeout=timeout_sec + 4) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            if len(raw.strip()) >= 120:
                return raw, "jina_reader"
    except Exception:
        pass

    return "", "failed"
