import pytest

from scripts.analysis.city_fold_harness import project
from scripts.analysis.city_resale_peakcover import ARMS, audit, recover


def test_price_not_speed_and_hidden_interior_high():
    assert recover([1002] * 18)["S"]
    ticks = [1000] * 18
    ticks[7] = 1030
    ticks[8] = 970
    ticks[-1] = 1020
    z = recover(ticks)
    assert z["Y"] and not z["W"] and z["F"]
    assert not z["S"] and not z["R"]


def test_ambiguous_rounding_and_short_window():
    v = recover([1000] * 17 + [1001])
    assert v["T"] and v["R"] and not v["S"] and not v["F"]
    cell = project(
        {"forecast_pct": {"U": -1}}, {k: 1 if yes else -1 for k, yes in v.items()}
    )
    assert cell["forecast_sign"]["T"] == 1 and cell["forecast_sign"]["U"] == -1
    with pytest.raises(ValueError, match="eighteen"):
        recover([1002] * 17)


def test_disjoint_high_and_low_pairs_ignore_uncertainty():
    def event(key, y):
        return {
            "forecast_sign": {
                "K": -1,
                **{a: 1 if a in key + "AB" else -1 for a in ARMS},
            },
            "observed_sign": y,
            "observed_pct": y,
            "reverse": False,
        }

    rows = [
        {
            "origin": "2024-01-12",
            "cities": {
                "a": event("S", 1),
                "b": event("F", -1),
                "c": event("T", -1),
                "d": event("S", -1),
            },
        }
    ]
    result = audit(rows)
    assert result["paired"] == {"wins": 1, "losses": 0, "months": 1, "mixed": 1}
    assert result["drop_city"] == -1
