import pytest

from scripts.analysis.run_city_review_reentry import decide, schedule


def sample(levels, prices, policy="both"):
    ws = [
        {"origin": str(i), "cities": {"A": {"forecast_pct": {"X": x}}}}
        for i, x in enumerate(levels)
    ]
    orders = [["A"]] + [list("ABCDEF")] + [[] for _ in range(len(ws) - 2)]
    return schedule(ws, [{"A": v} for v in prices], orders, policy)


@pytest.mark.parametrize(
    ("current", "tick", "released"),
    [(-1, 1001, True), (-2, 1001, False), (-1, 1000, False), (-3, 999, False)],
)
def test_only_new_observations_can_release(current, tick, released):
    picks, records = sample([-2, current], [1015, tick])
    assert records[1]["A"]["ratio"] == tick / 1000
    assert records[1]["A"]["release"] is released
    assert picks[1] == list("ABCDE" if released else "BCDEF")
    assert sample([-2, current, -1], [970, tick, 1050])[0][:2] == picks


def test_last_selection_includes_refill_not_old_alert():
    rows = [
        {"origin": str(i), "cities": {"A": {"forecast_pct": {"X": -4 + i / 10}}}}
        for i in range(9)
    ]
    orders = [["A"], ["A"], [], [], [], [], [], [], ["A"]]
    orders[6] = ["A"]
    picks, r = schedule(
        rows,
        [{"A": v} for v in [1000, 900, 1000, 1000, 1000, 1000, 1010, 1000, 1000]],
        orders,
        "both",
    )
    assert picks[1] == ["A"] and not r[1]["A"]["release"]
    assert r[6]["A"]["previous"] == "1" and r[6]["A"]["ratio"] == 1.01
    orders[6] = []
    assert not schedule(rows, [{"A": 1001}] * 9, orders, "both")[1][8]


def test_review_does_not_force_reversal():
    f = dict.fromkeys("UQTDZB", -2)
    row = {
        "baseline": -2,
        "recent": {"release": True, "ratio": 1.01},
        "selected": True,
        "short": 1,
    }

    def call():
        p = decide(f, row)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call() == [-2, 1, 1, -2]
    row["recent"] = {"release": True, "ratio": 1.03}
    assert call() == [1, 1, 1, -2]
    row["selected"] = False
    assert call() == [-2] * 4
    row["selected"] = True
    f["D"] = -3
    assert call() == [-2] * 4
    f["B"] = -1
    with pytest.raises(ValueError, match="changed reference"):
        call()
