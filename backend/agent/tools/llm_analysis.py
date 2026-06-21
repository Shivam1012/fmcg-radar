from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Any, Dict, List, Tuple

try:
    from groq import Groq
except Exception:  # pragma: no cover
    Groq = None


VALID_DEAL_TYPES = {"M&A", "Investment", "Divestiture", "Partnership", "Restructuring"}


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _to_float(value: Any, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _brief(text: str, max_len: int = 280) -> str:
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


def _extract_json_payload(raw: str) -> Dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None

    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    first = text.find("{")
    last = text.rfind("}")
    if first == -1 or last == -1 or last <= first:
        return None

    try:
        parsed = json.loads(text[first : last + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _guess_deal_type(title: str, snippet: str) -> str:
    text = f"{title} {snippet}".lower()
    if any(k in text for k in ["acquire", "acquisition", "merger", "buyout", "takeover"]):
        return "M&A"
    if any(k in text for k in ["funding", "investment", "stake", "raise", "financing"]):
        return "Investment"
    if any(k in text for k in ["divest", "demerger", "spin", "carve-out", "sell unit"]):
        return "Divestiture"
    if any(k in text for k in ["partnership", "joint venture", "alliance"]):
        return "Partnership"
    if any(k in text for k in ["restructure", "split", "separation"]):
        return "Restructuring"
    return "Unknown"


def _within_recency(published_at: str | None, as_of: date, max_age_days: int) -> bool:
    d = _parse_iso_date(published_at)
    if d is None:
        return False
    age_days = (as_of - d).days
    return 0 <= age_days <= max_age_days


def _fallback_summary(rec: Dict[str, Any]) -> str:
    key_points = rec.get("key_points", []) or []
    if key_points:
        first = _brief(str(key_points[0]), 220)
        second = _brief(str(key_points[1]), 220) if len(key_points) > 1 else ""
        if second:
            return f"{first} {second}"
        return first

    snippet = _brief(str(rec.get("snippet", "")), 240)
    if snippet:
        return snippet
    return "Article mentions a potential consumer goods transaction with limited public detail."


def _build_heuristic_record(rec: Dict[str, Any], as_of: date, max_age_days: int) -> Dict[str, Any]:
    out = dict(rec)
    heur_rel = _to_float(out.get("fmcg_relevance_score"), 0.0)
    heur_cred = _to_float(out.get("credibility_score"), 0.0)
    deal_type = _guess_deal_type(out.get("title", ""), out.get("snippet", ""))
    recent = _within_recency(out.get("published_at"), as_of=as_of, max_age_days=max_age_days)
    is_deal = deal_type in VALID_DEAL_TYPES and heur_rel >= 0.55

    out["is_verified_deal"] = is_deal
    out["is_current_deal"] = recent
    out["deal_type"] = deal_type
    out["deal_status"] = "Reported"
    out["deal_event_date"] = out.get("published_at", "")
    out["deal_value"] = out.get("deal_value", "Undisclosed")
    out["companies_mentioned"] = out.get("companies_mentioned", [])

    out["llm_relevance_score"] = round(_clamp01(heur_rel), 3)
    out["llm_credibility_score"] = round(_clamp01(heur_cred), 3)
    out["llm_keep"] = bool(is_deal and recent)
    out["llm_deal_type"] = deal_type
    out["editorial_summary"] = _fallback_summary(out)
    out["editorial_why_it_matters"] = "The transaction may reshape category competition and channel economics in FMCG."
    out["editorial_primary_fact"] = _brief(str(out.get("snippet", "")), 180)
    out["verification_reason"] = "heuristic"

    final_rank = (0.55 * heur_rel) + (0.45 * heur_cred)
    out["final_rank_score"] = round(_clamp01(final_rank), 3)
    return out


def _apply_hard_filters(rows: List[Dict[str, Any]], as_of: date, max_age_days: int) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    stats = {
        "input": len(rows),
        "kept": 0,
        "dropped_not_deal": 0,
        "dropped_stale": 0,
        "dropped_unknown_type": 0,
    }
    out: List[Dict[str, Any]] = []
    for rec in rows:
        published_at = rec.get("deal_event_date") or rec.get("published_at")
        if not _within_recency(str(published_at), as_of=as_of, max_age_days=max_age_days):
            stats["dropped_stale"] += 1
            continue

        is_deal = bool(rec.get("is_verified_deal", False))
        if not is_deal:
            stats["dropped_not_deal"] += 1
            continue

        deal_type = str(rec.get("deal_type", rec.get("llm_deal_type", "Unknown"))).strip()
        if deal_type not in VALID_DEAL_TYPES:
            stats["dropped_unknown_type"] += 1
            continue

        rec["is_current_deal"] = True
        out.append(rec)

    stats["kept"] = len(out)
    return out, stats


def analyze_articles_with_llm(
    records: List[Dict[str, Any]],
    query: str,
    date_from: str | None,
    date_to: str | None,
    max_articles: int = 8,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    max_age_days = int(os.getenv("DEAL_MAX_AGE_DAYS", "365"))
    as_of = _parse_iso_date(date_to) or date.today()

    if not records:
        return records, {
            "llm_attempted": False,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": "no records",
        }

    base_rows = [_build_heuristic_record(rec, as_of=as_of, max_age_days=max_age_days) for rec in records]

    if not api_key or Groq is None:
        filtered, filter_stats = _apply_hard_filters(base_rows, as_of=as_of, max_age_days=max_age_days)
        reason = "missing GROQ_API_KEY" if not api_key else "groq package unavailable"
        return filtered, {
            "llm_attempted": False,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": reason,
            "filter_stats": filter_stats,
        }

    analyze_count = min(max_articles, len(records))
    payload: List[Dict[str, Any]] = []
    for idx, rec in enumerate(records[:analyze_count]):
        payload.append(
            {
                "index": idx,
                "title": rec.get("title", ""),
                "source": rec.get("source_domain", ""),
                "published_at": rec.get("published_at", ""),
                "url": rec.get("url", ""),
                "snippet": _brief(rec.get("snippet", ""), 320),
                "key_points": rec.get("key_points", [])[:4],
            }
        )

    system_prompt = (
        "You are a financial news verification analyst for FMCG M&A coverage. "
        "Decide whether each article is a real, current corporate transaction or capital action. "
        "Reject commentary, stale market stats, and non-deal items. Return JSON only."
    )
    user_prompt = (
        "Evaluate the candidate article list and extract normalized deal fields.\n"
        f"User query: {query}\n"
        f"Time period: {date_from or 'latest available'} to {date_to or as_of.isoformat()}\n"
        f"Maximum age for current context: {max_age_days} days\n\n"
        "Return JSON with this schema:\n"
        "{\n"
        '  "articles": [\n'
        "    {\n"
        '      "index": 0,\n'
        '      "is_real_deal": true,\n'
        '      "is_current": true,\n'
        '      "include": true,\n'
        '      "deal_type": "M&A|Investment|Divestiture|Partnership|Restructuring|Unknown",\n'
        '      "deal_status": "Pending|Announced|Completed|Reported|Unknown",\n'
        '      "event_date": "YYYY-MM-DD or empty",\n'
        '      "deal_value": "verbatim value or Undisclosed",\n'
        '      "companies": ["name1", "name2"],\n'
        '      "relevance_score": 0.0,\n'
        '      "credibility_score": 0.0,\n'
        '      "summary_2_4_sentences": "write 2-4 original sentences",\n'
        '      "why_it_matters": "one concise sentence",\n'
        '      "primary_fact": "single verifiable fact from article",\n'
        '      "reason": "short inclusion or rejection reason"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Rules:\n"
        "- include=true only for current, named transactions or corporate actions.\n"
        "- If stale or non-deal, set include=false with reason.\n"
        "- Keep prose factual and concise; no markdown.\n"
        "- Never invent values, dates, companies, or status.\n\n"
        f"Articles:\n{json.dumps(payload, ensure_ascii=True)}"
    )

    try:
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            temperature=0.1,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = (response.choices[0].message.content or "").strip()
        parsed = _extract_json_payload(content)
        if not parsed or not isinstance(parsed.get("articles"), list):
            filtered, filter_stats = _apply_hard_filters(base_rows, as_of=as_of, max_age_days=max_age_days)
            return filtered, {
                "llm_attempted": True,
                "llm_used": False,
                "provider": "groq",
                "model": model,
                "reason": "invalid JSON response",
                "filter_stats": filter_stats,
            }

        by_index: Dict[int, Dict[str, Any]] = {}
        for row in parsed.get("articles", []):
            if not isinstance(row, dict):
                continue
            idx = row.get("index")
            if isinstance(idx, int):
                by_index[idx] = row

        updated: List[Dict[str, Any]] = []
        analyzed_count = 0
        for idx, base in enumerate(base_rows):
            out = dict(base)
            llm_row = by_index.get(idx)
            if llm_row:
                analyzed_count += 1
                llm_rel = _clamp01(_to_float(llm_row.get("relevance_score"), out.get("llm_relevance_score", 0.0)))
                llm_cred = _clamp01(_to_float(llm_row.get("credibility_score"), out.get("llm_credibility_score", 0.0)))

                out["is_verified_deal"] = bool(llm_row.get("is_real_deal", out.get("is_verified_deal", False)))
                out["is_current_deal"] = bool(llm_row.get("is_current", out.get("is_current_deal", False)))
                out["llm_keep"] = bool(llm_row.get("include", False))

                deal_type = str(llm_row.get("deal_type", out.get("deal_type", "Unknown"))).strip()
                out["deal_type"] = deal_type
                out["llm_deal_type"] = deal_type
                out["deal_status"] = _brief(str(llm_row.get("deal_status", "Reported")), 24)
                out["deal_event_date"] = str(llm_row.get("event_date", out.get("published_at", ""))).strip()
                out["deal_value"] = _brief(str(llm_row.get("deal_value", "Undisclosed")), 48)
                companies = llm_row.get("companies", [])
                out["companies_mentioned"] = companies if isinstance(companies, list) else out.get("companies_mentioned", [])

                out["llm_relevance_score"] = round(llm_rel, 3)
                out["llm_credibility_score"] = round(llm_cred, 3)

                out["editorial_summary"] = _brief(str(llm_row.get("summary_2_4_sentences", out.get("editorial_summary", ""))), 700)
                out["editorial_why_it_matters"] = _brief(str(llm_row.get("why_it_matters", out.get("editorial_why_it_matters", ""))), 220)
                out["editorial_primary_fact"] = _brief(str(llm_row.get("primary_fact", out.get("editorial_primary_fact", ""))), 240)
                out["verification_reason"] = _brief(str(llm_row.get("reason", "llm_verified")), 180)

            final_rank = (
                0.2 * _to_float(out.get("fmcg_relevance_score"), 0.0)
                + 0.15 * _to_float(out.get("credibility_score"), 0.0)
                + 0.35 * _to_float(out.get("llm_relevance_score"), 0.0)
                + 0.3 * _to_float(out.get("llm_credibility_score"), 0.0)
            )
            out["final_rank_score"] = round(_clamp01(final_rank), 3)
            updated.append(out)

        verified_rows, filter_stats = _apply_hard_filters(updated, as_of=as_of, max_age_days=max_age_days)
        verified_rows = sorted(verified_rows, key=lambda r: r.get("final_rank_score", 0.0), reverse=True)

        return verified_rows, {
            "llm_attempted": True,
            "llm_used": True,
            "provider": "groq",
            "model": model,
            "reason": "success",
            "requested": analyze_count,
            "analyzed": analyzed_count,
            "filter_stats": filter_stats,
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

        filtered, filter_stats = _apply_hard_filters(base_rows, as_of=as_of, max_age_days=max_age_days)
        return filtered, {
            "llm_attempted": True,
            "llm_used": False,
            "provider": "groq",
            "model": model,
            "reason": reason,
            "error": error_message[:200],
            "filter_stats": filter_stats,
        }
