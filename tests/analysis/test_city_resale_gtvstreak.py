from datetime import date

from scripts.analysis.city_resale_gtvstreak import compare, options, streak


def test_identical_peers_across_windows():
    assert streak([1001] * 5) == (1, 1)
    assert streak([1000, 1000, 1001, 1000, 1000]) == (1, 0)
    assert streak([1002, 1002, 1000, 998, 998]) == (0, 0)
    g = {"other48": ["a", "b", "c"], "market16": ["x"]}
    w = {"cities": {"x": {"forecast_sign": {"A": -1}}}, "issued_on": "2025-08-12"}
    cal = {
        date(2025, i, 1): (
            date(2025, i + 1, 15),
            {"a": 999, "b": 999, "c": 999, "x": 1002},
        )
        for i in range(1, 7)
    }
    start, _, _, _, end, m = cal
    cal[start][1]["a"] = 1005
    cal[end][1]["b"] = 1005
    assert options(cal, w, g, m, 3) == {"x": True}
    assert not options(cal, w, g, m, 5)
    cal[start][1]["a"] = 999
    assert options(cal, w, g, m, 5) == {"x": True}
    cal[m][1]["x"] = 980
    assert not options(cal, w, g, m, 5)


def test_overlapping_half_year_not_calendar():
    months = [f"2022-{i:02d}-12" for i in range(8, 13)] + [
        f"2023-{i:02d}-12" for i in range(1, 6)
    ]
    rows = [
        {"origin": months[i], "city": "北京", "actions": "PB", "net": v, "h": -1}
        for i, v in ((0, -1), (4, 1), (8, 1))
    ]
    counts = compare(rows, rows[:1], months)
    assert counts["P"]["drop_six"] == -1
    assert counts["common"] == [1, -1]
    assert counts["only_new"] == [2, 2]
