from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List
from urllib.parse import urlparse

HIGH_TRUST_DOMAINS = {
    "reuters.com": 1.0,
    "bloomberg.com": 0.95,
    "ft.com": 0.9,
    "wsj.com": 0.9,
    "cnbc.com": 0.85,
    "economictimes.indiatimes.com": 0.85,
    "livemint.com":0.80
}


def _domain_score(url: str, source_domain: str) -> float:
    domain = (source_domain or urlparse(url).netloc).lower()
    for trusted, score in HIGH_TRUST_DOMAINS.items():
        if domain.endswith(trusted):
            return score
    return 0.5


def _recency_score(published_at: str) -> float:
    if not published_at:
        return 0.3
    try:
        dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return 0.3

    now = datetime.now(tz=timezone.utc)
    hours = max(0.0, (now - dt).total_seconds() / 3600.0)
    if hours <= 24:
        return 1.0
    if hours <= 72:
        return 0.7
    return 0.4


def _evidence_score(text: str) -> float:
    t = text.lower()
    evidence_terms = ["million", "billion", "stake", "acquire", "valuation", "%", "$", "usd"]
    hits = sum(1 for term in evidence_terms if term in t)
    return min(1.0, 0.2 + 0.15 * hits)


def score_credibility(records: List[Dict]) -> List[Dict]:
    title_counts = {}
    for rec in records:
        key = rec.get("title", "").lower().strip()
        title_counts[key] = title_counts.get(key, 0) + 1

    out = []
    for rec in records:
        text = f"{rec.get('title', '')} {rec.get('snippet', '')}".strip()
        domain_component = _domain_score(rec.get("url", ""), rec.get("source_domain", ""))
        recency_component = _recency_score(rec.get("published_at", ""))
        evidence_component = _evidence_score(text)
        corroboration_component = 1.0 if title_counts.get(rec.get("title", "").lower().strip(), 0) > 1 else 0.4

        score = (
            0.4 * domain_component
            + 0.2 * recency_component
            + 0.2 * evidence_component
            + 0.2 * corroboration_component
        )
        rec["credibility_score"] = round(min(1.0, score), 3)
        out.append(rec)

    return out


def filter_credible(records: List[Dict], threshold: float = 0.5) -> List[Dict]:
    scored = score_credibility(records)
    return [rec for rec in scored if rec.get("credibility_score", 0.0) >= threshold]
