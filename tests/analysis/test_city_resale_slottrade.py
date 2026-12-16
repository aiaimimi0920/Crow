from fractions import Fraction
from itertools import permutations, product

from scripts.analysis.city_resale_slottrade import budget, quota, trade


def cell(f, y):
    return {"forecast_sign": {"L": f}, "observed_sign": y}


def test_quota_matches_all_small_assignments_including_flats():
    for truth in product((-1, 0, 1), repeat=4):
        for fs in ((-1, -1, 1, 1), (-1, 1, 0, 0), (-1, -1, -1, -1), (0, 0, 0, 0)):
            base = sum(x == y for x, y in zip(fs, truth, strict=True))
            _, expected, best, single = quota(
                [cell(x, y) for x, y in zip(fs, truth, strict=True)]
            )
            choices = [
                (
                    sum(x == y for x, y in zip(a, truth, strict=True)) - base,
                    sum(x != v for x, v in zip(a, fs, strict=True)),
                )
                for a in set(permutations(fs))
                if all(bool(x) == bool(v) for x, v in zip(a, fs, strict=True))
            ]
            assert max(v for v, n in choices) == best
            assert max(v for v, n in choices if n <= 2) == single
            assert Fraction(sum(v for v, n in choices), len(choices)) == expected


def test_exchange_preserves_local_magnitudes_and_count():
    data = {
        "a": {"l": -3, "ticks": [1002] * 3, "year": 990},
        "b": {"l": 2, "ticks": [999] * 3, "year": 988},
        "c": {"l": 0, "ticks": [1010] * 3, "year": 999},
    }
    plans, p = trade(data)
    assert p["arms"] == "PXQYD"
    assert [v["P"] for v in plans.values()] == [3, -2, 0]
    data["b"]["year"] = 989
    assert trade(data)[1]["arms"] == "XQD"
    data["d"] = data["a"]
    assert trade(data)[1] is None


def test_strict_quarter_and_flat_month():
    data: dict[str, dict] = {
        "a": {"l": -1, "ticks": [999, 1000, 1001], "year": 1100},
        "b": {"l": 1, "ticks": [1000, 999, 999], "year": 1000},
    }
    assert trade(data)[1]["arms"] == "XYD"
    data["a"]["ticks"][-1] = 1000
    assert trade(data)[1] is None


def test_no_bull_month_cannot_be_fixed_by_a_swap():
    seq = [{"origin": "2021-01-12", "cities": {"a": cell(-1, 1), "b": cell(-1, -1)}}]
    q = budget(seq)
    assert q["misses_no_bull"] == 1 and q["best"]["possible"] == 0
