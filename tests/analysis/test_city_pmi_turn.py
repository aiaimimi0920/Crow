import pytest

from scripts.analysis.city_pmi import load
from scripts.analysis.run_city_pmi_turn import events, policies, project, signal


def test_only_first_turn_after_three_matching_months():
    info = {"visible": True, "B": -1, "orders": [501, 502], "lag": 1, "strict": 0}
    for previous in ([1, 1], [1, 0, 1], [1, 1, -1], [-1, -1, -1]):
        assert set(policies(-2, previous, info).values()) == {-2}
    assert set(policies(0, [0, 0, 0], info).values()) == {0}
    p = policies(-2, [-1, 1, 1, 1], info)
    assert p["H"] == p["B"] == p["level"] == p["allturn"] == 1
    assert p["oppose"] == p["strict"] == p["lag"] == -2
    info["orders"] = [500, 501]
    assert policies(-2, [1] * 3, info)["H"] == -2
    assert policies(2, [-1] * 3, info)["oppose"] == -1
    info.update(B=1, orders=[499, 480])
    assert policies(2, [-1] * 3, info)["H"] == -1


def test_delayed_release_cannot_supply_levels():
    data = load()
    t = "2024-03-12"
    assert signal(data, t, "2024-03-18")["orders"] == []
    assert len(signal(data, t, "2024-03-19")["orders"]) == 2
    with pytest.raises(ValueError, match="nonconsecutive"):
        days = ["2018-01-12", "2018-03-12"]
        rows = [{"origin": d, "issued_on": d, "cities": {}} for d in days]
        trace = [{"origin": d, "issued_on": d, "vote": 0} for d in days]
        project(
            {"primary": {"initial": {"windows": rows}}},
            "initial",
            data,
            {"trace": trace},
        )


def test_opposite_turn_is_not_a_matched_control():
    info = {"B": 1, "orders": [498, 490], "visible": True, "strict": 1, "lag": 0}
    cities = {}
    for k, s in (("x", 1), ("y", -1), ("z", 1)):
        p = policies(s, [-s] * 3, info)
        p["N"] = s
        cities[k] = {
            "panel": "primary",
            "signal": info,
            "forecast_pct": p,
            "forecast_sign": {a: 1 if v > 0 else -1 for a, v in p.items()},
            "observed_sign": -1,
            "observed_pct": -2,
        }
    audit = events([{"origin": "2024-04-12", "cities": cities}])
    assert audit["matched"] == 0 and audit["oracle_month_bound"] == 2
    assert audit["same_month_peers"]["lost"] == 1
    assert audit["by_class"]["same"]["gained"] == 2
