import pytest

from scripts.analysis.run_city_flow_ceiling import bounds, event


def test_oracle_cannot_cherry_pick_a_city_or_activate_zero_code():
    def row(code, truth, year):
        return {
            "day": str(year) + "-03-12",
            "city": "武汉",
            "code": code,
            "truth": truth,
            "wide": True,
            "ready": True,
            "any": True,
        }

    g, s = bounds(
        [
            row("000", 1, 2023),
            row("001", 1, 2022),
            row("010", -1, 2023),
            row("010", 1, 2024),
        ]
    )
    assert g["ceiling"] == 1 and g["best_worst"] == 0 and s[0] == 0
    assert g["missed"]["wide"] == 3 and g["missed"]["triggered"] == 2
    assert g["positive"] == 64


def test_require_matching_baseline_and_available_pair():
    a = {
        "forecast_pct": {"X": -2},
        "forecast_sign": {"X": -1, "B": 1, "M": -1, "N": -1},
        "observed_pct": 1,
        "observed_sign": 1,
        "now": None,
        "old": None,
    }
    b = {**a, "resale": None, "newhome": None}
    with pytest.raises(ValueError, match="unscorable"):
        event("北京", "2023-03-12", (a, b, a))
    with pytest.raises(ValueError, match="paired"):
        event("北京", "2023-03-12", (a, dict(b, observed_pct=-2), a))
