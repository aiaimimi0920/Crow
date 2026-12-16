from types import SimpleNamespace

import pytest

from scripts.analysis.city_resale_landproxy import flags, infer, unanimous, validate
from scripts.analysis.run_city_buyer_funds import latest
from scripts.analysis.run_city_resale_landproxy_source import CN, EN, extract


def page(names=CN):
    return SimpleNamespace(
        text="土地购置面积300万平方米，同比增长5.4%；土地成交价款99亿元，下降1.1%",
        tables=[("", [[names[0], "300", "5.4"], [names[1], "99", "-1.1"]])],
    )


def test_land_reconcile():
    p = page()
    assert extract(p, "2019-07", "nbs") == ([300, 54, 99, -11], 1)
    p.tables = []
    assert extract(p, "2019-07", "reprint") == ([300, 54, 99, -11], 0)
    with pytest.raises(ValueError, match="missing"):
        extract(p, "2019-07", "nbs")


def test_conflicts_and_future_rows_fail():
    p = page()
    p.text = p.text.replace("下降", "增长")
    with pytest.raises(ValueError, match="conflicting"):
        extract(p, "2021-06", "nbs")
    with pytest.raises(ValueError, match="post-2022"):
        extract(p, "2023-02", "nbs")
    p = page(EN)
    assert extract(p, "2014-03", "english")[0] == [300, 54, 99, -11]
    p.tables[0][1].pop()
    with pytest.raises(ValueError, match="incomplete"):
        extract(p, "2014-03", "english")


def record(m, n, a=-1, day=None):
    return {
        "observation_month": m,
        "public_by_day": day or m + "-26",
        "x": [n] * 4,
        "A": a,
    }


def test_no_repeat_year_or_same_day():
    rows = [
        record("2013-02", 1),
        record("2013-03", 1, 1),
        record("2014-02", 2),
        record("2015-05", 4),
        record("2016-11", 2, 1, "2017-03-20"),
        record("2017-02", 2, 1),
    ]
    top, inside, v = infer("2017-03", "2017-03-20", [2] * 4, rows)
    assert inside and v == -1
    assert [m for _, m, _ in top] == ["2014-02", "2013-02", "2015-05"]
    assert infer("2017-03", "2017-03-20", [5] * 4, rows)[1:] == (False, -1)
    assert infer("2017-03", "2017-03-20", None, rows) == ([], None, 0)
    assert infer("2017-03", "2017-03-20", [1] * 4, rows[:3])[-1] == 0


def test_neutral_and_missing_are_distinct():
    assert unanimous([0, 1]) == unanimous([1, -1]) == 0
    rows = [
        record("2022-12", 2, 0, "2023-01-17"),
        record("2023-02", 3, None, "2023-03-15"),
    ]
    assert latest(rows, "2023-03-12", "2023-03-15") is None
    assert latest(rows, "2023-03-12", "2023-03-16")["A"] is None


def test_margin_and_ablation():
    r = {"P": -1, "A": None, "B": 1, "C": -1, "D": -1}
    assert flags(1, [1000, 1000, 999], r) == "V"
    assert flags(1, [1000, 1000, 998], r) == "PCDV"
    assert flags(0, [1000] * 3, r) == ""
    assert flags(-1, [999, 999, 1001], r) == "B"


def test_neutral_target_not_counted_as_hit():
    rows = [
        dict(record(m, 2, a), P=p, B=0, inside=True, C=1)
        for m, a, p in [("2015-02", -1, 0), ("2016-02", 0, -1), ("2017-02", 1, 1)]
    ]
    s = validate(rows)["2016"]
    assert s["choices"] == 2 and s["correct"] == {"P": 1, "B": 0, "lag": 0}
