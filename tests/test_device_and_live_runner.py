from veriframe.config.device_llm import select_local_models
from veriframe.pipeline.daily_live_runner import _extract_keywords, recursive_live_crawl


def test_select_local_models_tiers():
    assert select_local_models(8.0, 0.0, 4, 20.0)[0] == "tier1_compact"
    assert select_local_models(16.0, 0.0, 8, 50.0)[0] == "tier2_mid_cpu"
    assert select_local_models(32.0, 0.0, 12, 100.0)[0] == "tier3_high"
    assert select_local_models(32.0, 16.0, 16, 200.0)[0] == "tier4_gpu_pro"


def test_recursive_live_crawl_deduplicates_urls(monkeypatch):
    def fake_scrape(query: str, max_articles: int = 18):
        return [
            {"title": "Solar Cell Growth 2026", "url": "https://example.com/a", "summary": "Wafer expansion"},
            {"title": "Duplicate URL Item", "url": "https://example.com/a", "summary": "Same URL"},
            {"title": "Grid Storage Boom", "url": "https://example.com/b", "summary": "Battery tariffs"},
        ]

    monkeypatch.setattr("veriframe.pipeline.daily_live_runner.deep_scrape_topic", fake_scrape)
    res = recursive_live_crawl("solar manufacturing", max_pages=10, max_hops=2)
    urls = [r["url"] for r in res]
    assert len(urls) == len(set(urls)) == 2


def test_extract_keywords_filters_stopwords():
    kws = _extract_keywords("The India news report on semiconductor wafer expansion", top_n=3)
    assert "semiconductor" in kws
    assert "the" not in kws
