from backend.agent.tools.relevance import score_relevance


def test_relevance_high_for_fmcg_deal_text():
    rec = {
        "title": "Major food company announces acquisition",
        "snippet": "The FMCG player acquired a beverage brand in a strategic deal.",
    }
    assert score_relevance(rec) >= 0.65


def test_relevance_low_for_irrelevant_text():
    rec = {
        "title": "Sports match update",
        "snippet": "Team won the final game after extra time.",
    }
    assert score_relevance(rec) < 0.65
