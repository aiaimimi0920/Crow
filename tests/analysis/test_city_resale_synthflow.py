"""The original T opportunity is not necessarily a remaining opportunity on R."""

from scripts.analysis.city_resale_synthflow import flags, flow, route


def test_do_not_double_change_or_impute():
    assert route(-1, 0.3) == "held" and route(1, 0) == "flat"
    for key in ("held", "flat"):
        assert flags(key, True, 1) == ""
    assert flags(route(1, -1), False, 1) == ""


def test_routes_of_remaining_negatives():
    assert flags(route(1, -0.3), True, 1) == "PBD"
    assert flags(route(-1, -0.3), True, -1) == "PC"
    assert flags(route(0, -0.3), True, -1) == "P"


def test_zero_return_and_half_year_overlap():
    rows = [
        {"origin": t + "-12", "L": -1, "cap": 0, "R": 0, "value": 0, "net": v, "y": v}
        for t, v in [("2020-01", 1), ("2020-06", 1), ("2020-07", 0)]
    ]
    q = flow(rows)
    assert q["net"] == 2 and q["drop_six"] == 0
    assert q["hits"] == {"T": 0, "L": 0, "cap": 1, "R": 1, "value": 1}
    assert flow([])["drop_six"] == 0
