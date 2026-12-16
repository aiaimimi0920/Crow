from datetime import date

import pytest

from scripts.analysis.city_early_cross_source import (
    CSV,
    EXTRA,
    PEERS,
    decode,
    select,
    tick,
)
from scripts.analysis.run_city_early_cross import breadth, cold, extra_window, signal


def test_legacy_columns_and_missing_city() -> None:
    with pytest.raises(ValueError, match="precision"):
        tick("100.01")
    with pytest.raises(ValueError, match="duplicate"):
        select([["天津", "100", "99", "101"] * 2], False)
    with pytest.raises(ValueError, match="incomplete"):
        select([["天津", "100", "99", "101", "杭州", "99", "98", "97"]], False)
    with pytest.raises(ValueError, match="month"):
        decode(CSV.read_bytes().replace(b"2011-06,", b"2011-07,", 1))


def test_loss_is_not_necessarily_crossing_and_ties_are_not_slow() -> None:
    n = [[7, 6], [9, 0], [6, 5]]
    row = signal(n, [1004, 1003, 1001], 0.5)
    assert row and row["lost"] and not row["cross"]
    n[2] = [6, 6]
    row = signal(n, [1002, 1002, 1002], 0.1)
    assert row and row["steady"] and not row["both"]
    row = signal([v[::-1] for v in n], [995, 997, 999], -1)
    assert row and row["both"]
    assert signal(n, [1000] * 3, 0) is None
    assert cold([1005, 1003, 999]) < 0


def test_real_early_boundaries_and_no_future_dependency() -> None:
    cal = decode(CSV.read_bytes())
    w = {
        "origin": "2011-10-12",
        "reference_month": "2011-08",
        "issued_on": "2011-10-12",
    }
    a = extra_window(cal, w, "initial")
    assert len(a["cities"]) == 31 and a["label_ready"] == "2012-05-18"
    k = EXTRA[0]
    cal[date(2011, 12, 1)][1][k] += 2
    b = extra_window(cal, w, "initial")
    assert a["cities"][k]["observed_pct"] != b["cities"][k]["observed_pct"]
    assert all(
        c["forecast_pct"] == b["cities"][key]["forecast_pct"]
        for key, c in a["cities"].items()
    )
    with pytest.raises(ValueError, match="unpublished"):
        breadth(cal, date(2011, 9, 1), date(2011, 10, 12))
    cal[date(2011, 8, 1)][1].pop(PEERS[0])
    with pytest.raises(ValueError, match="missing reference"):
        extra_window(cal, w, "initial")
