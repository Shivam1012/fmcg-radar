from backend.agent.tools.dedup import deduplicate


def test_exact_dedup_removes_duplicate_url_and_title():
    records = [
        {"title": "A acquires B in FMCG deal", "url": "https://example.com/news?id=1&utm_source=x", "snippet": "..."},
        {"title": "A acquires B in FMCG deal", "url": "https://example.com/news?id=1", "snippet": "duplicate"},
    ]
    output, stats = deduplicate(records)
    assert len(output) == 1
    assert stats["input_count"] == 2
    assert stats["after_exact"] == 1
