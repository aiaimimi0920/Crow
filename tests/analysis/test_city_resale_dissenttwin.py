import pytest

from scripts.analysis.city_resale_dissenttwin import cell, starts, summarize
from scripts.analysis.run_city_resale_dissenttwin import comparison


def test_common_months_exclude_primary_only_issues_and_overlap():
    early = [{"origin": "2011-10-12"}] * 19
    common = [{"origin": "2013-05-12"}, {"origin": "2023-04-12"}]
    assert comparison(early + common, False) == common[:1]
    assert comparison(early + common, True) == early + common[:1]


def test_leading_truncation_and_exact_quarter():
    dates = [f"2014-0{i}-12" for i in range(1, 6)]
    supports = [{"x"}] * 5
    assert starts(dates, supports, "x") is None
    supports[0] = set()
    assert starts(dates, supports, "x") is None
    assert starts(dates[:-1], supports[:-1], "x") == "2014-02"
    assert starts(dates, supports, "y") is None


def test_substitute_only_the_target_and_keep_nonbulls():
    def row(l, t):
        c = {
            "forecast_pct": {"N": 1, "L": l, "J": l, "A": l},
            "observed_pct": -2,
            "observed_sign": -1,
        }
        return cell(c, dict(c, forecast_pct={"N": 1, "L": l, "T": t}), "2021-07")

    w = {"cities": {"a": row(-1, 1), "b": row(1, 2), "c": row(-1, -1)}}
    z = summarize([w], "abc")
    assert z["parts"] == {"L": [0, 0], "T": [1, 1], "LT": [1, 1], "neither": [1, 0]}
    assert z["early"] == 3 and z["T"]["net"] == 2 and z["L"]["net"] == 1


def test_refuse_different_market_truth():
    c = {
        "observed_pct": 1,
        "observed_sign": 1,
        "forecast_pct": dict.fromkeys("NLJAT", 1),
    }
    with pytest.raises(ValueError, match="unmatched"):
        cell(c, dict(c, observed_pct=-2), None)
