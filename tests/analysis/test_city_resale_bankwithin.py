"""Regression for pair eligibility, the stale rank control and outcome contrasts."""

from scripts.analysis.city_resale_bankwithin import compare, pairs, shifts


def quotes(**scores):
    return {"votes": {k: [[3, 3, 3], [v, 0, 0]] for k, v in scores.items()}}


def test_same_direction_both_clocks():
    calls = {"a": -1, "b": -1, "c": 1, "d": 0, "e": -1}
    now = quotes(a=1, b=2, c=4, d=5, e=5)
    assert pairs(calls, now, None) == []
    assert pairs(calls, now, quotes(a=1, b=1, c=4, d=5)) == []
    assert pairs(calls, now, quotes(a=2, b=-1, c=4, d=5)) == [("a", "b", -1, 1)]


def test_rank_scale():
    rec = shifts([("i", "j", 1, -1), ("j", "k", 1, 1)])
    assert rec["j"] == {"n": 2, "local": 0, "overall": 0.6}
    assert rec["i"]["local"] == -rec["k"]["local"] == 0.6


def test_changed_rank_only():
    cities = {
        k: {
            "forecast_pct": {"A": -1},
            "observed_pct": y,
            "observed_sign": int(y > 0) * 2 - 1,
        }
        for k, y in zip("ijk", (1, -2, -3), strict=True)
    }
    w = {"pairs": [("i", "j", 1, -1), ("j", "k", 1, 1)], "cities": cities}
    v = compare(w)
    assert v["n"] == 2 and v["flips"] == 1
    assert v["current"] == [2, 2, 1] and v["old"] == [-1, -1, -1]
    assert v["difference"] == [3, 3, 2]
    assert compare(w, "i")["difference"] == [0, 0, 0]
    assert compare(w, "j")["difference"] is None
