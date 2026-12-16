import pytest

from scripts.analysis.city_resale_dissentexit import candidates, decide, snapshot, upper


def test_exclude_self_in_both_months_and_require_unchanged_anchors():
    pools = [set("abcde"), set("fgh")]
    calls = dict.fromkeys("abcdefgh", (-1, -1))
    calls["a"] = (1, 1)
    calls["b"] = (1, -0.5)
    prev = snapshot(calls, pools)
    assert prev["up"] == {"a"}
    calls["a"] = (-1, -1)
    now = snapshot(calls, pools)
    assert candidates([prev], now) == {"a": {"persistent": False, "survivors": 1}}
    assert not candidates([prev, now], now)
    calls["c"] = (0, 0)
    assert not candidates([prev], snapshot(calls, pools))
    del calls["b"]
    with pytest.raises(ValueError, match="incomplete"):
        snapshot(calls, pools)


def test_streak_does_not_count_an_interruption_or_future_reentry():
    a = {"bulls": {"x"}, "up": {"x"}, "down": set()}
    b = {"bulls": set(), "up": set(), "down": {"x"}}
    assert not candidates([a, b, a], b)["x"]["persistent"]
    z = candidates([a, a, a], b)["x"]
    assert decide([1001, 1001, 1000], z)["actions"] == "PBC"
    assert decide([1001, 1000, 1000], z)["actions"] == "B"
    assert decide([1001, 1001, 1000], dict(z, survivors=1))["actions"] == "PBCD"


def test_ceiling_keeps_equal_compounds_together():
    a = {"ticks": [1000, 1010, 1001], "net": 1}
    b = {"ticks": [1010, 1000, 1001], "net": -1}
    assert upper([a, b]) == {"levels": 1, "best_net": 0}
