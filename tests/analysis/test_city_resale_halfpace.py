from datetime import date
from fractions import Fraction

from scripts.analysis.city_resale_halfpace import decisions, gaps, replay
from src.analysis.six_month.contracts import add_months


def test_best_case_is_relative_to_old_direction():
    for s in (-1, 1):
        gap, center = gaps(s, [1000] * 3)
        assert center == 1
        assert gap == 1 - s * 200 * (Fraction(2000 + s, 2000) ** 3 - 1)
        assert 0 < gap < center


def test_majority_excludes_target_and_rejects_tie():
    old = {"a": 2, "b": 2, "c": 2, "d": -2}
    ticks = dict.fromkeys(old, [1000] * 3)
    ticks["c"] = [1010] * 3
    c = decisions({"a": 1}, old, ticks)["a"]
    assert c["peers"] == 2 and c["behind"] == [1, 1]
    assert c["calls"]["A"] == -0.5 and c["calls"]["P"] == 1
    ticks["c"] = [1000] * 3
    assert decisions({"a": 1}, old, ticks)["a"]["calls"]["P"] == -0.5
    old["c"] = -2
    assert decisions({"a": 1}, old, ticks)["a"]["calls"]["P"] == 1


def test_gap_must_strictly_clear_and_cannot_reverse_a_new_sign():
    old = dict.fromkeys("abcd", -1)
    ticks = dict.fromkeys(old, [1000] * 3)
    v = decisions({"a": -1, "b": -0.9, "c": 1, "d": 0}, old, ticks)
    assert v["a"]["calls"]["D"] == -1
    assert v["b"]["calls"]["P"] == -0.9 and v["b"]["calls"]["D"] == 0.45
    assert set(v["c"]["calls"].values()) == {1}
    assert set(v["d"]["calls"].values()) == {0}


def test_only_first_three_months_and_unmodified_old_forecast():
    dates = [add_months(date(2019, 1, 1), j) for j in range(32)]
    cal = {
        d: (add_months(d, 1).replace(day=16), dict.fromkeys("abcd", 1000))
        for d in dates
    }
    seq: list[dict] = []
    for i, d in enumerate(dates[2:28]):
        t = add_months(d, 2).replace(day=12)
        cities = {
            k: {
                "forecast_pct": {"L": 2 if i == 19 else 1, "N": 1},
                "observed_pct": 99,
                "observed_sign": 1,
            }
            for k in "abcd"
        }
        seq.append(
            {
                "origin": str(t),
                "issued_on": str(t),
                "reference_month": str(d)[:7],
                "cities": cities,
            }
        )
    groups = {"joint": "ab", "market16": "cd"}
    result = replay(seq, groups, cal, 2)
    assert result[23]["old_origin_month"] is None
    assert result[24]["old_origin_month"] == seq[19]["origin"][:7]
    assert result[24]["cities"]["a"]["forecast_pct"]["P"] == -0.5
    seq[19]["cities"]["a"]["observed_pct"] = -99
    cal[dates[27]][1]["a"] = 1100
    assert replay(seq, groups, cal, 2)[24] == result[24]
