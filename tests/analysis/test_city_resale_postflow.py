import pytest

from scripts.analysis.city_resale_postflow import compare, decide, select
from scripts.analysis.city_resale_postflow_source import interval, month


def test_exact_half_step_and_touch():
    assert interval("1.2", 10000) == [1150000, 1250000]
    assert interval("12000.0", 1) == [1199995, 1200005]
    assert compare([20, 22, 10, 11], [18, 20, 11, 12], -1) == 0
    assert compare([20, 22, 10, 11], [18, 19, 11, 12], -1) == 1
    assert month("国家邮政局公布2024年一季度邮政行业运行情况") == "2024-03"
    with pytest.raises(ValueError):
        interval("1e3", 1)


def test_no_lookahead_and_no_splice():
    def row(ready, qty, x):
        return {
            "ready": ready,
            "units": {qty: "万件", "revenue": "万元"},
            "cities": {"甲": {k: [x - 1, x + 1] for k in (qty, "revenue")}},
        }

    reports = {
        "2025-05": row("2025-06-11", "sent", 20),
        "2025-06": row("2025-07-14", "sent", 30),
        "2025-07": row("2025-08-12", "handled", 50),
    }
    cut = "2025-08-12"
    assert select(reports, cut, cut, 0) == (
        "2025-06",
        "sent",
        {"甲": [[29, 31, 19, 21]] * 2},
    )
    assert select(reports, cut, "2025-08-13", 0) == ("2025-07", None, {})
    assert select(reports, cut, "2025-08-19", 7)[0] == "2025-06"
    assert not select(reports, "2025-03-12", "2025-03-12", 0)[2]


def test_both_measures_must_win_on_same_peers():
    def pair(x, y):
        return [[a, a + 1, 9, 10] for a in (x, y)]

    pool = {"A": pair(60, 60), "B": pair(30, 40), "C": pair(40, 30)}
    assert not decide("A", pool, -1)
    pool["D"] = pair(20, 20)
    assert decide("A", pool, -1) == "PBCD"
    assert decide("D", pool, 1) == "PBCD"
    pool["D"] = pair(80, 20)
    assert decide("A", pool, -1) == "CD"
