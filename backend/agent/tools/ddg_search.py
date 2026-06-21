from __future__ import annotations

from datetime import date, datetime, timezone
import os
import time
from typing import Dict, List, Optional
from urllib.parse import urlparse

from ddgs import DDGS


FMCG_KEYWORDS = [
    "fmcg",
    "cpg",
    "consumer staples",
    "consumer goods",
    "food",
    "packaged foods",
    "beverage",
    "beverages",
    "personal care",
    "beauty",
    "household products",
    "home care",
    "snacks",
    "hygiene products",
    "grocery brands",
]

FMCG_COMPANY_HINTS = [
    "unilever",
    "nestle",
    "pepsico",
    "coca-cola",
    "procter and gamble",
    "mondelez",
    "kraft heinz",
    "danone",
    "colgate-palmolive",
    "reckitt",
]

DEAL_KEYWORDS = [
    "acquisition",
    "merger",
    "m&a",
    "m and a",
    "investment",
    "funding",
    "stake sale",
    "dealmaking",
    "buyout",
    "private equity",
    "venture capital",
]


def _safe_date(value: str | None) -> str:
    if not value:
        return datetime.now(tz=timezone.utc).isoformat()
    return value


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


def _to_timelimit(date_from: str | None, date_to: str | None) -> Optional[str]:
    from_date = _parse_iso_date(date_from)
    to_date = _parse_iso_date(date_to) or datetime.now(tz=timezone.utc).date()
    if not from_date:
        return None

    days = max(0, (to_date - from_date).days)
    if days <= 1:
        return "d"
    if days <= 7:
        return "w"
    if days <= 31:
        return "m"
    return None


def build_ddg_query(user_query: str, regions: List[str]) -> str:
    fmcg_terms = "(" + " OR ".join(FMCG_KEYWORDS[:6]) + ")"
    company_terms = "(" + " OR ".join(FMCG_COMPANY_HINTS[:5]) + ")"
    deal_terms = "(" + " OR ".join(DEAL_KEYWORDS) + ")"
    region_clause = ""
    if regions:
        region_clause = "(" + " OR ".join(regions) + ")"
    query = f"{user_query} {fmcg_terms} {deal_terms} {company_terms} {region_clause}".strip()
    return " ".join(query.split())


def _normalize_news_item(item: Dict[str, str]) -> Dict[str, str]:
    raw_url = item.get("url", "")
    domain = urlparse(raw_url).netloc.lower()
    return {
        "title": item.get("title", ""),
        "url": raw_url,
        "source_domain": domain,
        "published_at": _safe_date(item.get("date")),
        "snippet": item.get("body", ""),
        "provider": item.get("source", ""),
    }


def _normalize_text_item(item: Dict[str, str]) -> Dict[str, str]:
    raw_url = item.get("href", "")
    domain = urlparse(raw_url).netloc.lower()
    return {
        "title": item.get("title", ""),
        "url": raw_url,
        "source_domain": domain,
        "published_at": _safe_date(None),
        "snippet": item.get("body", ""),
        "provider": domain,
    }


def _contains_hits(text: str, terms: List[str]) -> int:
    t = text.lower()
    return sum(1 for term in terms if term in t)


def _signal_score(row: Dict[str, str]) -> float:
    text = f"{row.get('title', '')} {row.get('snippet', '')}".lower()
    fmcg_hits = _contains_hits(text, FMCG_KEYWORDS) + _contains_hits(text, FMCG_COMPANY_HINTS)
    deal_hits = _contains_hits(text, DEAL_KEYWORDS)
    if fmcg_hits == 0:
        return 0.0
    return float((2 * fmcg_hits) + deal_hits)


def _unique_rows(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    out: List[Dict[str, str]] = []
    for row in rows:
        key = (row.get("url", "").strip().lower(), row.get("title", "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _collect_news(
    ddgs: DDGS,
    query_candidates: List[str],
    max_items: int,
    timelimit: Optional[str],
    date_from: str | None,
    date_to: str | None,
    deadline: float,
) -> List[Dict[str, str]]:
    collected: List[Dict[str, str]] = []
    per_query = min(max(20, max_items), 50)
    for query in query_candidates:
        if time.monotonic() >= deadline:
            break
        try:
            raw_rows = [
                _normalize_news_item(item)
                for item in ddgs.news(query, max_results=per_query, timelimit=timelimit)
            ]
            rows = [
                row
                for row in raw_rows
                if _within_date_range(row.get("published_at", ""), date_from, date_to)
            ]
            collected.extend(rows)
        except Exception:
            try:
                raw_rows = [
                    _normalize_news_item(item)
                    for item in ddgs.news(query, max_results=per_query)
                ]
                rows = [
                    row
                    for row in raw_rows
                    if _within_date_range(row.get("published_at", ""), date_from, date_to)
                ]
                collected.extend(rows)
            except Exception:
                pass
            continue
    return _unique_rows(collected)


def _collect_text(
    ddgs: DDGS,
    query_candidates: List[str],
    max_items: int,
    timelimit: Optional[str],
    date_from: str | None,
    date_to: str | None,
    deadline: float,
) -> List[Dict[str, str]]:
    collected: List[Dict[str, str]] = []
    per_query = min(max(20, max_items), 50)
    for query in query_candidates:
        if time.monotonic() >= deadline:
            break
        try:
            raw_rows = [
                _normalize_text_item(item)
                for item in ddgs.text(query, max_results=per_query, timelimit=timelimit)
            ]
            rows = [
                row
                for row in raw_rows
                if _within_date_range(row.get("published_at", ""), date_from, date_to)
            ]
            collected.extend(rows)
        except Exception:
            try:
                raw_rows = [
                    _normalize_text_item(item)
                    for item in ddgs.text(query, max_results=per_query)
                ]
                rows = [
                    row
                    for row in raw_rows
                    if _within_date_range(row.get("published_at", ""), date_from, date_to)
                ]
                collected.extend(rows)
            except Exception:
                pass
            continue
    return _unique_rows(collected)


def search_ddg_news(
    user_query: str,
    regions: List[str],
    max_items: int,
    date_from: str | None = None,
    date_to: str | None = None,
) -> List[Dict[str, str]]:
    fast_mode = os.getenv("LATENCY_MODE", "fast").lower() == "fast"
    request_timeout_sec = int(os.getenv("DDG_REQUEST_TIMEOUT_SEC", "6" if fast_mode else "8"))
    overall_timeout_sec = int(os.getenv("DDG_OVERALL_TIMEOUT_SEC", "12" if fast_mode else "20"))

    rich_query = build_ddg_query(user_query, regions)
    region_clause = " ".join(regions) if regions else ""
    keyword_boost = " OR ".join(FMCG_KEYWORDS[6:] + FMCG_COMPANY_HINTS[5:])
    query_candidates = [
        rich_query,
        f"{user_query} fmcg deals investment merger acquisition global {region_clause}".strip(),
        f"{user_query} ({keyword_boost}) ({' OR '.join(DEAL_KEYWORDS[:5])})".strip(),
        user_query,
    ]
    if fast_mode:
        query_candidates = query_candidates[:2]
    timelimit = _to_timelimit(date_from, date_to)
    deadline = time.monotonic() + max(5, overall_timeout_sec)

    try:
        ddgs_client = DDGS(timeout=request_timeout_sec)
    except TypeError:
        ddgs_client = DDGS()

    with ddgs_client as ddgs:
        records = _collect_news(
            ddgs,
            query_candidates,
            max_items,
            timelimit,
            date_from,
            date_to,
            deadline,
        )
        ranked = sorted(records, key=_signal_score, reverse=True)
        strong = [row for row in ranked if _signal_score(row) > 0]
        if strong:
            return strong[:max_items]

        # Graceful fallback: use web text search if news endpoint has zero matches.
        records = _collect_text(
            ddgs,
            query_candidates,
            max_items,
            timelimit,
            date_from,
            date_to,
            deadline,
        )
        ranked = sorted(records, key=_signal_score, reverse=True)
        strong = [row for row in ranked if _signal_score(row) > 0]
        if strong:
            return strong[:max_items]

        # Last fallback: return best available rows even if weak signal.
        return ranked[:max_items]
