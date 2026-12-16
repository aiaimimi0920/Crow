import pytest

from scripts.analysis.city_resale_landentry import arrivals, decisions, matched
from scripts.analysis.city_resale_landentry_source import development, mentions


def test_six_absent_reports_and_strict_release():
    dates = [f"2020-{i:02}-12" for i in range(1, 9)]
    windows = [{"origin": t, "issued_on": t} for t in dates]
    reports = {t: {"cities": []} for t in dates[:7]}
    reports[dates[6]]["cities"] = ["武汉"]
    data = {"x": {"reports": reports}}
    assert arrivals(windows, data, 0)[dates[7]] == [["x", dates[6], ["武汉"], ["武汉"]]]
    reports.pop(dates[2])
    assert arrivals(windows, data, 0)[dates[7]][0][3] == []
    assert arrivals(windows, data, 32)[dates[7]] == [["x", dates[5], [], []]]


def test_two_firms_and_no_same_day():
    tape = [(t, t, {"武汉": {"R": -1, "J": 1}}) for t in ("a", "b", "c", "d")]
    events = {
        "a": [["x", "0", ["武汉"], ["武汉"]]],
        "c": [["y", "a", ["武汉"], []]],
        "d": [["y", "b", ["武汉"], []]],
    }
    assert [r["武汉"]["actions"] for r in decisions(tape, events).values()] == [
        "PBD",
        "BC",
        "B",
    ]
    events["d"][0][1] = "d"
    with pytest.raises(ValueError, match="unavailable"):
        decisions(tape, events)


def test_exclude_road_and_separate_logistics():
    text = "披露以来，1徐州天津路东地块项目。三、新增物流地产项目1武汉项目"
    assert mentions(
        development(text, "vk", "2024-07-04"), "vk", ["武汉", "徐州", "天津"]
    ) == ["徐州"]
    assert mentions(
        "项目位于南京市，控股子公司广州招商房地产", "cm", ["广州", "南京"]
    ) == ["南京"]


def test_conditional_draws_are_within_j():
    rows = [
        {"origin": "a", "j": j, "actions": a, "net": n}
        for j, a, n in [(1, "PB", 1), (1, "B", -1), (-1, "PB", 1)]
    ]
    assert matched(rows) == {"alternatives": 1, "distribution": [[0, 1], [2, 1]]}
