import pytest

from scripts.analysis.city_resale_bandrefresh import audit, choose, clocks
from scripts.analysis.city_resale_callpair import Call


def test_new_labels_not_calendar_age():
    assert choose("D", 36, 5, 11)["F"]
    assert not choose("D", 36, 5, 11)["R"]
    assert not choose("D", 48, 6, 12)["F"]
    assert choose("D", 48, 6, 12)["L"]
    assert choose("P", 40, 0, 9)["H"]
    assert not choose("P", 40, 0, 9)["F"]
    with pytest.raises(ValueError):
        choose("D", 35, 1, 1)


def test_clock_skips_inactive_months_and_excludes_own_cohort():
    from datetime import date

    from src.analysis.six_month.contracts import add_months

    def cell(side):
        return {
            "early": Call(1, None, {"G": True}),
            "call": Call(side, None, {"G": True}),
        }

    rows = []
    for i in range(53):
        t = add_months(date(2014, 1, 12), i)
        rows.append(
            {
                "origin": str(t),
                "reference_month": str(add_months(t, -1))[:7],
                "issued_on": str(t.replace(day=17)),
                "target_month": str(add_months(t, 6))[:7],
                "label_ready": str(add_months(t, 7).replace(day=17)),
                "cities": {"a": cell(-1 if i < 36 else 1), "b": cell(-1)},
            }
        )
    z = list(clocks(rows, {"a": "a", "b": "b"}, {"a", "b"}))
    assert not z[42] and z[43]["b"] == (("a",), 36, 0, 0)
    assert z[49]["b"] == (("a",), 36, 6, 6)
    assert "a" not in z[49]


def test_one_snapshot_uses_only_first_action_month():
    def cell(y):
        return {
            "clock": (("train",), 36, 2, 2),
            "observed_sign": y,
            "observed_pct": y,
            "forecast_sign": dict.fromkeys("FDPHJWLR", 1) | {"A": -1},
            "forecast_pct": {"F": 1, "A": -1},
        }

    rows = [
        {"origin": "2020-01-12", "cities": {"a": cell(1), "b": cell(-1)}},
        {"origin": "2020-02-12", "cities": {"a": cell(1)}},
    ]
    result = audit(rows)
    assert result["snapshot_net"] == 0 and result["equal_month"] == 0.5
