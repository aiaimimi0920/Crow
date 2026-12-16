"""Peers must not depend on target outcomes or stand in for missing events."""

from scripts.analysis.city_resale_crest import YEAR
from scripts.analysis.city_resale_twins import match, profile


def test_equal_distance_and_policy_exclusions():
    def row(step, n=1, marked=False):
        return profile(
            n, [1000 + step] + [1000] * 11, 0, {"sign": 1} if marked else None, None
        )

    samples = {
        "target": row(3),
        "C": row(2),
        "B": row(4),
        "E": row(6),
        "D": row(7),
        "wrong": row(-3, -1),
        "known": row(3, marked=True),
    }
    assert match(samples, "target", strict=True) == ["B", "C", "E"]


def test_broad_peer_is_not_strict_and_ties_are_excluded():
    data = {
        k: profile(1, [1000 + step] + [1000] * 11, YEAR // 100, None, None)
        for k, step in (("x", 20), ("y", 10), ("z", 0))
    }
    assert match(data, "x", strict=True) == []
    assert match(data, "x", strict=False) == ["y"]


def test_news_is_not_an_effective_date():
    event = {"sign": -1, "effective": None}
    p = profile(1, [1020] + [1000] * 11, 0, event, None)["p"]
    assert p["B"] == p["A"] == p["D"] == -0.5
    assert p["L"] == p["S"] == 1
    assert profile(1, None, None, event, None)["p"]["B"] == 1


def test_full_panel_peer_survives_city_subset_scoring():
    from scripts.analysis.city_resale_twins import audit, score_matches

    c = {
        "policy": {"id": "a", "sign": -1, "effective": None},
        "forecast_sign": {"B": -1, "N": 1},
        "observed_sign": -1,
        "forecast_pct": {"B": -0.5, "N": 1},
        "observed_pct": -1,
        "matches": {"strict": ["b"], "broad": ["b"]},
    }
    score_matches({"a": c, "b": {"forecast_sign": {"N": 1}, "observed_sign": 1}})
    report = audit([{"origin": "2017-01-12", "cities": {"a": c}}])
    assert report["strict"] == {"n": 1, "actual": 1, "control": -1}
