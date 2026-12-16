from datetime import date

import pytest

from scripts.analysis.run_city_flip_evidence import decide, project


@pytest.mark.parametrize("s", [-1, 1])
def test_one_confirming_source_is_enough_to_keep_new_direction(s):
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2 * s)}
    for a, b in [(s, -s), (-s, s), (0, s), (s, 0)]:
        assert decide(c, -s, a, b)["forecast_pct"]["B"] == 2 * s
    weak = decide(c, -s, 0, -s)["forecast_pct"]
    assert weak["B"] == -s and weak["X"] == 2 * s
    assert decide(c, -s, -s, -s)["forecast_pct"]["X"] == -s
    for old in (s, None, 0):
        assert decide(c, old, -s, -s)["forecast_pct"]["B"] == 2 * s
    assert decide(c, -s, -s, None)["forecast_pct"]["B"] == 2 * s


def test_update_cannot_be_substituted_for_previous_initial():
    m = date(2023, 1, 1)
    cal = {m: (date(2023, 2, 16), {"a": 99.9})}
    w = {
        "origin": "2023-03-12",
        "issued_on": "2023-03-12",
        "reference_month": "2023-01",
        "target_month": "2023-09",
        "cities": {"a": {"forecast_pct": dict.fromkeys("UQTDZ", 2)}},
    }
    b = {
        "origin": "2023-02-12",
        "issued_on": "2023-02-12",
        "reference_month": "2022-12",
        "target_month": "2023-08",
        "cities": {"a": {"forecast_sign": {"Z": -1}}},
    }
    assert project(cal, {}, w, b, "initial")["previous"] == "2023-02-12"
    with pytest.raises(ValueError, match="previous"):
        project(cal, {}, w, {**b, "issued_on": "2023-02-16"}, "initial")
    with pytest.raises(ValueError, match="previous"):
        project(
            cal,
            {},
            {
                **w,
                "issued_on": "2023-02-16",
                "origin": "2023-02-12",
                "target_month": "2023-08",
            },
            w,
            "revision",
        )
