import pytest

from scripts.analysis.city_resale_peakspread import audit, decide, spread


def test_separated_rounding_intervals_and_cohort_clock():
    for d, p in ((1, -10), (3, 1)):
        flags = decide(d, p, "H")
        assert "R" in flags and "S" not in flags
    assert "H" in decide(4, 1, "H")
    assert "O" in decide(4, 1, "O")
    assert "A" in decide(4, 1, "A") and "D" not in decide(4, 1, "A")
    assert "G" in decide(-4, -1, "H")


def test_use_annual_fields_only_after_joint_release():
    old = {0: {"public_by_day": "2021-06-16", "ticks": {"a": [990, 1020]}}}
    new = {0: {"public_by_day": "2021-06-17", "ticks": {"a": [999, 1001]}}}
    assert spread(old, new, 0, "a", "2021-06-17") == 19
    with pytest.raises(ValueError, match="unpublished"):
        spread(old, new, 0, "a", "2021-06-16")


def test_blind_counterfactual_uses_same_pool_not_all_cities():
    def event(tag, y):
        return {"annual": tag, "observed_sign": y, "observed_pct": y, "reverse": False}

    v = audit(
        [
            {
                "origin": "2024-01-12",
                "cities": {
                    "a": event(("S", 4, 1, "H"), 1),
                    "b": event(("B", 2, 3, "H"), -1),
                    "c": event(None, 1),
                },
            }
        ]
    )
    assert v["blind"] == 0 and v["paired"]["wins"] == 1
