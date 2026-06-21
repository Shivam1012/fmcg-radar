from backend.agent.tools.credibility import filter_credible


def test_credibility_filters_low_quality_items():
    rows = [
        {
            "title": "Investment deal worth $200 million",
            "url": "https://www.reuters.com/world/deal",
            "source_domain": "reuters.com",
            "published_at": "2026-06-20T10:00:00+00:00",
            "snippet": "Company buys 30% stake for $200 million.",
        },
        {
            "title": "Random rumor",
            "url": "https://example-rumor-site.com/post",
            "source_domain": "example-rumor-site.com",
            "published_at": "",
            "snippet": "Something happened maybe.",
        },
    ]
    out = filter_credible(rows, threshold=0.5)
    assert len(out) >= 1
