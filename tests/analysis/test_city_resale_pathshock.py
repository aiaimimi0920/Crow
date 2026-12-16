from datetime import date

import pytest

from scripts.analysis.city_resale_pathshock import decision, paired, predict, shock


def test_strict_surprise_and_isolated_current_row():
    flat = [0] * 26
    new = [3] * 25 + [-1]
    assert shock(flat, new) == {"e": -4, "s": 0, "raw": -1}
    now = {"raw": -3, "e": -2, "s": 1}
    past = {"raw": -1, "e": -2, "s": 2}
    assert decision(1.2, now, past)["actions"] == "B"
    assert decision(1, now, past)["actions"] == "PB"
    assert decision(-1, now, past)["actions"] == "D"
    assert decision(0, now, past)["actions"] == ""


def test_contrast_uses_only_matched_calls_and_nonflat_pair():
    def row(a, e):
        x = {"raw": -1, "e": e, "s": 1}
        return decision(a, x, x)

    data = {"x": row(1.1, -2), "y": row(1, -1), "z": row(1.21, -4), "w": row(-1.1, -3)}
    labels = {"x": -1, "y": 1, "z": 1, "w": 1}
    assert paired(data, labels) == [[1, 0.5, 1, 0]]
    assert not paired(data, dict(labels, x=0))


def test_unreleased_current_table_rejected():
    from src.analysis.six_month.contracts import add_months

    m = date(2020, 1, 1)
    days = [add_months(m, j) for j in range(-26, 1)]
    cal = {d: (add_months(d, 1), {"a": 1000}) for d in days}
    book = {
        d: {"public_by_day": str(t), "ticks": {"a": [1000]}}
        for d, (t, _) in cal.items()
    }
    with pytest.raises(ValueError, match="unavailable"):
        predict({"a": 1}, book, cal, m, "2020-01-31")
    assert predict({"a": 1}, book, cal, m, "2020-02-01")["a"]["actions"] == ""
