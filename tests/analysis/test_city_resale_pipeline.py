from datetime import date

import pytest

from scripts.analysis.city_resale_pipeline import (
    FIELDS,
    change,
    flags,
    majority,
    supply,
)
from scripts.analysis.run_city_resale_pipeline_source import CN, block, narrative


def test_residential_only_and_subtotal_bound():
    rows = []
    for name in CN.values():
        rows.extend(
            [
                ["房屋" + name + "面积（万平方米）", "200", "1.0"],
                ["其中：住宅", "140", "-2.0"],
            ]
        )
    assert block(rows, False) == {k: [140, -20] for k in FIELDS}
    rows[1][1] = "201"
    with pytest.raises(ValueError, match="area"):
        block(rows, False)
    rows[1] = ["其中：办公楼", "120", "-2.0"]
    with pytest.raises(ValueError, match="row"):
        block(rows, False)


def test_duplicate_text_conflict():
    text = "".join("住宅" + n + "面积123万平方米，下降2.5%。" for n in CN.values())
    assert narrative(text) == {k: [123, -25] for k in FIELDS}
    with pytest.raises(ValueError, match="conflicting"):
        narrative(text + "住宅施工面积122万平方米，下降2.5%。")


def test_margin_both_directions_and_no_carry():
    r = {
        "residential_yoy_tenths": -5,
        "residential_supply": dict(
            zip(FIELDS, [[12, -7], [30, -6], [10, 1]], strict=True)
        ),
    }
    assert supply(r) == (1, 0, -1)
    assert supply(None) == (0, 0, 0)
    assert flags(1, 1, 1, supply(r)) == {a: a in "AP" for a in "ABCYPHR"}
    assert flags(-1, -1, -1, (-1, -1, -1))["B"]
    assert not flags(-1, -1, 0, (-1, -1, -1))["B"]
    assert majority([1, 1, 0, -1]) == 0


def test_replace_old_month_not_last_month_and_check_publication():
    cal = {
        date(2020, i, 1): {"public_by_day": f"2020-0{i + 1}-15", "ticks": {"a": [v]}}
        for i, v in enumerate([990, 998, 1003, 996], 1)
    }
    assert change(cal, date(2020, 4, 1), "a", "2020-05-15") == 1
    with pytest.raises(ValueError, match="unpublished"):
        change(cal, date(2020, 4, 1), "a", "2020-05-14")
