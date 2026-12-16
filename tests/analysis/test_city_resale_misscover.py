from scripts.analysis.city_resale_misscover import cover, opportunities


def test_endpoint_is_inclusive_and_origin_not_a_target():
    z = cover({"2022-12-12": 4, "2023-05-12": 1})
    assert z["common"] == ["2023-06"]
    assert z["minimum_months"] == ["2023-06"]
    assert z["possible"] == 5 and z["after_one"] == 0


def test_adjacent_windows_and_weighted_union():
    z = cover({"2022-12-12": 4, "2023-05-12": 3, "2023-06-12": 5, "2023-12-12": 1})
    assert z["minimum_months"] == ["2023-06", "2023-12", "2024-06"]
    assert z["disjoint_origins"] == ["2022-12-12", "2023-06-12", "2023-12-12"]
    assert z["common"] == []
    assert z["after_one"] == 5 and z["after_two"] == 1


def test_no_possible_gains():
    z = cover({})
    assert z["common"] == z["minimum_months"] == []
    assert z["possible"] == z["after_two"] == 0


def test_weak_does_not_require_annual_data_or_imply_relaxed():
    w = {"report": {"weak": True}, "relaxed": {"weak": False}}
    c = {"forecast_sign": {"L": 1}, "eligible": False, "annual_down": False}
    assert set(opportunities(w, c)) == {"weak", "available", "all"}
    assert not list(opportunities(w, {**c, "forecast_sign": {"L": 0}}))
