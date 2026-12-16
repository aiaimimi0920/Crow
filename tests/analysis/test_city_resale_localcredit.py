import pytest

from scripts.analysis.city_contract_finance import credit
from scripts.analysis.city_resale_localcredit import action, crossing


def test_crossing_needs_strict_sign_after_rounding():
    assert not crossing({"state": "gap"})
    assert not crossing({"state": "usable", "before": [-1, 0], "after": [2, 4]})
    assert not crossing({"state": "usable", "before": [-3, -1], "after": [0, 3]})
    assert crossing({"state": "usable", "before": [-3, -1], "after": [1, 3]})


def test_same_day_is_not_available_and_year_is_not_reset():
    months = [
        "2023-08",
        "2023-09",
        "2023-10",
        "2023-11",
        "2023-12",
        "2024-01",
        "2024-02",
    ]
    rows = {
        m: {"loan": v, "state": "usable", "public_by_day": d}
        for m, v, d in [
            ("2023-08", 100, "2023-09-10"),
            ("2023-11", 20, "2023-12-10"),
            ("2023-12", 15, "2024-01-10"),
            ("2024-02", 10, "2024-03-15"),
        ]
    }
    assert not crossing(credit(rows, "深圳", months, "2024-03-15"))
    assert crossing(credit(rows, "深圳", months, "2024-03-16"))
    assert (
        credit(rows, "北京", ["2022-12"] + months[:6], "2024-03-16")["state"] == "scope"
    )


def test_union_never_applies_twice_and_h_only_fills_a_gap():
    d = {"bearish": True, "status": "ok"}
    q = {"cross": True, "rise": True, "status": "ok"}
    r = action(-4, 2, d, q, q)
    assert r["B"] == r["C"] == r["D"] == r["S"] == 2
    z = action(-4, -4, d, q, q)
    assert z["H"] == -4 and z["S"] == 2
    assert action(-4, -4, {**d, "status": "gap"}, q, q)["H"] == 2
    with pytest.raises(ValueError, match="scale"):
        action(-4, 4, d, q, q)
