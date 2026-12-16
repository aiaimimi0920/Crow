from scripts.analysis.run_city_contract_crossing import signals


def test_positive_turn_is_strict_and_requires_separate_volume() -> None:
    v = [[90, 100, 60], [110, 125, 61]]
    loan = {"state": "usable", "before": [-5, -1], "after": [1, 4], "complete": False}
    out = signals(loan, v, None)
    assert out["B"] and out["M"] and not out["direct"] and not out["complete"]
    assert not signals({**loan, "before": [-5, 0]}, v, v)["B"]
    assert not signals({**loan, "after": [0, 4]}, v, v)["B"]
    assert not signals({"state": "scope"}, v, v)["B"]
    absent = signals(loan, None, None)
    assert absent["credit"] and not absent["B"] and not absent["matched_credit"]
    falling = signals(loan, v[::-1], v[::-1])
    assert falling["matched_credit"] and not falling["B"]
