from __future__ import annotations

from typing import Dict, List

FMCG_TERMS = {
    "fmcg",
    "consumer goods",
    "food",
    "beverage",
    "personal care",
    "household",
    "packaged goods",
    "grocery",
}

DEAL_TERMS = {
    "acquisition",
    "acquire",
    "merger",
    "investment",
    "invest",
    "funding",
    "stake",
    "buyout",
    "deal",
}

NEGATIVE_TERMS = {
    "wealth management",
    "ria",
    "asset management",
    "private bank",
    "brokerage",
    "retirement plan",
}


def _contains_any(text: str, terms: set[str]) -> int:
    t = text.lower()
    return sum(1 for term in terms if term in t)


def score_relevance(record: Dict) -> float:
    text = f"{record.get('title', '')} {record.get('snippet', '')}".strip()
    fmcg_hits = _contains_any(text, FMCG_TERMS)
    deal_hits = _contains_any(text, DEAL_TERMS)
    negative_hits = _contains_any(text, NEGATIVE_TERMS)

    # If no FMCG signal exists, cap score low to avoid off-domain deal articles.
    if fmcg_hits == 0:
        weak_score = min(0.45, 0.05 * deal_hits)
        weak_score = max(0.0, weak_score - (0.1 * negative_hits))
        return round(weak_score, 3)

    rule_component = min(0.5, 0.08 * fmcg_hits + 0.08 * deal_hits)
    confidence_component = 0.0
    if fmcg_hits > 0 and deal_hits > 0:
        confidence_component = 0.5
    elif fmcg_hits > 0 or deal_hits > 0:
        confidence_component = 0.2

    score = min(1.0, rule_component + confidence_component)
    if negative_hits > 0:
        score = max(0.0, score - (0.1 * negative_hits))

    return round(score, 3)


def filter_relevant(records: List[Dict], threshold: float = 0.65) -> List[Dict]:
    output: List[Dict] = []
    for rec in records:
        score = score_relevance(rec)
        rec["fmcg_relevance_score"] = score
        if score >= threshold:
            output.append(rec)
    return output
