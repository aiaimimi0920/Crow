from datetime import date

import pytest

from scripts.analysis.city_resale_yearspread import (
    above,
    band,
    cell,
    choose,
    combine,
    comparison,
    evidence,
    panel,
)
from scripts.analysis.city_resale_yearspread_source import SOURCE, annual, middle
from src.analysis.six_month.__main__ import ROOT


def test_new_source_and_historical_coverage():
    raw = (ROOT / SOURCE).read_bytes()
    book = annual(raw)
    assert len(book) == 19
    assert all(len(v) == 48 for _, v in book.values())
    with pytest.raises(ValueError, match="vintage"):
        annual(raw.replace(b"2011-06", b"2011-05", 1))


def test_wrong_sibling_columns_do_not_match():
    with pytest.raises(ValueError, match="unmatched"):
        middle(
            [["北京", "100", "99", "100"] * 2], False, {"北京": 1001}, {"北京": 1000}
        )


def test_touching_uncertainty_is_not_leading():
    a, b = band(999, 1010, [1001] * 3), band(1000, 970, [1002] * 3)
    assert above(a[0], b[0]) == above(a[2], b[2]) == 0
    assert above(b[1], a[1]) == 1


def test_both_comparisons_require_same_opponents():
    p = {
        "me": band(980, 980, [1002] * 3),
        "both": band(990, 980, [1006] * 3),
        "level": band(1010, 1030, [1006] * 3),
        "speed": band(950, 920, [1006] * 3),
    }
    z = evidence(p, "me", 1)
    assert z == {"others": 3, "widening": 1, "quarter": 2, "opposed": True}
    assert choose(z, 1) == "CD"
    del p["speed"]
    assert choose(evidence(p, "me", 1), 1) == "CD"
    del p["level"]
    assert choose(evidence(p, "me", 1), 1) == "PACD"


def test_mirror_and_zero():
    p = {"me": band(1020, 970, [998] * 3), "other": band(1014, 1012, [999] * 3)}
    assert choose(evidence(p, "me", -1), -1) == "B"
    assert cell(p, "me", {"J": -2})["forecast_pct"]["B"] == 1
    assert set(cell(p, "me", {"J": 0})["forecast_pct"].values()) == {0}
    assert choose(evidence(p, "me", 1), 1) == ""


def test_partial_pool_is_not_a_smaller_pool():
    ms = [date(2013, i, 1) for i in range(1, 4)]
    d = date(2013, 4, 12)
    prev = date(2012, 12, 1)
    book = {
        prev: (date(2013, 1, 18), {"a": 990}),
        ms[-1]: (date(2013, 4, 18), {"a": 1000, "b": 1001}),
    }
    cal = {m: (d, {"a": 1002, "b": 1004}) for m in ms}
    assert panel(book, cal, ms, ["a", "b"], d) == {}
    with pytest.raises(ValueError, match="future"):
        panel(book, cal, ms, ["a"], d)
    with pytest.raises(ValueError, match="unmatched"):
        combine({ms[-1]: book[ms[-1]]}, [], cal)


def test_same_month_expectation_includes_all_local_candidates():
    p = {
        "a": band(980, 990, [1002] * 3),
        "b": band(986, 976, [1005] * 3),
        "c": band(1010, 1000, [1008] * 3),
    }
    cs = {
        k: {**cell(p, k, {"J": 2}), "observed_pct": y, "observed_sign": y}
        for k, y in zip("abc", (-1, 1, 1), strict=True)
    }
    z = comparison([{"origin": "2019-01-12", "cities": cs}], "abc")
    assert z["random_net"] == 0 and z["subsets"]["PD"]["net"] == 1
