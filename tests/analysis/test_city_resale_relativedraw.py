from datetime import date

import pytest

from scripts.analysis.city_resale_relativedraw import (
    choose,
    discount,
    review,
    shortlist,
)


def test_last_quarter_not_counted_and_rounding_is_strict():
    r = [999] * 12 + [997, 998, 1001]
    n = [1000] * 12 + [1001, 1000, 1002]
    arms, tag = choose(r, n)
    assert tag == "110" and arms == {"C", "Y", "R"}
    assert discount(r, n, 6) == (True, False)
    r[-9:-3] = [998] * 6
    assert choose(r, n) == ({"B", "C", "P", "Y", "R", "H"}, "111")
    r[:6] = [1003] * 6
    assert choose(r, n) == ({"B", "C", "P", "Y", "R"}, "111")
    r[-3:] = [1003, 1003, 999]
    assert choose(r, n) == (set(), "011")
    assert discount(r, n, 6) == (True, True)


def test_values_must_be_public_and_all_ties_are_excluded():
    data = {
        date(2020 + i // 12, 1 + i % 12, 1): {
            "ticks": {k: [1000] for k in range(16)},
            "public_by_day": "2022-04-11",
        }
        for i in range(27)
    }
    cells = {k: {"forecast_sign": {"B": -1}} for k in range(16)}
    info = {
        "origin": "2022-05-12",
        "reference_month": "2022-03",
        "issued_on": "2022-05-12",
    }
    assert shortlist(cells, (data, {}), info) == {}
    data[date(2020, 1, 1)]["ticks"][1] = [1010]
    assert set(shortlist(cells, (data, data), info)) == {1}
    data[date(2021, 12, 1)]["public_by_day"] = "2022-05-13"
    with pytest.raises(ValueError, match="unpublished"):
        shortlist(cells, (data, data), info)


def test_control_is_same_month_and_spaced_uses_last_kept():
    def item(y, on):
        return {
            "screen": "111" if on else "110",
            "forecast_sign": {"A": -1, "B": 1 if on else -1, "C": 1},
            "observed_sign": y,
            "observed_pct": y,
            "forecast_pct": {"A": -2, "B": 1 if on else -2, "C": 1},
        }

    rows = [
        {
            "origin": f"2025-{m:02}-12",
            "cities": {"a": item(1, True), "b": item(-1, False)},
        }
        for m in range(1, 8)
    ]
    v = review(rows, set())
    assert v["expected"] == "0" and v["chosen"]["net"] == 7
    assert v["spaced"]["net"] == 2 and v["without_half"] == 1
    assert review(rows, {"a"})["events"] == []
