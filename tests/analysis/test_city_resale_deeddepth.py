from itertools import product

from scripts.analysis.city_resale_deeddepth import allocation, events, exact, forecast


def test_exact_ties_and_no_replacement_shortfall():
    options = [[-3, 0, 1, 1], [1, 1, -1], [2, 2, 0], [4]]
    sums = list(map(sum, product(*options)))
    for n in range(-2, 9):
        assert allocation(options, n) == {
            "at_most": sum(x <= n for x in sums),
            "total": len(sums),
        }
    assert allocation([[1], []], 1) is None


def test_only_change_one_channel_per_call():
    assert forecast(0) == dict.fromkeys("APBD", 0)
    assert forecast(-2) == {"A": -2, "P": -3, "B": -2, "D": -3}
    assert forecast(2) == {"A": 2, "P": -1, "B": -1, "D": 2}
    assert exact({"forecast_pct": {"A": -2}, "observed_pct": -2.5}) == 0
    assert exact({"forecast_pct": {"A": 1}, "observed_pct": -1}) == -3 * 10**20


def test_second_panel():
    rows = events({"sources": {}}, [])
    assert len({r["city"] for r in rows}) == 8
    assert len({r["sha256"] for r in rows}) == 8
    assert sum(r["kind"] == "open" for r in rows) == 7
