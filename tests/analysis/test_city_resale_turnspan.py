from datetime import date, timedelta

import pytest

from scripts.analysis.city_resale_turnspan import change, decide, evidence, window


def test_coupled_change_and_uncertainty():
    assert change([10, 1, 160, 20], [10, 1, 100, 10]) == (1, 1)
    assert change([10, 1, 120, -10], [10, 1, 100, 0]) == (-1, -1)
    assert change([10, 1, 1020, 2], [10, 1, 1000, 2]) == (0, 1)
    assert change([10, 1, 1010, 2], [10, 1, 1000, 2]) is None
    assert change([10, 1, 150, 90], [10, 1, 100, 5]) is None
    assert change([10, 1, 101, 5], [10, 1, 100, 5]) is None


def test_four_weeks_exclude_start_and_do_not_treat_missing_as_checked():
    def row(amount):
        return {"cities": {"北京": [100, 10, amount, -10]}}

    series = [row(n) for n in (140, 130, 120, 110, 100)]
    assert evidence(series, "北京")[0] == "checked"
    series[1] = None
    assert evidence(series, "北京")[0] == "unchecked"
    series[1] = row(130)
    series[1]["cities"]["北京"][0] = 113
    tag, f = evidence(series, "北京")
    assert tag == "conflict" and f["safe"] == f["center"] == 0


def test_same_day_changed_vendor_and_cross_year_do_not_bridge():
    day = date(2024, 1, 12)

    def row(j, v, d):
        return {
            "end": day - timedelta(days=7 * j),
            "ready": day - timedelta(days=d),
            "vendor": v,
            "listed": day,
            "code": str(j),
        }

    rows = {
        "a": row(1, "wind", 2),
        "b": row(2, "wind", 0),
        "c": row(2, "ifind", 1),
        "d": row(3, "wind", 1),
    }
    assert window(rows, "a", day)[1:] == [None] * 4
    with pytest.raises(ValueError, match="unavailable"):
        window(rows, "b", day)


def test_acceleration_and_weekly_confirmation_are_distinct():
    signal = {"safe": 1, "center": 1, "week": 5, "year": -1}
    ticks = [999] * 6 + [995] * 6
    assert all(decide(-1, ticks, signal, True).values())
    q = decide(-1, ticks, {**signal, "week": -1}, True)
    assert q["A"] and not q["B"]
    q = decide(-1, [995] * 12, signal, False)
    assert q["C"] and not q["B"]
