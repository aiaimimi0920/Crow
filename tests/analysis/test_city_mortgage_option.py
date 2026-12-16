from datetime import date

import pytest

from scripts.analysis.run_city_mortgage_option import decide, project, window


def test_policy_start_quarters_and_end():
    assert window(date(2022, 9, 12), "2022-09-16") is None
    for m, end in [
        ("2022-10", "2022-08"),
        ("2022-12", "2022-08"),
        ("2023-01", "2022-11"),
        ("2023-04", "2023-02"),
        ("2024-04", "2024-02"),
    ]:
        assert window(date.fromisoformat(m + "-12"), m + "-12") == date.fromisoformat(
            end + "-01"
        )
    assert window(date(2024, 5, 12), "2024-05-12") is None
    with pytest.raises(ValueError, match="policy dates"):
        window(date(2023, 1, 12), "2023-01-05")


def test_policy_needs_all_six_strict_and_local_support():
    f = dict.fromkeys("UQTDZB", -2)
    ticks = [[999, 990]] * 3

    def changes(values):
        p = decide(f, values)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert changes(ticks) == [-2, 1, -2, -2]
    f["U"] = 1
    assert changes([]) == [-2] * 4
    assert changes(ticks) == [1, 1, 1, -2]
    assert changes([[990, 1000], *ticks[1:]]) == [-2, -2, 1, -2]
    assert decide(f, [[1001, 1002]] * 3)["assessment"] == 1
    f["Z"] = 1
    assert changes(ticks) == [-2] * 4
    with pytest.raises(ValueError, match="incomplete"):
        decide(f, ticks[:2])


def test_late_assessment_never_backfilled():
    data = {
        m: {"public_by_day": "2023-01-12", "ticks": {"武汉": [999, 998]}}
        for m in ("2022-09", "2022-10", "2022-11")
    }
    w = {"origin": "2023-01-12", "issued_on": "2023-01-12", "cities": {}}
    with pytest.raises(ValueError, match="unpublished"):
        project({}, w, data)
