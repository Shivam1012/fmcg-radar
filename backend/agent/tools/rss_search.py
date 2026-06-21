from __future__ import annotations

from datetime import date, datetime, timezone
import os
import time
from time import mktime
from typing import Dict, List, Optional
from urllib.parse import urlparse

import feedparser
import requests

FMCG_KEYWORDS = [
    "fmcg",
    "cpg",
    "consumer staples",
    "consumer goods",
    "food",
    "beverage",
    "packaged food",
    "personal care",
    "beauty",
    "household",
    "snacks",
    "grocery",
]

DEAL_KEYWORDS = [
    "acquisition",
    "acquire",
    "merger",
    "m&a",
    "investment",
    "funding",
    "stake",
    "buyout",
    "private equity",
    "venture capital",
    "dealmaking",
]

RSS_FEEDS = [
    "https://www.reutersagency.com/feed/?best-topics=business-finance&post_type=best",
    "https://economictimes.indiatimes.com/rssfeedsdefault.cms",
    "https://www.livemint.com/rss/news",
    "https://www.cnbctv18.com/commonfeeds/v1/eng/rss/business",
    "https://www.nasdaq.com/feed/rssoutbound?category=Markets",
    "https://feeds.feedburner.com/pehub",
    "https://www.foodbusinessnews.net/rss/topic/66-mergers-acquisitions",
    "https://www.just-food.com/rss/news/",
    "https://www.foodbev.com/feed/",
    "https://www.fmcgbusiness.com.au/feed/",
]


def _safe_iso_from_struct(tm_struct) -> str:
    if not tm_struct:
        return datetime.now(tz=timezone.utc).isoformat()
    return datetime.fromtimestamp(mktime(tm_struct), tz=timezone.utc).isoformat()


def _parse_iso_date(value: str | None) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _within_date_range(published_at: str, date_from: str | None, date_to: str | None) -> bool:
    article_date = _parse_iso_date(published_at)
    if article_date is None:
        return True
    from_date = _parse_iso_date(date_from)
    to_date = _parse_iso_date(date_to)
    if from_date and article_date < from_date:
        return False
    if to_date and article_date > to_date:
        return False
    return True


def _contains_hits(text: str, terms: List[str]) -> int:
    t = text.lower()
    return sum(1 for term in terms if term in t)


def _signal_score(title: str, snippet: str) -> float:
    text = f"{title} {snippet}".lower()
    fmcg_hits = _contains_hits(text, FMCG_KEYWORDS)
    deal_hits = _contains_hits(text, DEAL_KEYWORDS)
    if fmcg_hits == 0:
        return 0.0
    return float((2 * fmcg_hits) + deal_hits)


def _normalize_entry(entry: Dict, source_title: str) -> Dict[str, str]:
    url = entry.get("link", "")
    return {
        "title": entry.get("title", ""),
        "url": url,
        "source_domain": urlparse(url).netloc.lower(),
        "published_at": _safe_iso_from_struct(entry.get("published_parsed") or entry.get("updated_parsed")),
        "snippet": entry.get("summary", ""),
        "provider": source_title or urlparse(url).netloc.lower(),
    }


def search_rss_news(
    user_query: str,
    regions: List[str],
    max_items: int,
    date_from: str | None = None,
    date_to: str | None = None,
) -> List[Dict[str, str]]:
    fast_mode = os.getenv("LATENCY_MODE", "fast").lower() == "fast"
    # Keep fast mode bounded but include priority regional sources.
    feed_urls = RSS_FEEDS[:6] if fast_mode else RSS_FEEDS
    max_entries_per_feed = 20 if fast_mode else 60
    request_timeout_sec = int(os.getenv("RSS_REQUEST_TIMEOUT_SEC", "4" if fast_mode else "6"))
    overall_timeout_sec = int(os.getenv("RSS_OVERALL_TIMEOUT_SEC", "10" if fast_mode else "16"))
    deadline = time.monotonic() + max(4, overall_timeout_sec)

    all_rows: List[Dict[str, str]] = []
    query_terms = [q for q in user_query.lower().split() if len(q) > 2]
    region_terms = [r.lower() for r in regions]

    for feed_url in feed_urls:
        if time.monotonic() >= deadline:
            break
        try:
            response = requests.get(feed_url, timeout=request_timeout_sec)
            response.raise_for_status()
            parsed = feedparser.parse(response.content)
        except Exception:
            continue

        source_title = parsed.feed.get("title", "") if getattr(parsed, "feed", None) else ""
        entries = getattr(parsed, "entries", []) or []
        for entry in entries[:max_entries_per_feed]:
            row = _normalize_entry(entry, source_title)
            if not _within_date_range(row.get("published_at", ""), date_from, date_to):
                continue

            text = f"{row.get('title', '')} {row.get('snippet', '')}".lower()
            signal = _signal_score(row.get("title", ""), row.get("snippet", ""))
            query_match = any(term in text for term in query_terms) if query_terms else True
            region_match = any(term in text for term in region_terms) if region_terms else True

            if signal > 0 and (query_match or region_match or not query_terms):
                row["rss_signal_score"] = signal
                all_rows.append(row)

    # De-duplicate by URL/title and rank by signal.
    seen = set()
    deduped: List[Dict[str, str]] = []
    for row in sorted(all_rows, key=lambda r: float(r.get("rss_signal_score", 0.0)), reverse=True):
        key = (row.get("url", "").strip().lower(), row.get("title", "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)

    return deduped[:max_items]
