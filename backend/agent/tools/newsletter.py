from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import os
from typing import Any, Dict, List, Tuple

try:
    from groq import Groq
except Exception:  # pragma: no cover
    Groq = None


def _brief(text: str, max_len: int = 300) -> str:
    t = " ".join((text or "").split())
    if len(t) <= max_len:
        return t
    return t[: max_len - 3].rstrip() + "..."


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _week_label(date_from: str | None, date_to: str | None) -> str:
    end_date = _parse_iso_date(date_to) or date.today()
    start_date = _parse_iso_date(date_from) or (end_date - timedelta(days=6))
    if start_date.year == end_date.year and start_date.month == end_date.month:
        return f"Week of {start_date.strftime('%B')} {start_date.day}-{end_date.day}, {end_date.year}"
    if start_date.year == end_date.year:
        return (
            f"Week of {start_date.strftime('%B')} {start_date.day} - "
            f"{end_date.strftime('%B')} {end_date.day}, {end_date.year}"
        )
    return (
        f"Week of {start_date.strftime('%B')} {start_date.day}, {start_date.year} - "
        f"{end_date.strftime('%B')} {end_date.day}, {end_date.year}"
    )


def _section_bucket(rec: Dict[str, Any]) -> str:
    text = (
        f"{rec.get('title', '')} "
        f"{rec.get('snippet', '')} "
        f"{rec.get('deal_type', '')}"
    ).lower()
    if any(term in text for term in ["spin", "split", "demerger", "divest", "restructur", "carve"]):
        return "portfolio"
    return "brand"


def _render_deal_markdown(rec: Dict[str, Any], source_tag: str) -> List[str]:
    title = rec.get("title", "Untitled")
    summary = rec.get("editorial_summary") or _brief(rec.get("snippet", ""), 650)
    why = rec.get("editorial_why_it_matters") or "Strategic implications for FMCG category positioning and capital allocation."
    primary_fact = rec.get("editorial_primary_fact") or _brief(rec.get("snippet", ""), 280)
    deal_type = rec.get("deal_type", "Other")
    status = rec.get("deal_status", "Reported")
    value = rec.get("deal_value", "Undisclosed")
    published_at = rec.get("published_at", "n/a")
    source_domain = rec.get("source_domain", "unknown")
    companies = rec.get("companies_mentioned", []) or []
    companies_line = ", ".join(str(c) for c in companies[:6]) if companies else "Not explicitly listed"
    verification_reason = _brief(str(rec.get("verification_reason", "llm_verified")), 180)
    key_points = rec.get("key_points", []) or []
    key_points_text = " | ".join(_brief(str(point), 140) for point in key_points[:3])

    lines = [
        f"### {title} {source_tag}",
        f"{summary}",
        f"- Why it matters: {why}",
        f"- Primary fact: {primary_fact}",
        f"- Companies mentioned: {companies_line}",
        f"- Type/Status/Value: {deal_type} / {status} / {value}",
        f"- Money involved: {value}",
        f"- Verification note: {verification_reason}",
        f"- Reported on/Source: {published_at} / {source_domain}",
        f"- Source reference: {source_tag}",
    ]
    if key_points_text:
        lines.append(f"- Supporting points: {key_points_text}")
    lines.append("")
    return lines


def _groq_refine_newsletter(
    base_markdown: str,
    query: str,
    week_line: str,
    time_period: str,
    one_page_mode: bool,
) -> Tuple[str, Dict[str, Any]]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    if not api_key or Groq is None:
        reason = "missing GROQ_API_KEY" if not api_key else "groq package unavailable"
        return base_markdown, {
            "llm_attempted": False,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": reason,
        }

    try:
        client = Groq(api_key=api_key)
        system_prompt = (
            "You are a financial newsletter editor for FMCG M&A. "
            "Rewrite into clean, human prose while preserving all provided facts. "
            "Never copy snippets verbatim. Never invent facts, dates, values, companies, or links. "
            "Output markdown only."
        )
        user_prompt = (
            "Polish the draft using these strict rules:\n"
            "1) Keep this exact section order:\n"
            "   - # FMCG DealWatch Brief\n"
            "   - Week line + Time Period line\n"
            "   - ## Executive Summary\n"
            "   - ## 01 Headline Deal\n"
            "   - ## 02 Portfolio Reshuffles\n"
            "   - ## 03 Brand and Category Bets\n"
            "   - ## 04 Capital and Strategy Watch\n"
            "   - ## Source Appendix\n"
            "2) For each deal, write 4-6 original sentences in natural prose.\n"
            "3) Do not include raw URLs inside deal body paragraphs.\n"
            "4) Each deal heading must include its citation tag [Sx], and keep Source reference: [Sx] in body with full links only in Source Appendix.\n"
            "5) Remove generic metadata bullets and repetitive phrasing.\n"
            "6) If fewer than 3 genuine deals exist, state that explicitly in Executive Summary.\n"
            "7) Preserve all monetary facts exactly as provided; never remove value mentions.\n"
            f"8) Target length: {'420-700' if one_page_mode else '900-1500'} words.\n\n"
            f"Query: {query}\n"
            f"Required week line: {week_line}\n"
            f"Required time period: {time_period}\n\n"
            "Draft:\n"
            f"{base_markdown}"
        )
        response = client.chat.completions.create(
            model=model,
            temperature=0.1,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = (response.choices[0].message.content or "").strip()
        if content:
            return content, {
                "llm_attempted": True,
                "llm_used": True,
                "provider": "groq",
                "model": model,
                "reason": "success",
                "prompt_chars": len(system_prompt) + len(user_prompt),
            }
        return base_markdown, {
            "llm_attempted": True,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": "empty completion",
        }
    except Exception as exc:
        error_message = str(exc)
        reason = "request failed"
        if "401" in error_message or "unauthorized" in error_message.lower():
            reason = "unauthorized: invalid GROQ_API_KEY"
        elif "403" in error_message or "forbidden" in error_message.lower():
            reason = "forbidden: key lacks permissions"
        elif "429" in error_message or "rate" in error_message.lower():
            reason = "rate limited"
        return base_markdown, {
            "llm_attempted": True,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": reason,
            "error": error_message[:200],
        }


def build_newsletter(
    records: List[Dict], query: str, date_from: str | None, date_to: str | None
) -> Tuple[str, Dict[str, Any]]:
    effective_to = date_to or date.today().isoformat()
    range_line = f"{date_from or 'latest available'} to {effective_to}"
    week_line = _week_label(date_from, date_to)

    if not records:
        empty_text = (
            "# FMCG DealWatch Brief\n\n"
            f"**{week_line}**\n"
            f"**Time Period:** {range_line}\n\n"
            "No verified, current FMCG transaction items were found for this period."
        )
        return (
            empty_text,
            {
                "llm_attempted": False,
                "llm_used": False,
                "provider": "groq",
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "reason": "no selected records",
            },
        )

    one_page_mode = os.getenv("NEWSLETTER_ONE_PAGE_MODE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    max_deals_default = 6 if one_page_mode else 12
    max_deals = max(2, int(os.getenv("NEWSLETTER_MAX_DEALS", str(max_deals_default))))

    top = sorted(records, key=lambda r: r.get("final_rank_score", 0.0), reverse=True)[:max_deals]
    sources = Counter(r.get("source_domain", "unknown") for r in top)

    headline = top[0]
    rest = top[1:]
    portfolio = [r for r in rest if _section_bucket(r) == "portfolio"][:4]
    brand_bets = [r for r in rest if _section_bucket(r) == "brand"][:6]
    if not portfolio and rest:
        portfolio = rest[:1]
    if not brand_bets and len(rest) > len(portfolio):
        brand_bets = rest[len(portfolio) : len(portfolio) + 1]

    used_ids = {
        headline.get("url", "") + headline.get("title", ""),
        *{r.get("url", "") + r.get("title", "") for r in portfolio},
        *{r.get("url", "") + r.get("title", "") for r in brand_bets},
    }
    additional_deals = [
        r for r in top if (r.get("url", "") + r.get("title", "")) not in used_ids
    ]

    source_map: Dict[str, str] = {}
    source_rows: List[str] = []
    for idx, rec in enumerate(top, start=1):
        source_tag = f"[S{idx}]"
        source_map[rec.get("url", "") + rec.get("title", "")] = source_tag
        source_rows.append(
            f"- {source_tag} {rec.get('source_domain', 'unknown')} | {rec.get('published_at', 'n/a')} | {rec.get('url', '')}"
        )

    lines = [
        "# FMCG DealWatch Brief",
        "",
        f"**{week_line}**",
        f"**Time Period:** {range_line}",
        "",
        "## Executive Summary",
        f"- Verified current transactions included: {len(top)} (from {len(records)} verified candidates).",
        f"- Leading sources: {', '.join([f'{k} ({v})' for k, v in sources.most_common(3)])}.",
        "- Brief prioritizes named corporate actions and excludes stale/non-deal content.",
        "",
        "## 01 Headline Deal",
    ]

    if len(top) < 3:
        lines.insert(8, "- Fewer than 3 genuine deals were verified for this period; report is intentionally not padded.")

    lines.extend(_render_deal_markdown(headline, source_map.get(headline.get("url", "") + headline.get("title", ""), "[S?]")))

    lines.append("## 02 Portfolio Reshuffles")
    if portfolio:
        for rec in portfolio:
            tag = source_map.get(rec.get("url", "") + rec.get("title", ""), "[S?]")
            lines.extend(_render_deal_markdown(rec, tag))
    else:
        lines.append("No portfolio restructuring deal met inclusion thresholds this week.")
        lines.append("")

    lines.append("## 03 Brand and Category Bets")
    if brand_bets:
        for rec in brand_bets:
            tag = source_map.get(rec.get("url", "") + rec.get("title", ""), "[S?]")
            lines.extend(_render_deal_markdown(rec, tag))
    else:
        lines.append("No additional brand or category expansion actions qualified this period.")
        lines.append("")

    lines.extend(
        [
            "## 04 Capital and Strategy Watch",
            "Capital deployment is concentrated in higher-conviction transactions rather than broad deal volume, with strategy shifts clustered in portfolio and category priorities.",
            "",
            "### Additional Verified Deals",
        ]
    )

    if additional_deals:
        for rec in additional_deals:
            tag = source_map.get(rec.get("url", "") + rec.get("title", ""), "[S?]")
            lines.extend(_render_deal_markdown(rec, tag))
    else:
        lines.append("No additional verified deals beyond the lead sections this week.")
        lines.append("")

    lines.extend(
        [
            "## Source Appendix",
            *source_rows,
        ]
    )

    base_markdown = "\n".join(lines)
    return _groq_refine_newsletter(
        base_markdown=base_markdown,
        query=query,
        week_line=week_line,
        time_period=range_line,
        one_page_mode=one_page_mode,
    )
