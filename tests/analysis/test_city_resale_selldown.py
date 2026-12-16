from datetime import date

import pytest

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_selldown import (
    experiment,
    predict,
    price_state,
    quantity,
    verify_events,
)
from scripts.analysis.run_city_resale_selldown import transfer
from src.analysis.six_month.contracts import add_months


def test_five_falls_not_flat_or_just_a_negative_product():
    flags = price_state([998, 997, 994, 1000, 995])
    assert flags["early"] and flags["H"] and flags["W"] and not flags["B"]
    p = predict(-2, flags, True, False, False, False, False)
    assert p["F"] == p["W"] == p["H"] == p["X"] == 1
    assert p["B"] == p["T"] == p["K"] == p["R"] == -2 and p["L"] == -1
    assert not price_state([1000, 1000, 999, 990, 990])["early"]
    with pytest.raises(ValueError):
        price_state([999] * 4)


def test_credit_cannot_be_overruled_and_does_not_leak_to_old_history():
    p = predict(
        -2, price_state([999, 999, 998, 1001, 1004]), True, True, True, False, True
    )
    assert (
        p["B"] == p["F"] == p["C"] == p["L"] == p["D"] == p["K"] == 1 and p["R"] == -2
    )
    p = predict(-2, price_state([999] * 5), True, False, True, False, True)
    assert p["B"] == p["R"] == 1 and p["D"] == p["X"] == p["C"] == -2
    assert not any(
        v > 0
        for v in predict(
            -2, price_state([999] * 5), False, False, False, False, False
        ).values()
    )
    with pytest.raises(ValueError):
        predict(0, {}, True, True, True, True, True)


def test_real_calendar_cannot_fall_back_to_previous_month():
    data = {"广州": {}}
    for i in range(6):
        m = add_months(date(2023, 1, 1), i)
        data["广州"][m] = [
            Record(
                m, add_months(m, 1) - date.resolution, date(2023, 7, 11), 100 + i * 20
            )
        ]
    assert quantity(data, {}, "广州", "2023-07-12")["rise"]
    assert quantity(data, {}, "广州", "2023-07-11") is None
    assert quantity(data, {}, "广州", "2023-08-12") is None


def test_weekly_requires_unambiguous_cumulative_change_and_week():
    def test(status, safe, week):
        z = {"2023-03": {"厦门": (status, {"safe": safe, "week": week})}}
        return quantity({}, z, "厦门", "2023-03-12")

    assert test("conflict", 1, 2) is None and test("checked", 0, 3) is None
    assert not test("unchecked", -1, 4)["rise"] and not test("checked", 1, 0)["rise"]
    assert test("checked", 1, 4)["rise"]
    assert experiment(-4, True, False) == {"O": -4, "A": 2, "S": -4, "Y": -4}


def test_missing_external_evidence_is_not_a_pass():
    empty = {
        "S": {"net": 0, "n": 0, "mae_delta_pp": None},
        "O": {"net": 0},
        "A": {"net": 0},
    }
    ok = {**empty, "S": {"net": 1, "n": 5, "mae_delta_pp": -0.1}}
    assert not transfer([empty]) and transfer([empty, ok])
    assert not transfer([{**ok, "A": {"net": 1}}])
    with pytest.raises(ValueError):
        verify_events(
            [],
            [
                {
                    "active": "F",
                    "origin": "2024-01",
                    "city": "北京",
                    "j": -1,
                    "credit": False,
                    "ticks": [990] * 5,
                }
            ],
        )
