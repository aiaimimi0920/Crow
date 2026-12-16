"""Same-day cutoffs, shrinking totals and integer half-grid comparisons."""

from scripts.analysis.city_resale_mtdpace import editions, inspect, proposal


def row(code, end, ready, total):
    return {
        "code": code,
        "end": end,
        "ready": ready,
        "vendor": "wind",
        "cities": {"a": [total, 0, 20, 10, 5]},
    }


def test_no_future_repair_or_same_day_rejection():
    old = row("a", "2024-08-16", "2024-08-20", 60)
    now = row("b", "2024-08-23", "2024-08-26", 10)
    late = row("c", "2024-08-30", "2024-09-02", 110)
    annual = {"a": {"a": 90}, "b": {"a": 85}, "c": {"a": 95}}
    z = inspect([now, late, old], annual)
    assert z["b"]["a"]["both_down"]
    assert z["b"]["a"]["reject"] == ["under_week", "month", "year"]
    assert z["c"]["a"]["prev_failed"] and z["c"]["a"]["extra"] == ["month", "year"]
    assert not z["c"]["a"]["reject"]
    old["ready"] = now["ready"]
    assert inspect([old, now], annual)["b"]["a"]["prev"] is None


def test_nearest_day_and_late_record():
    a = row("a", "2024-07-14", "2024-07-16", 30)
    b = row("b", "2024-07-28", "2024-07-30", 60)
    c = row("c", "2024-08-21", "2024-08-22", 50)
    d = row("d", "2024-08-28", "2024-09-12", 70)
    assert editions([b, a, d, c], "2024-09-12", "2024-09-12") == (a, c)
    assert editions([b, a, d, c], "2024-09-12", "2024-09-15") == (b, d)


def test_ties_and_bad_row_never_flip_primary():
    old = (100, 25, -20)
    assert proposal(old, (101, 25, -19), -1, 998, True)["actions"] == ""
    assert proposal(old, (102, 25, -18), -1, 998, True)["actions"] == "PBCD"
    assert proposal(old, (102, 25, -18), -1, 998, False)["actions"] == "D"
    assert proposal(old, (99, 24, -20), -1, 998, True)["actions"] == "B"
