from itertools import product

from scripts.analysis.city_resale_ignored import audit, forecast, support


def test_worst_deletion_matches_enumeration():
    def gain(pool):
        a = [y for x, y in pool if x == -1]
        b = [y for x, y in pool if x == 1]
        return a.count(1) * len(b) > b.count(-1) * len(a)

    for votes in product([(-1, 1), (-1, 0), (1, 1), (1, -1), (0, -1)], repeat=5):
        d = support(votes, 1)
        assert d["R"] == (
            gain(votes)
            and all(gain(votes[:i] + votes[i + 1 :]) for i in range(len(votes)))
        )
        assert d == support([(-a, -b) for a, b in votes], -1)


def test_different_denominators_and_ties():
    q = support([(-1, 1)] * 2 + [(1, -1)] * 2 + [(1, 1)] * 5, 1)
    assert q["B"] and not q["A"]
    assert not support([(1, 1)] * 5, 1)["B"]
    assert not support([], 1)["R"]


def test_only_ignored_switches_can_change():
    v = support([(-1, 1)] * 2 + [(1, 1)] * 2, 1)
    assert forecast(-1, 1, v, v, v)["B"] == 0.5
    assert forecast(1, 1, v, v, v)["B"] == 1
    assert forecast(0, 1, v, v, v)["B"] == 0


def test_matched_needs_two_groups_on_same_side():
    def c(n, s):
        return {
            "forecast_pct": {"N": n, "B": s},
            "forecast_sign": {"N": n, "B": s},
            "observed_sign": 1,
            "observed_pct": 1,
            "side": s,
            "early": True,
            "confirmed": True,
        }

    g = audit(
        [{"origin": "2019-01", "cities": {"a": c(1, 1), "b": c(1, -1), "c": c(-1, 1)}}]
    )
    assert g["matched"]["ignored"]["n"] == 1 and g["breaks"]["ignored"]["n"] == 2
