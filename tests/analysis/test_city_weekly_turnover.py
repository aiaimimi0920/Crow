from datetime import date

import pytest

from scripts.analysis.city_weekly_turnover import calendar, decide, observation, project
from scripts.analysis.run_city_regime import _verified
from scripts.analysis.run_city_weekly_turnover import SOURCE, SOURCE_SHA


def test_catalog_latest_and_no_backdating():
    raw = _verified(SOURCE, SOURCE_SHA)
    data = calendar(raw)
    assert (
        len(data) == 41
        and sum(x is not None for d in data.values() for x in d["cities"].values())
        == 238
    )
    assert "2023-10" not in data
    assert data["2024-06"]["code"] == "AP202406031635239068"
    assert data["2024-08"]["cities"]["深圳"] is None
    assert data["2022-07"]["cities"]["成都"] == {"area": 43.5, "week": 376, "year": 215}
    with pytest.raises(ValueError, match="late report"):
        calendar(raw.replace(b",late,", b",selected,", 1))
    with pytest.raises(ValueError, match="duplicate"):
        calendar(raw + raw.splitlines()[1] + b"\n")


@pytest.mark.parametrize("side", [-1, 1])
def test_restore_only_when_both_yoy_measures_and_price_agree(side):
    f = {"U": 2 * side, "Q": 2 * side, "T": -side, "B": -side}
    price = [100 + side] * 3
    vol = {"week": 5 * side, "year": 2 * side}
    assert decide(f, price, vol)["forecast_pct"]["B"] == 2 * side
    assert decide(f, [100, *price[1:]], vol)["forecast_pct"]["B"] == -side
    assert decide(f, price, None)["forecast_pct"]["M"] == -side
    g = decide(f, price, {**vol, "week": 0})["forecast_pct"]
    assert g["Y"] == 2 * side and g["B"] == g["W"] == -side
    g = decide({**f, "Q": -side}, price, vol)["forecast_pct"]
    assert g["B"] == -side and g["X"] == side / 2
    assert observation("0.0/5/5") is None
    with pytest.raises(ValueError):
        observation("2.0/-101/3")


def test_same_report_for_update_and_no_future_values():
    data = calendar(_verified(SOURCE, SOURCE_SHA))
    f = {"U": 2, "Q": 2, "T": -1, "B": -1}
    w = {
        "origin": "2022-07-12",
        "issued_on": "2022-07-15",
        "reference_month": "2022-06",
        "target_month": "2023-01",
        "cities": {"成都": {"forecast_pct": f}},
    }
    cal = {
        date(2022, i, 1): (date(2022, i + 1, 15), {"成都": 101.0}) for i in range(4, 7)
    }
    assert (
        project(cal, data, w, "publication_proxy")["cities"]["成都"]["forecast_pct"][
            "B"
        ]
        == 2
    )
    assert project(cal, data, w, "retrieval")["report"] is None
    data["2022-07"]["public"] = "2022-07-12"
    assert project(cal, data, w, "publication_proxy")["report"] is None
    data["2022-07"]["public"] = "2022-07-11"
    with pytest.raises(ValueError, match="late housing"):
        project(cal, data, {**w, "issued_on": "2022-07-14"}, "publication_proxy")
