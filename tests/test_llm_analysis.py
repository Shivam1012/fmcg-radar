from backend.agent.tools.llm_analysis import analyze_articles_with_llm


def test_llm_analysis_drops_stale_and_unknown(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    rows = [
        {
            "title": "Company A acquires Company B in packaged foods deal",
            "snippet": "The acquisition was announced this week with regulatory review pending.",
            "url": "https://example.com/new-deal",
            "source_domain": "example.com",
            "published_at": "2026-06-20T10:00:00+00:00",
            "fmcg_relevance_score": 0.8,
            "credibility_score": 0.7,
        },
        {
            "title": "2024 FMCG deal value report",
            "snippet": "Historical report on deal volume trends.",
            "url": "https://example.com/old-stats",
            "source_domain": "example.com",
            "published_at": "2024-01-10T10:00:00+00:00",
            "fmcg_relevance_score": 0.7,
            "credibility_score": 0.8,
        },
        {
            "title": "General business sentiment update",
            "snippet": "Analysts discuss outlook without named transactions.",
            "url": "https://example.com/non-deal",
            "source_domain": "example.com",
            "published_at": "2026-06-20T11:00:00+00:00",
            "fmcg_relevance_score": 0.4,
            "credibility_score": 0.6,
        },
    ]

    out, meta = analyze_articles_with_llm(
        records=rows,
        query="fmcg m&a",
        date_from="2026-06-15",
        date_to="2026-06-21",
        max_articles=8,
    )

    assert len(out) == 1
    assert out[0]["title"].startswith("Company A acquires")
    assert out[0]["deal_type"] in {"M&A", "Investment", "Divestiture", "Partnership", "Restructuring"}
    assert meta["filter_stats"]["dropped_stale"] >= 1
